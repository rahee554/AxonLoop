"""One persistent main Claude session per project, driven over stream-json stdin/stdout. Stdlib only.

Files under .axonloop/runtime/runner/: transcript.jsonl (one record per event), session.json (session id, model, pid).
The supervisor owns the process; owner messages arrive through inbox.jsonl and are written to the session's stdin.
"""
import json, subprocess, threading, time
from pathlib import Path

from axonloop.core import runnerchat

MODELS = ('haiku', 'sonnet', 'opus')
DEFAULT_MODEL = 'haiku'
SUBAGENT_TOOLS = ('Task', 'Agent')


def validate_model(v):
    return v in MODELS


def read_model(forge):
    """settings.json runner_model; falls back to the default when missing or invalid."""
    try:
        v = json.loads((Path(forge) / 'settings.json').read_text(encoding='utf-8')).get('runner_model')
    except (OSError, ValueError, AttributeError):
        return DEFAULT_MODEL
    return v if validate_model(v) else DEFAULT_MODEL


EFFORTS = ('low', 'medium', 'high')
DEFAULT_EFFORT = 'low'


def read_effort(forge):
    """settings.json runner_effort (the main agent's thinking effort); low when missing or invalid."""
    try:
        v = json.loads((Path(forge) / 'settings.json').read_text(encoding='utf-8')).get('runner_effort')
    except (OSError, ValueError, AttributeError):
        return DEFAULT_EFFORT
    return v if v in EFFORTS else DEFAULT_EFFORT


def build_command(exe, model=DEFAULT_MODEL, resume=None, bypass=False, effort=DEFAULT_EFFORT):
    cmd = [exe, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--setting-sources', 'project,local']
    if validate_model(model):
        cmd += ['--model', model]
    if effort in EFFORTS:
        cmd += ['--effort', effort]
    if resume:
        cmd += ['--resume', str(resume)]
    if bypass:
        cmd += ['--permission-mode', 'bypassPermissions']
    return cmd


def user_event(text):
    """One stdin line (with trailing newline) for a user message."""
    return json.dumps({'type': 'user', 'message': {'role': 'user', 'content': text}}, ensure_ascii=False) + '\n'


def _summary(inp):
    if not isinstance(inp, dict):
        return ''
    v = inp.get('command') or inp.get('description') or inp.get('file_path') or inp.get('pattern') or inp.get('path') or inp.get('url') or ''
    return str(v).replace('\n', ' ')[:160]


def records_from_event(e, ts=None):
    """Transcript records for one stream-json event: list of {role, text, ts[, tool]}."""
    ts = ts or time.time()
    if not isinstance(e, dict):
        return []
    t = e.get('type')
    if t == 'system' and e.get('subtype') == 'init':
        return [{'role': 'system', 'text': f"Session started ({e.get('model') or 'model'})", 'ts': ts, 'session_id': e.get('session_id')}]
    if t == 'result':
        txt = 'Turn finished' if not e.get('is_error') else f"Turn ended with an error ({e.get('subtype')})"
        return [{'role': 'system', 'text': txt, 'ts': ts}]
    if t != 'assistant' or e.get('parent_tool_use_id'):
        return []
    out = []
    for c in (e.get('message') or {}).get('content') or []:
        if not isinstance(c, dict):
            continue
        if c.get('type') == 'text' and str(c.get('text', '')).strip():
            out.append({'role': 'agent', 'text': c['text'].strip()[:4000], 'ts': ts})
        elif c.get('type') == 'tool_use':
            name = str(c.get('name') or 'tool'); inp = c.get('input') or {}
            if name in SUBAGENT_TOOLS:
                out.append({'role': 'subagent', 'text': str((inp.get('description') or inp.get('prompt') or name))[:160], 'ts': ts, 'tool': name})
            else:
                out.append({'role': 'tool', 'text': _summary(inp), 'ts': ts, 'tool': name})
    return out


def parse_line(line, ts=None):
    try:
        e = json.loads(line)
    except ValueError:
        return None, []
    return e, records_from_event(e, ts)


def transcript_chat(d, limit=300):
    """Owner messages and agent-cycle replies (chat.jsonl) merged with the live transcript, oldest first."""
    d = Path(d)
    recs = runnerchat._records(d / 'chat.jsonl') + runnerchat._records(d / 'transcript.jsonl')
    recs.sort(key=lambda r: r.get('ts') or 0)
    out = []
    for r in recs[-limit:]:
        m = {'role': r.get('role', 'agent'), 'text': r.get('text', ''), 'ts': r.get('ts')}
        if r.get('tool'):
            m['tool'] = r['tool']
        out.append(m)
    return out


def read_session(d):
    try:
        v = json.loads((Path(d) / 'session.json').read_text(encoding='utf-8'))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def write_session(d, **kw):
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    cur = read_session(d); cur.update(kw)
    tmp = d / 'session.tmp'; tmp.write_text(json.dumps(cur, indent=2), encoding='utf-8'); tmp.replace(d / 'session.json')


def info(d, alive_fn, forge=None):
    """Status block for the API: {alive, session_id, model}."""
    s = read_session(d)
    return {'alive': bool(s.get('pid')) and alive_fn(s.get('pid')), 'session_id': s.get('session_id'),
            'model': s.get('model') or (read_model(forge) if forge else DEFAULT_MODEL)}


class Session:
    def __init__(self, d, cmd, cwd, env=None, log=None):
        self.log = log; self.d = Path(d); self.cmd = cmd; self.cwd = cwd; self.env = env
        self.p = None; self.turns_done = 0; self.last_result = None; self._reader = None; self.session_id = None

    def start(self, first_text):
        self.p = subprocess.Popen(self.cmd, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        write_session(self.d, pid=self.p.pid, model=self._model(), started=time.time(), ended=None)
        self._reader = threading.Thread(target=self._read, daemon=True); self._reader.start()
        self.send(first_text)

    def _model(self):
        return self.cmd[self.cmd.index('--model') + 1] if '--model' in self.cmd else DEFAULT_MODEL

    def alive(self):
        return self.p is not None and self.p.poll() is None

    def send(self, text):
        """Write one user message to the running session; False when it is not running."""
        if not self.alive():
            return False
        try:
            self.p.stdin.write(user_event(text).encode('utf-8')); self.p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _read(self):
        log = open(self.log, 'ab') if getattr(self, 'log', None) else None
        for raw in self.p.stdout:
            if log:
                log.write(raw); log.flush()
            e, recs = parse_line(raw.decode('utf-8', 'replace'))
            if e is None:
                continue
            if e.get('type') == 'system' and e.get('subtype') == 'init' and e.get('session_id'):
                self.session_id = e['session_id']; write_session(self.d, session_id=self.session_id)
            if e.get('type') == 'result':
                self.last_result = e; self.turns_done += 1
            for r in recs:
                runnerchat._append(self.d / 'transcript.jsonl', r)

    def close(self, timeout=20):
        """Graceful stop: close stdin, wait, then kill."""
        if not self.p:
            return
        try:
            self.p.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            try:
                self.p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        if self._reader:
            self._reader.join(timeout=3)
        write_session(self.d, pid=None, ended=time.time())
        runnerchat._append(self.d / 'transcript.jsonl', {'role': 'system', 'text': 'Session ended', 'ts': time.time()})
