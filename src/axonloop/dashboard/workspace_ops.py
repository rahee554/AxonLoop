"""Claude Workspace operations: project overview, runner and settings (through the AxonLoop CLI), transcript rename and
delete (to a trash folder), and Bash process matching/kill. Routed from workspace._api; same workspace token rules.

Nothing here edits a Claude transcript, a plan.json or a project file directly: project changes go through axonloop.py.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from axonloop.dashboard import workspace as ws

OVERVIEW_S = 10.0
CLI_TIMEOUT_S = 60
RUNNER_ACTIONS = ('start', 'stop')
TITLE_MAX = 120
CANDIDATES_MAX = 20
FRAGMENT_LEN = 80
FRAGMENT_MIN = 4
CMDLINE_CLIP = 200
SETTING_KEYS = ('mode', 'total', 'haiku', 'sonnet', 'opus', 'depth')
MODES = ('standard', 'autonomous')   # 'dev' needs an explicit isolation confirmation in the CLI: not offered here
INT_KEYS = {'total': (1, 1000), 'haiku': (0, 1000), 'sonnet': (0, 1000), 'opus': (0, 1000), 'depth': (1, 3)}
_overview = {}   # project id -> (time, value)

ROUTES = {('GET', 'project/overview'), ('POST', 'project/runner'), ('GET', 'project/settings'),
          ('POST', 'project/settings'), ('POST', 'transcript/rename'), ('POST', 'transcript/delete'),
          ('GET', 'bash/processes'), ('POST', 'bash/kill')}


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def handles(method, name):
    return (method, name) in ROUTES


# ---- AxonLoop CLI ----

def _project(pid):
    # Only AxonLoop-registered projects: a folder opened from the workspace is never executed (its axonloop.py could be planted).
    proj = next((p for p in ws.AXONLOOP_PROJECTS() if p.get('id') == pid), None)
    if proj is None:
        raise Refused(404, 'Unknown project.')
    return proj


def _fl_path(proj):
    root = proj.get('path') or ''
    fl = os.path.join(root, '.axonloop', 'axonloop.py')
    return root, fl, os.path.isfile(fl)


def _run_fl(root, fl, args, timeout=CLI_TIMEOUT_S):
    """Run `axonloop.py <args>` in the project root (argv list, no shell). -> (returncode, stdout, stderr)."""
    try:
        out = subprocess.run([sys.executable, fl] + list(args), cwd=root, capture_output=True, text=True,
                             encoding='utf8', errors='replace', timeout=timeout, creationflags=ws._NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise Refused(503, 'The AxonLoop command timed out.')
    except OSError as exc:
        raise Refused(503, 'Could not run AxonLoop: %s' % str(exc)[:200])
    return out.returncode, out.stdout, out.stderr


def _json_or(text, default):
    try:
        value = json.loads(text)
    except ValueError:
        return default
    return value if isinstance(value, dict) else default


def _runner_status(root, fl):
    try:
        rc, out, _ = _run_fl(root, fl, ['runner', 'status'], 20)
    except Refused:
        return {}
    st = _json_or(out, {}) if rc == 0 else {}
    keep = ('running', 'state', 'runtime', 'focus', 'started', 'stopped', 'cycles', 'reason', 'work', 'mode', 'trusted', 'trust_note')
    res = {k: st[k] for k in keep if k in st}
    res['lastStatus'] = (st.get('log_tail') or [None])[-1] if st else None
    return res


def _settings_read(root, fl):
    """Read-only: `axonloop.py configure` without --apply prints the policy it would write and changes nothing."""
    try:
        rc, out, err = _run_fl(root, fl, ['configure'], 30)
    except Refused as exc:
        return {'supported': True, 'error': str(exc)}
    if rc != 0:
        return {'supported': True, 'error': (err or 'configure failed').strip()[-300:]}
    policy = _json_or(out, {}).get('policy') or {}
    limits = policy.get('limits') or {}
    models = limits.get('models') or {}
    values = {'mode': policy.get('mode'), 'total': limits.get('total'), 'depth': limits.get('spawn_depth'),
              'haiku': models.get('haiku'), 'sonnet': models.get('sonnet'), 'opus': models.get('opus')}
    return {'supported': True, 'values': values, 'keys': list(SETTING_KEYS), 'modes': list(MODES)}


def overview(pid):
    hit = _overview.get(pid)
    if hit and time.time() - hit[0] < OVERVIEW_S:
        return hit[1]
    proj = _project(pid)
    root, fl, installed = _fl_path(proj)
    plan = ws.axonloop_summary(pid)
    if installed:
        value = {'plan': plan, 'runner': _runner_status(root, fl), 'settings': _settings_read(root, fl)}
    else:
        value = {'plan': {'installed': False}, 'runner': {}, 'settings': {'supported': False}}
    _overview[pid] = (time.time(), value)
    return value


def runner_action(pid, action):
    if action not in RUNNER_ACTIONS:
        raise Refused(400, "Unknown runner action (use 'start' or 'stop').")
    proj = _project(pid)
    root, fl, installed = _fl_path(proj)
    if not installed:
        raise Refused(409, 'AxonLoop is not installed in this project.')
    rc, out, err = _run_fl(root, fl, ['runner', action])
    _overview.pop(pid, None)
    return {'ok': rc == 0, 'output': ((out or '') + (err or '')).strip()[-2000:]}


def settings_get(pid):
    proj = _project(pid)
    root, fl, installed = _fl_path(proj)
    if not installed:
        return {'supported': False}
    return _settings_read(root, fl)


def settings_set(pid, values):
    proj = _project(pid)
    root, fl, installed = _fl_path(proj)
    if not installed:
        return {'supported': False}
    if not isinstance(values, dict) or not values:
        raise Refused(400, 'values must be a non-empty object.')
    args = ['configure']
    for key, val in values.items():
        if key not in SETTING_KEYS:
            raise Refused(400, 'Unknown setting: %s' % str(key)[:40])
        if key == 'mode':
            if val not in MODES:
                raise Refused(400, 'mode must be one of: %s' % ', '.join(MODES))
        else:
            lo, hi = INT_KEYS[key]
            if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
                raise Refused(400, '%s must be an integer from %d to %d' % (key, lo, hi))
        args += ['--' + key, str(val)]
    rc, out, err = _run_fl(root, fl, args + ['--apply'], 30)
    _overview.pop(pid, None)
    if rc != 0:
        raise Refused(400, (err or out or 'configure failed').strip()[-300:])
    return {'ok': True, 'supported': True, **_settings_read(root, fl)}


# ---- transcripts: alias and trash ----

def _session_entry(tid):
    if not isinstance(tid, str) or not ws.ID_RE.match(tid):
        raise Refused(400, 'Invalid transcript id.')
    entry = ws._transcript_entry(tid)
    if entry is None:
        raise Refused(404, 'Transcript not found.')
    if entry['kind'] != 'session':
        raise Refused(400, 'Only main sessions can be renamed or deleted, not subagents.')
    return entry


def rename(tid, title):
    _session_entry(tid)
    if title is None:
        title = ''
    if not isinstance(title, str):
        raise Refused(400, 'title must be a string.')
    clean = re.sub(r'[\x00-\x1f\x7f]+', ' ', title).strip()[:TITLE_MAX].strip()
    names = ws.load_names()
    if clean:
        names[tid] = clean
    else:
        names.pop(tid, None)
    _write_names(names)
    ws._cache.update(at=0.0, value=None)
    return {'ok': True, 'id': tid, 'title': clean or None}


_names_lock = threading.Lock()


def _write_names(names):
    """Atomic write under a lock: concurrent renames cannot interleave or lose an update."""
    path = ws._names_path()
    with _names_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + '.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf8') as f:
                f.write(json.dumps(names, indent=2))
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def delete(tid, confirm):
    entry = _session_entry(tid)
    if confirm is not True:
        raise Refused(400, 'confirm must be true.')
    path = Path(entry['path'])
    root = (ws.claude_dir() / 'projects').resolve()
    if root not in path.resolve().parents or not path.is_file():
        raise Refused(404, 'Transcript not found.')
    proc = ws._chat_procs.get(tid)
    if proc is not None and proc.poll() is None:
        raise Refused(409, 'A reply from this hub is still running for this session.')
    if time.time() - path.stat().st_mtime <= ws.ACTIVE_S:
        raise Refused(409, 'The session is active; end it in Claude Code first.')
    dest = ws.axonloop_home() / 'workspace-trash' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest.mkdir(parents=True, exist_ok=False)
    sibling = path.with_suffix('')
    moved = [str(shutil.move(str(path), str(dest / path.name)))]
    if sibling.is_dir():
        moved.append(str(shutil.move(str(sibling), str(dest / sibling.name))))
    # forget the session and its subagents
    prefix = os.path.normcase(str(sibling)) + os.sep
    for key, val in list(ws._registry.items()):
        if key == tid or os.path.normcase(str(val.get('path', ''))).startswith(prefix):
            ws._registry.pop(key, None)
    ws._queues.pop(tid, None)
    names = ws.load_names()
    if names.pop(tid, None) is not None:
        _write_names(names)
    ws._cache.update(at=0.0, value=None)
    return {'ok': True, 'id': tid, 'trash': str(dest)}


# ---- Bash processes ----

def _squash(text):
    return re.sub(r'\s+', ' ', text or '').strip().lower()


def match_processes(rows, command, exclude=None):
    """Pure matching: rows are Win32_Process-like dicts (ProcessId, ParentProcessId, Name, CommandLine, CreationDate).
    A row matches when its command line contains the first 80 characters of the raw Bash command (whitespace squashed,
    case ignored). Too-short fragments match nothing. At most 20 candidates, newest first, never this process."""
    frag = _squash((command or '').strip()[:FRAGMENT_LEN * 2])[:FRAGMENT_LEN].strip()
    if len(frag) < FRAGMENT_MIN:
        return []
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        pid, line = r.get('ProcessId'), r.get('CommandLine')
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 4 or pid in (exclude or ()) or not isinstance(line, str):
            continue
        if frag in _squash(line):
            out.append({'pid': pid, 'parentPid': r.get('ParentProcessId') if isinstance(r.get('ParentProcessId'), int) else None,
                        'name': str(r.get('Name') or '')[:80], 'started': r.get('CreationDate') or None,
                        'commandLine': ws._clip(ws.redact(line), CMDLINE_CLIP)})
    out.sort(key=lambda c: str(c['started'] or ''), reverse=True)
    return out[:CANDIDATES_MAX]


PS_QUERY = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine,"
            "@{n='CreationDate';e={if($_.CreationDate){$_.CreationDate.ToString('o')}}} | ConvertTo-Json -Compress")


def _process_rows():
    if os.name != 'nt':
        raise Refused(503, 'Process matching is only available on Windows.')
    exe = _system_exe('System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')  # full path: no PATH or cwd lookup
    if not os.path.isfile(exe):
        raise Refused(503, 'PowerShell was not found.')
    try:
        out = subprocess.run([exe, '-NoProfile', '-NonInteractive', '-Command', PS_QUERY], capture_output=True, text=True,
                             encoding='utf8', errors='replace', timeout=30, creationflags=ws._NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused(503, 'Could not list processes: %s' % str(exc)[:200])
    if out.returncode != 0:
        raise Refused(503, 'Could not list processes.')
    try:
        rows = json.loads(out.stdout or '[]')
    except ValueError:
        raise Refused(503, 'Unreadable process list.')
    return [rows] if isinstance(rows, dict) else rows if isinstance(rows, list) else []


def _bash_command(tid, index):
    """Raw command of a Bash entry that is still running. Finished commands are never matched or killed."""
    entry = _session_entry(tid)
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise Refused(400, 'index must be a non-negative integer.')
    calls = ws._bash_calls(entry['path'], raw=True)
    if index >= len(calls):
        raise Refused(404, 'No such Bash command.')
    if calls[index].get('state') != 'running':
        raise Refused(409, 'That Bash command has already finished.')
    return calls[index]['raw']


def _ancestors(rows, pid):
    """The pid and every ancestor of it in the process rows: the hub and its launchers must never be killed."""
    parent = {r.get('ProcessId'): r.get('ParentProcessId') for r in rows if isinstance(r, dict)}
    out, seen = set(), set()
    cur = pid
    while isinstance(cur, int) and cur not in seen and cur not in out:
        seen.add(cur)
        out.add(cur)
        cur = parent.get(cur)
    return out


def _system_exe(*parts):
    root = os.environ.get('SystemRoot') or os.environ.get('WINDIR') or 'C:\\Windows'
    return os.path.join(root, *parts)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def candidates(tid, index):
    command = _bash_command(tid, index)
    rows = _process_rows()
    return match_processes(rows, command, exclude=_ancestors(rows, os.getpid()))


def kill(tid, index, pid):
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise Refused(400, 'pid must be an integer.')
    fresh = candidates(tid, index)
    if pid not in [c['pid'] for c in fresh]:
        raise Refused(409, 'That process no longer matches this command.')
    try:
        out = subprocess.run([_system_exe('System32', 'taskkill.exe'), '/PID', str(pid), '/T'], capture_output=True, text=True, encoding='utf8',
                             errors='replace', timeout=30, creationflags=ws._NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused(503, 'taskkill failed: %s' % str(exc)[:200])
    if out.returncode != 0:
        raise Refused(409, (out.stderr or out.stdout or 'taskkill failed').strip()[-300:])
    return {'ok': True, 'pid': pid}


# ---- HTTP dispatch ----

def dispatch(h, method, name, query):
    q = lambda k: (query.get(k) or [''])[0]
    try:
        if method == 'GET':
            if name == 'project/overview':
                return h._json(200, overview(q('projectId')))
            if name == 'project/settings':
                return h._json(200, settings_get(q('projectId')))
            if name == 'bash/processes':
                idx = _int(q('index'))
                if idx is None:
                    raise Refused(400, 'index must be an integer.')
                return h._json(200, {'candidates': candidates(q('id'), idx)})
        body = ws._read_json(h)
        if name == 'project/runner':
            return h._json(200, runner_action(body.get('projectId'), body.get('action')))
        if name == 'project/settings':
            return h._json(200, settings_set(body.get('projectId'), body.get('values')))
        if name == 'transcript/rename':
            return h._json(200, rename(body.get('id'), body.get('title')))
        if name == 'transcript/delete':
            return h._json(200, delete(body.get('id'), body.get('confirm')))
        if name == 'bash/kill':
            return h._json(200, kill(body.get('id'), body.get('index'), body.get('pid')))
    except Refused as exc:
        return h._json(exc.code, {'error': str(exc)})
    except LookupError as exc:
        return h._json(404, {'error': str(exc)})
    except ValueError as exc:  # also bad JSON bodies
        return h._json(400, {'error': str(exc)})
    except OSError as exc:  # e.g. Windows still holding a transcript open: report it, never drop the connection
        return h._json(409, {'error': 'File operation failed: %s' % (exc.strerror or exc)})
    h.close_connection = True
    return h._json(501, {'error': 'Not ported to the AxonLoop hub yet: %s %s' % (method, name)})
