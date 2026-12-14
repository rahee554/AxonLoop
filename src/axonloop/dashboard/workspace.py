"""Claude Workspace UI, served by the hub at /hub/workspace.

Sessions and agents come from Claude Code's own transcripts under <claude dir>/projects, read the same way
SessionNova reads them (no Agent SDK):
  projects/<folder>/<session>.jsonl                                   main session transcript
  projects/<folder>/<session>/subagents/agent-<id>.jsonl              subagent transcript
  projects/<folder>/<session>/subagents/agent-<id>.meta.json          subagent type / description / finished
Read-only. Routes that need the SDK or live process control are not ported yet and answer 501.
"""
import hmac
import json
import os
import re
import secrets
import select
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from axonloop.dashboard import chatbridge  # permission bridge: answers AskUserQuestion from the chat (dashboard folder)
from axonloop.dashboard import wsproto  # the hub's RFC 6455 helpers (dashboard folder)

UI_DIR = Path(__file__).resolve().parent / 'workspace_ui' / 'static'
UI_FILES = {'index.html': 'text/html; charset=utf-8', 'app.js': 'application/javascript; charset=utf-8',
            'style.css': 'text/css; charset=utf-8'}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
ACTIVE_S = 120          # same window SessionNova uses for "active"
OPEN_MAX_S = 1800       # a quiet subagent still counts as running for this long while its last tool call has no result
PROMPT_MAX = 120
TEXT_MAX = 4000
TAIL_BYTES = 2 * 1024 * 1024
DEFAULT_LIMIT, MAX_LIMIT = 200, 1000
MAX_PROJECTS, MAX_SESSIONS, MAX_AGENTS = 200, 50, 200
CACHE_S = 3.0
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)
AGENT_FILE = re.compile(r'^agent-([A-Za-z0-9_-]+)\.jsonl$')
ID_RE = re.compile(r'^[0-9a-f]{24}$')
ID_AGENT = re.compile(r'^[A-Za-z0-9_-]{1,64}$')  # Claude Code agentId (the agent-<id> file name part)
WRAPPER = re.compile(r'<(task-notification|system-reminder|command-[\w-]*|local-command-[\w-]*)(\s[^>]*)?>.*?</\1>', re.S)
SECRET_KV = re.compile(r'((?:token|secret|password|passwd|api[-_]?key|auth)[\w-]*["\']?\s*[:=]\s*)("[^"]*"|\S+)', re.I)
SECRET_TOKEN = re.compile(r'\b(?:sk|pk|ghp|gho)[-_][A-Za-z0-9_-]{16,}')

TOKEN = secrets.token_urlsafe(24)      # per hub process; the UI gets it from /api/bootstrap
_cache = {'at': 0.0, 'value': None}
_info = {}                              # path -> ((size, mtime), head info)
_registry = {}                          # transcript id -> {'path', 'kind'}; rebuilt on every scan


def claude_dir():
    return Path(os.environ.get('AXONLOOP_CLAUDE_DIR') or Path.home() / '.claude')


def transcript_id(path):
    # abspath, not resolve(): resolve() is slow on Windows and this runs for every listed transcript
    return sha256(os.path.abspath(str(path)).encode('utf8')).hexdigest()[:24]


def redact(text):
    text = SECRET_KV.sub(lambda m: m.group(1) + '[REDACTED]', text)
    text = re.sub(r'\bBearer\s+\S+', 'Bearer [REDACTED]', text, flags=re.I)
    return SECRET_TOKEN.sub('[REDACTED]', text)


def _clip(text, limit):
    return text if len(text) <= limit else text[:limit] + '…'


def _prompt(content):
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = ' '.join(b.get('text', '') for b in content if isinstance(b, dict) and b.get('type') == 'text'
                        and isinstance(b.get('text'), str) and not b['text'].lstrip().startswith('<'))
    else:
        return None
    text = WRAPPER.sub(' ', text).strip()
    text = re.sub(r'\s+', ' ', text)
    if not text or text.startswith('Caveat:') or text.startswith('<'):
        return None
    return _clip(redact(text), PROMPT_MAX)


def _head(path, size, mtime):
    """cwd, first real user prompt and ai-title of a transcript; cached until its size or mtime changes."""
    hit = _info.get(path)
    if hit and hit[0] == (size, mtime):
        return hit[1]
    cwd = first = None
    title = None
    try:
        with open(path, 'rb') as f:
            head = f.read(65536)
            f.seek(max(0, size - 65536))
            tail = f.read(65536)
    except OSError:
        return {'cwd': None, 'firstPrompt': None, 'title': None}
    for line in head.decode('utf8', 'replace').split('\n'):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        if cwd is None and isinstance(o.get('cwd'), str) and o['cwd']:
            cwd = o['cwd']
        if first is None and o.get('type') == 'user' and o.get('isMeta') is not True and o.get('isSidechain') is not True:
            first = _prompt((o.get('message') or {}).get('content'))
    for line in tail.decode('utf8', 'replace').split('\n'):
        if '"ai-title"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get('type') == 'ai-title' and isinstance(o.get('aiTitle'), str) and o['aiTitle'].strip():
            title = _clip(redact(re.sub(r'\s+', ' ', o['aiTitle']).strip()), PROMPT_MAX)
    info = {'cwd': cwd, 'firstPrompt': first, 'title': title}
    if len(_info) > 5000:
        _info.clear()
    _info[path] = ((size, mtime), info)
    return info


_meta_cache = {}


def _meta_cached(path, mtime):
    hit = _meta_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    meta = _meta(path)
    if len(_meta_cache) > 5000:
        _meta_cache.clear()
    _meta_cache[path] = (mtime, meta)
    return meta


def _meta(path):
    try:
        raw = json.loads(Path(path).read_text('utf8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {'type': raw.get('agentType') if isinstance(raw.get('agentType'), str) else None,
            'description': _clip(redact(str(raw['description'])), PROMPT_MAX) if isinstance(raw.get('description'), str) else None,
            'finished': raw.get('finished') is True,
            # Nested agents carry their launcher's agentId; direct children of the session have none.
            'parentAgentId': raw.get('parentAgentId') if isinstance(raw.get('parentAgentId'), str) and ID_AGENT.match(raw['parentAgentId']) else None,
            'spawnDepth': raw.get('spawnDepth') if isinstance(raw.get('spawnDepth'), int) else None,
            # Model badge: the model the agent actually runs on (named model, else the picked model).
            'model': next((m for m in (raw.get('model'), raw.get('pickedEffortModel')) if isinstance(m, str) and m), None)}


def _open_call(path):
    """True when the newest tool calls in the transcript tail have no result yet, i.e. the agent is waiting on a tool."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            tail = f.read().decode('utf8', 'replace')
    except OSError:
        return False
    lines = tail.split('\n')[1:] if size > 65536 else tail.split('\n')  # the first line may be cut in the middle
    pending = set()
    for line in lines:
        try:
            o = json.loads(line)
        except ValueError:
            continue
        content = (o.get('message') or {}).get('content') if isinstance(o, dict) and isinstance(o.get('message'), dict) else None
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'tool_use' and isinstance(b.get('id'), str):
                pending.add(b['id'])
            elif b.get('type') == 'tool_result' and isinstance(b.get('tool_use_id'), str):
                pending.discard(b['tool_use_id'])
    return bool(pending)


def _bash_calls(path, limit=8, raw=False):
    """Recent Bash commands of a transcript, newest last: [{command, state: 'running'|'done', time}].
    A command is running while its tool call has no result yet. Only the tail of the file is read.
    raw=True adds the unredacted command as 'raw' (server-side matching only; never sent to the UI)."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 262144))
            tail = f.read().decode('utf8', 'replace')
    except OSError:
        return []
    lines = tail.split('\n')[1:] if size > 262144 else tail.split('\n')
    calls, done = [], set()
    for line in lines:
        try:
            o = json.loads(line)
        except ValueError:
            continue
        msg = o.get('message') if isinstance(o, dict) else None
        content = msg.get('content') if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'tool_use' and b.get('name') == 'Bash' and isinstance(b.get('id'), str):
                cmd = (b.get('input') or {}).get('command') if isinstance(b.get('input'), dict) else None
                if isinstance(cmd, str) and cmd.strip():
                    calls.append({'id': b['id'], 'command': _clip(redact(cmd.strip()), 300), 'raw': cmd.strip(),
                                  'time': o.get('timestamp') if isinstance(o.get('timestamp'), str) else None})
            elif b.get('type') == 'tool_result' and isinstance(b.get('tool_use_id'), str):
                done.add(b['tool_use_id'])
    out = []
    for i, c in enumerate(calls[-limit:]):
        item = {'index': i, 'command': c['command'], 'state': 'done' if c['id'] in done else 'running', 'time': c['time']}
        if raw:
            item['raw'] = c['raw']
        out.append(item)
    return out


# ---- AxonLoop-side display names (aliases) for transcripts; Claude's own files are never modified ----

def axonloop_home():
    return Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')


def _names_path():
    return axonloop_home() / 'workspace-names.json'


def load_names():
    try:
        data = json.loads(_names_path().read_text('utf8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


def _subagents(sess_dir, now):
    """All subagent transcripts of one session as (agentId, path, mtime). Metadata is read only for the recent ones
    (see scan): an old subagent cannot be running, so its meta.json is never opened."""
    out = []
    try:
        with os.scandir(os.path.join(sess_dir, 'subagents')) as it:
            for e in it:
                m = AGENT_FILE.match(e.name)
                if not m:
                    continue
                try:
                    mtime = e.stat().st_mtime
                except OSError:
                    continue
                out.append({'agentId': m.group(1), 'path': e.path, 'mtime': mtime})
    except OSError:
        return out
    out.sort(key=lambda a: a['mtime'], reverse=True)
    return out


def _iso(ts):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)) if ts else None


def scan(now=None):
    """Full read of the Claude Code projects folder. Missing folder -> status 'empty'."""
    now = time.time() if now is None else now
    root = claude_dir() / 'projects'
    checked = _iso(now)
    _registry.clear()
    if not root.is_dir():
        return {'status': 'empty', 'checkedAt': checked, 'items': [], 'total': 0, 'truncated': False,
                'source': 'claude-projects-dir'}, []
    projects, agents = [], []
    names = load_names()
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    for folder in folders[:MAX_PROJECTS]:
        sessions = []
        files = []
        for f in folder.iterdir():
            if f.is_file() and f.name.endswith('.jsonl') and UUID.match(f.name[:-6]):
                try:
                    files.append((f, f.stat()))
                except OSError:
                    pass
        files.sort(key=lambda x: x[1].st_mtime, reverse=True)
        cwd = None
        for f, st in files[:MAX_SESSIONS]:
            sid = f.name[:-len('.jsonl')]
            info = _head(str(f), st.st_size, st.st_mtime)
            cwd = cwd or info['cwd']
            subs = _subagents(folder / sid, now)
            state = 'active' if now - st.st_mtime <= ACTIVE_S else 'idle'
            tid = transcript_id(f)
            _registry[tid] = {'path': os.path.abspath(f), 'kind': 'session'}
            sub_items = []
            for a in subs:
                # Only subagents that are still running are listed (finished ones are counted, not shown).
                # A subagent untouched for ACTIVE_S cannot be running, so its meta.json is not read.
                if now - a['mtime'] > OPEN_MAX_S:
                    break  # subs are sorted newest first
                meta = _meta_cached(a['path'][:-len('.jsonl')] + '.meta.json', a['mtime'])
                a.update(type=meta.get('type'), description=meta.get('description'), finished=meta.get('finished', False),
                         parent=meta.get('parentAgentId'), depth=meta.get('spawnDepth'), model=meta.get('model'))
                if a['finished']:
                    continue
                # Quiet for a while is not the same as done: an agent waiting on a long tool call writes nothing.
                if now - a['mtime'] > ACTIVE_S and not _open_call(a['path']):
                    continue
                aid = transcript_id(a['path'])
                _registry[aid] = {'path': a['path'], 'kind': 'subagent'}
                sub_items.append({'agentId': a['agentId'], 'transcriptId': aid, 'kind': 'subagent', 'type': a['type'],
                                  'description': a['description'], 'finished': False, 'lastActivity': _iso(a['mtime']),
                                  'parentAgentId': a['parent'], 'spawnDepth': a['depth'], 'model': a['model']})
                if state == 'active':
                    agents.append({'sessionId': sid, 'folder': folder.name, 'project': info['cwd'], 'agentId': a['agentId'],
                                   'transcriptId': aid, 'kind': 'subagent', 'agentType': a['type'],
                                   'description': a['description'], 'lastActivity': _iso(a['mtime']),
                                   'parentAgentId': a['parent'], 'spawnDepth': a['depth'], 'model': a['model'],
                                   'state': 'active', 'source': 'transcript'})
            sessions.append({'id': sid, 'transcriptId': tid, 'kind': 'session', 'subagents': sub_items,
                             'cwd': info['cwd'], 'title': names.get(tid) or info['title'] or info['firstPrompt'],
                             'claudeTitle': info['title'] or info['firstPrompt'], 'alias': bool(names.get(tid)),
                             'firstPrompt': info['firstPrompt'], 'lastActivity': _iso(st.st_mtime), 'state': state,
                             'subagentCount': len(subs), 'subagentLastActivity': _iso(subs[0]['mtime']) if subs else None,
                             'matchedProcess': None, 'source': 'transcript',
                             # Bash commands of recently written sessions (running = no result yet); older ones are not read.
                             'bash': _bash_calls(str(f)) if now - st.st_mtime <= OPEN_MAX_S else []})
        latest = files[0][1].st_mtime if files else None
        projects.append({'folder': folder.name, 'path': cwd, 'decoded': bool(cwd), 'sessionCount': len(files),
                         'lastActivity': _iso(latest), 'sessions': sessions, 'sessionTotal': len(files)})
    projects.sort(key=lambda p: p['lastActivity'] or '', reverse=True)
    agents.sort(key=lambda a: a['lastActivity'] or '', reverse=True)
    value = {'status': 'ok' if projects else 'empty', 'checkedAt': checked, 'items': projects,
             'total': len(folders), 'truncated': len(folders) > MAX_PROJECTS, 'source': 'claude-projects-dir'}
    return value, agents[:MAX_AGENTS]


def discovered():
    now = time.time()
    if _cache['value'] is None or now - _cache['at'] > CACHE_S:
        projects, agents = scan(now)
        _cache.update(at=now, value={'projects': projects,
                                     'agents': {'status': 'ok' if agents else 'empty', 'checkedAt': projects['checkedAt'],
                                                'items': agents, 'source': 'transcript-subagents'},
                                     'processes': {'status': 'unsupported', 'checkedAt': None, 'items': [],
                                                   'source': 'os-process-list',
                                                   'reason': 'Process discovery is not ported to the hub yet'}})
    return _cache['value']


_fl_cache = {'at': 0.0, 'items': []}


def _axonloop_projects():
    """AxonLoop-registered projects (the hub's own registry), shaped as workspace projects. Failures show as none.
    The registry probes each project's worker, so the answer is reused for 10 seconds."""
    now = time.time()
    if now - _fl_cache['at'] < 10:
        return _fl_cache['items']
    try:
        from axonloop.core import registry  # the hub's module; importable because the hub runs from the dashboard folder
        items = registry.projects()
    except Exception:
        items = []
    _fl_cache.update(at=now, items=_shape_axonloop(items))
    return _fl_cache['items']


def _shape_axonloop(items):
    out = []
    for p in items:
        root = str(p.get('root') or '')
        if not root:
            continue
        out.append({'id': 'fl:' + root.replace('\\', '/').lower(), 'name': p.get('name') or Path(root).name, 'path': root,
                    'source': 'axonloop', 'version': p.get('version'), 'online': bool(p.get('online'))})
    return out


# Replaceable in tests so they never read the owner's real AxonLoop registry.
AXONLOOP_PROJECTS = _axonloop_projects


_added = {}  # folders opened from the workspace that are not AxonLoop projects; kept in memory for this hub process


def _norm(path):
    return os.path.normcase(os.path.abspath(str(path)))


def project_for_path(path):
    """Existing project (AxonLoop-registered or opened here) for a folder, or None."""
    want = _norm(path)
    for p in list(AXONLOOP_PROJECTS()) + list(_added.values()):
        if _norm(p['path']) == want:
            return p
    return None


def open_project(path, name=None):
    """POST projects: an AxonLoop project returns its existing entry; any other folder is opened read-only in memory."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError('path is required')
    existing = project_for_path(path)
    if existing:
        return existing
    folder = Path(path).expanduser()
    if not folder.is_dir():
        raise ValueError('Folder not found')
    key = sha256(_norm(folder).encode('utf8')).hexdigest()[:10]
    proj = {'id': 'ws:' + key, 'name': (name or '').strip()[:120] or folder.name, 'path': str(folder),
            'source': 'path', 'version': None, 'online': False}
    _added[proj['id']] = proj
    return proj


def history_for_project(project_id):
    """Claude Code sessions of one project folder, read from the transcripts (the folder is found by the path)."""
    proj = next((p for p in list(AXONLOOP_PROJECTS()) + list(_added.values()) if p['id'] == project_id), None)
    if not proj:
        return None
    want = _norm(proj['path'])
    encoded = re.sub(r'[^A-Za-z0-9]', '-', str(proj['path']))
    for item in discovered()['projects']['items']:
        if item['folder'] == encoded or (item.get('path') and _norm(item['path']) == want):
            return item['sessions']
    return []


PREVIEW_MAX = 500 * 1024
LIST_MAX = 500


def list_files(project_id, relative):
    """Read-only folder listing or text preview inside a project folder. Anything outside the folder is refused."""
    proj = next((p for p in list(AXONLOOP_PROJECTS()) + list(_added.values()) if p['id'] == project_id), None)
    if not proj:
        raise LookupError('Unknown project')
    root = os.path.normcase(os.path.realpath(proj['path']))
    target = os.path.realpath(os.path.join(proj['path'], relative or ''))
    if os.path.commonpath([root, os.path.normcase(target)]) != root:
        raise PermissionError('Outside the project folder')
    if os.path.isdir(target):
        entries = []
        for e in os.scandir(target):
            entries.append({'name': e.name, 'directory': e.is_dir(follow_symlinks=False)})
        entries.sort(key=lambda x: (not x['directory'], x['name'].lower()))
        return {'entries': entries[:LIST_MAX], 'truncated': len(entries) > LIST_MAX}
    if os.path.isfile(target):
        if os.path.getsize(target) > PREVIEW_MAX:
            return {'content': f'(file is larger than {PREVIEW_MAX // 1024} KB; not shown)'}
        data = Path(target).read_bytes()
        if b'\0' in data:
            return {'content': '(binary file; not shown)'}
        return {'content': data.decode('utf8', 'replace')}
    raise LookupError('Not found')


def state():
    d = discovered()
    return {'mode': 'live', 'projects': AXONLOOP_PROJECTS() + list(_added.values()), 'sessions': [], 'terminals': [], 'agents': [], 'discovered': d,
            'partialText': {}, 'pendingApprovals': [],
            'capabilities': {'sdk': False, 'pty': False, 'xterm': False, 'transcripts': True},
            'resources': {'hostFree': None, 'hostTotal': None, 'serverRss': None, 'uptime': None, 'databaseBytes': 0}}


# ---- transcript reading (tail, bounded) ----

def _inputs(inp):
    if not isinstance(inp, dict):
        return ''
    for k in ('command', 'file_path', 'path', 'pattern', 'url', 'description', 'prompt'):
        if isinstance(inp.get(k), str):
            return inp[k]
    return json.dumps(inp)[:300]


DIFF_MAX = 400  # lines per tool call


def _diff(name, inp):
    """Red/green lines for file-changing tools: [{'op': '-'|'+', 'text': ...}], or None. Shows what the tool was given."""
    if not isinstance(inp, dict):
        return None
    pairs = []
    if name == 'Edit':
        pairs = [(inp.get('old_string'), inp.get('new_string'))]
    elif name == 'MultiEdit' and isinstance(inp.get('edits'), list):
        pairs = [(e.get('old_string'), e.get('new_string')) for e in inp['edits'] if isinstance(e, dict)]
    elif name == 'Write' and isinstance(inp.get('content'), str):
        pairs = [(None, inp['content'])]
    else:
        return None
    lines = []
    for old, new in pairs:
        if isinstance(old, str) and old:
            lines += [{'op': '-', 'text': redact(x)} for x in old.split('\n')]
        if isinstance(new, str) and new:
            lines += [{'op': '+', 'text': redact(x)} for x in new.split('\n')]
    if not lines:
        return None
    if len(lines) > DIFF_MAX:
        lines = lines[:DIFF_MAX] + [{'op': ' ', 'text': f'… {len(lines) - DIFF_MAX} more lines'}]
    return lines


def normalize(o, kind):
    """One parsed JSONL line -> list of {role, text, time, tool?}. Meta lines are skipped; sidechain lines only in subagents."""
    if not isinstance(o, dict) or o.get('type') not in ('user', 'assistant') or o.get('isMeta') is True:
        return []
    if kind != 'subagent' and o.get('isSidechain') is True:
        return []
    msg = o.get('message')
    if not isinstance(msg, dict):
        return []
    role, when, out = o['type'], o.get('timestamp') if isinstance(o.get('timestamp'), str) else None, []
    model = msg.get('model') if isinstance(msg.get('model'), str) else None
    content = msg.get('content')
    if isinstance(content, str):
        text = content.strip() if role == 'assistant' else WRAPPER.sub(' ', content).strip()
        if text and not text.startswith('Caveat:'):
            out.append({'role': role, 'text': _clip(redact(text), TEXT_MAX), 'time': when})
        return out
    if not isinstance(content, list):
        return out
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get('type') == 'text' and isinstance(b.get('text'), str):
            text = b['text'].strip() if role == 'assistant' else WRAPPER.sub(' ', b['text']).strip()
            if text and not text.startswith('Caveat:'):
                out.append({'role': role, 'text': _clip(redact(text), TEXT_MAX), 'time': when, 'model': model})
        elif b.get('type') == 'thinking' and role == 'assistant' and isinstance(b.get('thinking'), str):
            text = b['thinking'].strip()
            if text:
                out.append({'role': 'assistant', 'text': _clip(redact(text), TEXT_MAX), 'time': when,
                            'thinking': True, 'model': model})
        elif b.get('type') == 'tool_use':
            name = str(b.get('name') or 'tool')[:80]
            out.append({'role': 'assistant', 'text': _clip(redact(_inputs(b.get('input'))), TEXT_MAX), 'time': when,
                        'model': model, 'tool': {'name': name, 'kind': 'use'}, 'diff': _diff(name, b.get('input'))})
        elif b.get('type') == 'tool_result':
            inner = b.get('content')
            raw = inner if isinstance(inner, str) else ' '.join(x.get('text', '') for x in inner or []
                                                                 if isinstance(x, dict) and x.get('type') == 'text')
            out.append({'role': 'user', 'text': _clip(redact(raw), TEXT_MAX), 'time': when,
                        'tool': {'name': None, 'kind': 'result', 'error': b.get('is_error') is True}})
    return out


def read_tail(tid, limit=DEFAULT_LIMIT, before=None):
    if not isinstance(tid, str) or not ID_RE.match(tid):
        raise ValueError('Invalid transcript id')
    entry = _registry.get(tid)
    if entry is None:
        discovered()
        entry = _registry.get(tid)
    if entry is None:
        raise LookupError('Transcript not found')
    path = Path(entry['path']).resolve()
    root = (claude_dir() / 'projects').resolve()
    if root not in path.parents or not path.is_file():
        raise LookupError('Transcript not found')
    limit = min(max(1, int(limit or DEFAULT_LIMIT)), MAX_LIMIT)
    size = path.stat().st_size
    end = size if before is None else min(max(0, int(before)), size)
    start = max(0, end - TAIL_BYTES)
    with open(path, 'rb') as f:
        f.seek(start)
        data = f.read(end - start)
    base = start
    if start > 0:
        nl = data.find(b'\n')
        if nl < 0:
            return {'id': tid, 'kind': entry['kind'], 'total': 0, 'messages': [], 'nextCursor': start, 'offset': end}
        data, base = data[nl + 1:], start + nl + 1
    parsed, pos = [], base
    for raw in data.split(b'\n'):  # an unfinished last line fails json.loads and is skipped
        line_start, pos = pos, pos + len(raw) + 1
        try:
            o = json.loads(raw.decode('utf8', 'replace'))
        except ValueError:
            continue
        msgs = normalize(o, entry['kind'])
        if msgs:
            parsed.append((line_start, msgs))
    total = sum(len(m) for _, m in parsed)
    picked, count, cut = [], 0, None
    for line_start, msgs in reversed(parsed):
        if count >= limit:
            cut = line_start
            break
        picked.append(msgs)
        count += len(msgs)
    messages = [m for msgs in reversed(picked) for m in msgs]
    next_cursor = cut if cut is not None else (base if base > 0 else None)
    return {'id': tid, 'kind': entry['kind'], 'total': total, 'messages': messages, 'nextCursor': next_cursor, 'offset': end}


# ---- HTTP ----

def _redirect(h, to):
    h.send_response(302)
    h.send_header('Location', to)
    h.send_header('Content-Length', '0')
    h.end_headers()


def _file(h, name):
    body = (UI_DIR / name).read_bytes()
    h.send_response(200)
    h.send_header('Content-Type', UI_FILES[name])
    h.send_header('Content-Length', str(len(body)))
    h.send_header('Content-Security-Policy', CSP)
    h.send_header('X-Content-Type-Options', 'nosniff')
    h.send_header('Cache-Control', 'no-cache')
    h.end_headers()
    h.wfile.write(body)


def _authed(h):
    got = h.headers.get('x-workspace-token', '')
    return bool(got) and hmac.compare_digest(got, TOKEN)




WS_MAX = 16            # open live sockets at once (each holds one hub thread)
WS_SUBS_MAX = 8        # transcript subscriptions per socket (the UI asks for at most this many)
WS_TICK_S = 1.0        # how often each socket checks its transcripts for new lines
WS_BEAT_S = 15.0       # ping interval, which also detects a client that has gone away
WS_AUTH_S = 10.0       # a socket must authenticate within this time
FOLLOW_CHUNK = 1024 * 1024
_ws_lock = threading.Lock()
_ws_open = [0]


def read_new(path, pos, kind):
    """Complete transcript lines after byte offset `pos` -> (messages, new offset). An unfinished last line waits."""
    size = os.path.getsize(path)
    if size < pos:
        pos = 0  # truncated or replaced: start again from the top
    if size == pos:
        return [], pos
    with open(path, 'rb') as f:
        f.seek(pos)
        chunk = f.read(min(size - pos, FOLLOW_CHUNK))
    end = chunk.rfind(b'\n')
    if end < 0:
        return [], pos
    msgs = []
    for raw in chunk[:end].split(b'\n'):
        try:
            msgs.extend(normalize(json.loads(raw.decode('utf8', 'replace')), kind))
        except ValueError:
            continue
    return msgs, pos + end + 1


def _transcript_entry(tid):
    """Registry entry for a transcript id, or None. Ids are checked before lookup; paths were verified at scan time."""
    if not isinstance(tid, str) or not ID_RE.match(tid):
        return None
    entry = _registry.get(tid)
    if entry is None:
        discovered()
        entry = _registry.get(tid)
    return entry


_chat_procs = {}      # transcript id -> Popen of a running `claude -p --resume`
_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _claude_argv(sid):
    """Argv for resuming a session. Only fixed strings and a validated UUID; the message never goes on argv."""
    exe = shutil.which('claude')
    if not exe:
        raise RuntimeError('The claude CLI was not found on PATH.')
    # stream-json with partial messages: text arrives as deltas while the reply is generated.
    args = ['-p', '--resume', sid, '--output-format', 'stream-json', '--verbose', '--include-partial-messages']
    if os.environ.get('AXONLOOP_CHAT_SAFE') != '1':
        args += ['--permission-mode', 'bypassPermissions']  # full rights for the GUI chat; set AXONLOOP_CHAT_SAFE=1 to keep prompts
    if exe.lower().endswith(('.cmd', '.bat')):
        return ['cmd.exe', '/d', '/c', exe] + args
    return [exe] + args


QUEUE_MAX = 20
QUEUE_TICK_S = 5.0
_queues = {}            # transcript id -> [message, ...] waiting until the session is idle
_queue_thread = [None]


def _chat_event(tid, packet):
    buf = _chat_streams.setdefault(tid, {'events': []})['events']
    if len(buf) < CHAT_EVENTS_MAX:
        buf.append(packet)


def _enqueue(tid, text):
    q = _queues.setdefault(tid, [])
    if len(q) >= QUEUE_MAX:
        raise ValueError('The queue for this session is full (%d messages).' % QUEUE_MAX)
    q.append(text)
    _chat_event(tid, {'type': 'chat-queue', 'id': tid, 'pending': len(q)})
    if _queue_thread[0] is None:
        _queue_thread[0] = threading.Thread(target=_queue_loop, daemon=True)
        _queue_thread[0].start()
    return {'queued': len(q)}


def _queue_loop():
    """Delivers queued messages, oldest first, as soon as each session is idle. A message is dropped only when it can
    never be sent (session or folder gone); a busy session just keeps it waiting."""
    while True:
        time.sleep(QUEUE_TICK_S)
        for tid in list(_queues):
            q = _queues.get(tid)
            if not q:
                continue
            try:
                send_message(tid, q[0], 'queue', from_queue=True)
            except BlockingIOError:
                continue
            except (LookupError, ValueError, RuntimeError, OSError) as exc:
                q.pop(0)
                _chat_event(tid, {'type': 'chat-done', 'id': tid, 'code': None, 'error': 'Queued message not sent: %s' % exc})
                _chat_event(tid, {'type': 'chat-queue', 'id': tid, 'pending': len(q)})
                continue
            q.pop(0)
            _chat_event(tid, {'type': 'chat-queue', 'id': tid, 'pending': len(q)})


def send_message(tid, text, mode='queue', from_queue=False):
    """Continue a main Claude Code session with `claude -p --resume` in the session's own folder. Claude Code
    appends the reply to the same transcript, so the live tail shows it.
    While the session is active in Claude Code: mode 'queue' keeps the message until the session is idle; mode 'now'
    sends it immediately (the reply can interleave with what is typed in Claude Code). A reply from this hub that is
    still running always makes a new message wait."""
    entry = _transcript_entry(tid)
    if entry is None:
        raise LookupError('Unknown transcript.')
    if entry['kind'] != 'session':
        raise ValueError('Only main sessions can be continued; subagent transcripts are read-only.')
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Message is empty.')
    if len(text) > 20000:
        raise ValueError('Message is too long (20000 characters max).')
    if mode not in ('queue', 'now'):
        raise ValueError('Unknown send mode.')
    path = entry['path']
    sid = os.path.basename(path)[:-len('.jsonl')]
    if not UUID.match(sid):
        raise ValueError('Unsupported session file name.')
    proc = _chat_procs.get(tid)
    if proc is not None and proc.poll() is None:
        if mode == 'queue' and not from_queue:
            return _enqueue(tid, text)
        raise BlockingIOError('A reply is already running for this session.')
    st = os.stat(path)
    if time.time() - st.st_mtime <= ACTIVE_S and not (mode == 'now' and not from_queue):
        if from_queue:
            raise BlockingIOError('Still active in Claude Code.')
        return _enqueue(tid, text)
    cwd = _head(path, st.st_size, st.st_mtime).get('cwd')
    if not cwd or not os.path.isdir(cwd):
        raise ValueError('The session folder no longer exists.')
    # The permission bridge answers AskUserQuestion from the chat; with no hub URL it is simply not attached.
    run, cfg = chatbridge.start_run(tid, axonloop_home())
    argv = _claude_argv(sid)
    if run:
        argv += ['--mcp-config', str(cfg), '--permission-prompt-tool', 'mcp__fl_bridge__ask']
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    except OSError:
        chatbridge.end_run(run, cfg)
        raise
    proc.fl_bridge = (run, cfg)
    proc.stdin.write(text.encode('utf8'))
    proc.stdin.close()
    _chat_procs[tid] = proc
    _chat_streams.setdefault(tid, {'events': []})  # keep the buffer: subscribers keep their read position
    threading.Thread(target=_pump, args=(tid, proc), daemon=True).start()
    return {'started': True, 'pid': proc.pid}


CHAT_EVENTS_MAX = 5000
_chat_streams = {}  # transcript id -> {'events': [chat-delta / chat-done packets]}, forwarded to WebSocket subscribers


def _pump(tid, proc):
    """Reads the claude process's stream-json output and records text deltas as chat events."""
    events = _chat_streams[tid]['events']

    def add(packet):
        if len(events) < CHAT_EVENTS_MAX:
            events.append(packet)

    try:
        for raw in proc.stdout:
            try:
                o = json.loads(raw.decode('utf8', 'replace'))
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get('type') != 'stream_event':
                continue
            ev = o.get('event') if isinstance(o.get('event'), dict) else {}
            delta = ev.get('delta') if isinstance(ev.get('delta'), dict) else {}
            if delta.get('type') == 'text_delta' and isinstance(delta.get('text'), str):
                add({'type': 'chat-delta', 'id': tid, 'text': delta['text'][:4000]})
    except (OSError, ValueError):
        pass
    finally:
        code = proc.wait()
        try:
            proc.stdout.close()
        except OSError:
            pass
        chatbridge.end_run(*getattr(proc, 'fl_bridge', (None, None)))
        add({'type': 'chat-done', 'id': tid, 'code': code, 'error': None if code == 0 else 'Claude exited with code %s' % code})


USAGE_S = 60.0
USAGE_NOTE = ('Estimated from token counts in local Claude Code transcripts. Your plan limits are not visible to local '
              'tools, so this is not your quota.')
_usage = {'at': 0.0, 'value': None}


def _usage_ts(text, fallback):
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()
    except (AttributeError, TypeError, ValueError):
        return fallback


def usage_summary(now=None):
    """Tokens written in the last 5 hours and 24 hours, summed from `message.usage` in the transcripts. Cache reads
    are reported apart because they are not counted the same way as new input or output. Cached for USAGE_S."""
    now = time.time() if now is None else now
    if _usage['value'] is not None and now - _usage['at'] < USAGE_S:
        return _usage['value']
    five = day = cache5 = 0
    seen = set()  # streamed replies repeat the same message id and usage on every chunk: count each message once
    base = claude_dir() / 'projects'
    try:
        files = [p for p in base.rglob('*.jsonl') if now - p.stat().st_mtime <= 86400] if base.is_dir() else []
    except OSError:
        files = []
    for f in files:
        try:
            fallback = f.stat().st_mtime
            with open(f, 'rb') as fh:
                for raw in fh:
                    if b'"usage"' not in raw:
                        continue
                    try:
                        o = json.loads(raw.decode('utf8', 'replace'))
                    except ValueError:
                        continue
                    u = (o.get('message') or {}).get('usage') if isinstance(o, dict) and isinstance(o.get('message'), dict) else None
                    if not isinstance(u, dict):
                        continue
                    mid = o['message'].get('id') if isinstance(o.get('message'), dict) else None
                    if isinstance(mid, str):
                        if mid in seen:
                            continue
                        seen.add(mid)
                    ts = _usage_ts(o.get('timestamp') if isinstance(o.get('timestamp'), str) else '', fallback)
                    if now - ts > 86400 or ts > now + 60:
                        continue
                    n = sum(int(u.get(k) or 0) for k in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens') if isinstance(u.get(k), (int, float)))
                    cr = int(u.get('cache_read_input_tokens') or 0) if isinstance(u.get('cache_read_input_tokens'), (int, float)) else 0
                    day += n
                    if now - ts <= 5 * 3600:
                        five += n
                        cache5 += cr
        except OSError:
            continue
    value = {'fiveHour': five, 'day': day, 'cacheReads5h': cache5, 'files': len(files), 'estimate': True, 'note': USAGE_NOTE}
    _usage.update(at=now, value=value)
    return value


FL_SUMMARY_S = 30.0
_fl_summary = {}  # project path -> (time, summary)


def axonloop_summary(pid):
    """AxonLoop plan summary of one registered project, from the read-only `axonloop.py answer summary` command run in
    that project. Cached for FL_SUMMARY_S. The plan itself is never opened here."""
    # Registered AxonLoop projects only: an opened plain folder is never executed.
    proj = next((p for p in AXONLOOP_PROJECTS() if p.get('id') == pid), None)
    if proj is None:
        raise LookupError('Unknown project.')
    root = proj.get('path') or ''
    fl = os.path.join(root, '.axonloop', 'axonloop.py')
    if not os.path.isfile(fl):
        return {'installed': False}
    hit = _fl_summary.get(root)
    if hit and time.time() - hit[0] < FL_SUMMARY_S:
        return hit[1]
    try:
        out = subprocess.run([sys.executable, fl, 'answer', 'summary'], cwd=root, capture_output=True, text=True,
                             timeout=20, creationflags=_NO_WINDOW)
        value = json.loads(out.stdout) if out.returncode == 0 else {'error': (out.stderr or 'failed')[-300:]}
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        value = {'error': str(exc)[:200]}
    if not isinstance(value, dict):
        value = {'error': 'unexpected output'}
    value['installed'] = True
    _fl_summary[root] = (time.time(), value)
    return value


def _same_origin(origin, host):
    """Browsers always send Origin on WebSocket handshakes; only this hub's own page may open one."""
    return urlsplit(origin).netloc.lower() == (host or '').lower()


def _ws_send(sock, obj):
    sock.sendall(wsproto.encode_frame(wsproto.OP_TEXT, json.dumps(obj)))


def _ws_message(sock, msg, subs):
    kind = msg.get('type')
    if kind == 'subscribe-transcript':
        tid = msg.get('id')
        if len(subs) >= WS_SUBS_MAX and tid not in subs:
            return _ws_send(sock, {'type': 'transcript-error', 'id': str(tid)[:40], 'error': 'Too many subscriptions (max 8)'})
        entry = _transcript_entry(tid)
        if entry is None:
            return _ws_send(sock, {'type': 'transcript-error', 'id': str(tid)[:40], 'error': 'Transcript not found'})
        size = os.path.getsize(entry['path'])
        off = msg.get('offset')
        pos = off if isinstance(off, int) and 0 <= off <= size else size  # the tail read gives the offset: no gap, no repeat
        chat = _chat_streams.get(tid, {}).get('events', [])
        subs[tid] = {'path': entry['path'], 'kind': entry['kind'], 'pos': pos, 'chat_pos': len(chat)}
        _ws_send(sock, {'type': 'transcript-subscribed', 'id': tid, 'kind': entry['kind'], 'offset': pos})
    elif kind == 'unsubscribe-transcript':
        subs.pop(msg.get('id'), None)


def ws_serve(h):
    """WebSocket at /hub/workspace/ws (RFC 6455 via wsproto). First message must be {type:'auth', token}.
    Then the client subscribes to transcripts; new lines arrive as transcript-append packets."""
    if h.headers.get('Sec-WebSocket-Version') != '13' or not wsproto.is_upgrade(h.headers):
        return h.send_error(400)
    if not _same_origin(h.headers.get('Origin') or '', h.headers.get('Host')) and h.headers.get('Origin'):
        return h.send_error(403)
    with _ws_lock:
        if _ws_open[0] >= WS_MAX:
            return h.send_error(503)
        _ws_open[0] += 1
    sock = h.connection
    subs, authed = {}, False
    started = beat = disc_at = time.time()
    disc_sig = None  # digest of the discovered list; a change is pushed as {type:'changed'} so the client re-reads state
    try:
        h.wfile.write(wsproto.handshake_response(h.headers.get('Sec-WebSocket-Key', '')))
        h.wfile.flush()
        h.close_connection = True
        reader = wsproto.Reader(sock)
        while True:
            ready, _, _ = select.select([sock], [], [], WS_TICK_S)
            if ready:
                if not reader.feed():
                    break
                for op, data in reader.frames():
                    if op == wsproto.OP_CLOSE:
                        sock.sendall(wsproto.close_frame(1000))
                        return
                    if op == wsproto.OP_PING:
                        sock.sendall(wsproto.encode_frame(wsproto.OP_PONG, data))
                        continue
                    if op != wsproto.OP_TEXT:
                        continue
                    try:
                        msg = json.loads(data.decode('utf8'))
                    except ValueError:
                        continue
                    if not isinstance(msg, dict):
                        continue
                    if not authed:
                        if msg.get('type') == 'auth' and hmac.compare_digest(str(msg.get('token') or ''), TOKEN):
                            authed = True
                            _ws_send(sock, {'type': 'ready'})
                            continue
                        sock.sendall(wsproto.close_frame(4401, 'Unauthorized'))
                        return
                    _ws_message(sock, msg, subs)
            elif not authed and time.time() - started > WS_AUTH_S:
                sock.sendall(wsproto.close_frame(4401, 'Unauthorized'))
                return
            for tid, sub in list(subs.items()):
                try:
                    msgs, sub['pos'] = read_new(sub['path'], sub['pos'], sub['kind'])
                except OSError:
                    subs.pop(tid, None)
                    _ws_send(sock, {'type': 'transcript-error', 'id': tid, 'error': 'Transcript not found'})
                    continue
                if msgs:
                    _ws_send(sock, {'type': 'transcript-append', 'id': tid, 'messages': msgs, 'offset': sub['pos']})
                # Streamed reply text for this transcript (sent once per event, in order).
                chat = _chat_streams.get(tid, {}).get('events', [])
                while sub.get('chat_pos', 0) < len(chat):
                    _ws_send(sock, chat[sub['chat_pos']])
                    sub['chat_pos'] = sub.get('chat_pos', 0) + 1
            if authed and time.time() - disc_at >= CACHE_S:
                disc_at = time.time()
                sig = sha256(json.dumps(discovered()['projects'], sort_keys=True, default=str).encode('utf8')).hexdigest()
                if sig != disc_sig:
                    if disc_sig is not None:
                        _ws_send(sock, {'type': 'changed'})  # new or ended sessions, active/idle changes
                    disc_sig = sig
            if time.time() - beat > WS_BEAT_S:
                sock.sendall(wsproto.encode_frame(wsproto.OP_PING))
                beat = time.time()
    except (OSError, ValueError):
        pass  # the client went away or sent a bad frame
    finally:
        with _ws_lock:
            _ws_open[0] -= 1
        h.close_connection = True


def _read_json(h):
    length = int(h.headers.get('Content-Length') or 0)
    if length < 0 or length > 1024 * 1024:
        raise ValueError('Request body too large')
    raw = h.rfile.read(length) if length else b'{}'
    data = json.loads(raw.decode('utf8') or '{}')
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object')
    return data


def _api(h, method, name, query):
    if name == 'bootstrap' and method == 'GET':
        return h._json(200, {'token': TOKEN, 'state': state()})
    if not _authed(h):
        return h._json(403, {'error': 'Missing or invalid workspace token'})
    if method == 'GET' and name == 'state':
        return h._json(200, state())
    if method == 'GET' and name == 'history':
        sessions = history_for_project(query.get('projectId', [''])[0])
        if sessions is None:
            return h._json(404, {'error': 'Unknown project'})
        return h._json(200, sessions)
    if method == 'GET' and name == 'files':
        try:
            return h._json(200, list_files(query.get('projectId', [''])[0], query.get('relative', [''])[0]))
        except PermissionError as exc:
            return h._json(403, {'error': str(exc)})
        except LookupError as exc:
            return h._json(404, {'error': str(exc)})
    if method == 'GET' and name == 'usage':
        return h._json(200, usage_summary())
    if method == 'GET' and name == 'axonloop/summary':
        try:
            pid = (query.get('projectId') or [''])[0]
            return h._json(200, axonloop_summary(pid))
        except LookupError as exc:
            return h._json(404, {'error': str(exc)})
    if method == 'POST' and name == 'transcript/send':
        try:
            body = _read_json(h)
            return h._json(202, send_message(body.get('id'), body.get('text'), body.get('mode') or 'queue'))
        except BlockingIOError as exc:
            return h._json(409, {'error': str(exc)})
        except LookupError as exc:
            return h._json(404, {'error': str(exc)})
        except RuntimeError as exc:
            return h._json(503, {'error': str(exc)})
        except ValueError as exc:
            return h._json(400, {'error': str(exc)})
    if method == 'POST' and name == 'projects':
        try:
            body = _read_json(h)
            return h._json(200, open_project(body.get('path'), body.get('name')))
        except ValueError as exc:
            h.close_connection = True
            return h._json(400, {'error': str(exc)})
    if method == 'GET' and name == 'transcript':
        try:
            before = query.get('before', [None])[0]
            res = read_tail(query.get('id', [''])[0], int(query.get('limit', [DEFAULT_LIMIT])[0]),
                            int(before) if before not in (None, '') else None)
        except ValueError as exc:
            return h._json(400, {'error': str(exc)})
        except LookupError as exc:
            return h._json(404, {'error': str(exc)})
        return h._json(200, res)
    if method == 'GET' and name in ('approvals', 'projects', 'sessions'):
        return h._json(200, [])
    from axonloop.dashboard import workspace_ops  # lazy: workspace_ops imports this module
    if workspace_ops.handles(method, name):
        return workspace_ops.dispatch(h, method, name, query)
    # Not ported: anything that starts an SDK turn, a terminal, a live event stream or changes project files.
    h.close_connection = True
    return h._json(501, {'error': f'Not ported to the AxonLoop hub yet: {method} {name}'})


def route(h, path):
    """Entry point from hub.Handler for /hub/workspace and /hub/workspace/...; the host check already ran."""
    rel = path[len('/hub/workspace'):]
    method = h.command
    if rel == '':
        return _redirect(h, '/hub/workspace/')
    if rel.startswith('/api/'):
        return _api(h, method, rel[len('/api/'):], parse_qs(urlsplit(h.path).query))
    if rel == '/ws':
        if wsproto.is_upgrade(h.headers):
            return ws_serve(h)
        return h.send_error(404)
    if rel == '/' or rel == '/index.html':
        return _file(h, 'index.html')
    name = rel.lstrip('/')
    if name in UI_FILES and method == 'GET':
        return _file(h, name)
    h.send_error(404)
