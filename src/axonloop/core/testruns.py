"""Dashboard test runs: run the project's configured test command, keep each run under .axonloop/runtime/test-runs/.

The command comes only from `testing.command` in config/environment.json (a list, or a string split like a shell
would), else a detected default. The dashboard never accepts a command from a request.
"""
import json, os, re, shlex, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
from axonloop.paths import ROOT, P

DIR = P / 'runtime/test-runs'
ENV = P / 'config/environment.json'
KEEP = 50
MAX_OUTPUT = 2 * 1024 * 1024
ID = re.compile(r'^T-\d{8}-\d{6}-[0-9a-f]{6}$')
_lock = threading.Lock()
_active = {}  # run id -> Popen


def _env():
    try:
        return json.loads(ENV.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def detect():
    """(argv, source) for the project's tests, or (None, reason)."""
    if (ROOT / 'tests').is_dir() and any((ROOT / 'tests').glob('test*.py')):
        return [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], 'detected: unittest in tests/'
    if (ROOT / 'package.json').is_file():
        try:
            if 'test' in (json.loads((ROOT / 'package.json').read_text(encoding='utf-8')).get('scripts') or {}):
                return ['npm', 'test'], 'detected: npm test'
        except (OSError, ValueError):
            pass
    if (ROOT / 'Cargo.toml').is_file():
        return ['cargo', 'test'], 'detected: cargo test'
    if (ROOT / 'go.mod').is_file():
        return ['go', 'test', './...'], 'detected: go test'
    if (ROOT / 'artisan').is_file() or (ROOT / 'phpunit.xml').is_file():
        return ['php', 'artisan', 'test'] if (ROOT / 'artisan').is_file() else ['vendor/bin/phpunit'], 'detected: PHP tests'
    return None, 'No test command: set testing.command in .axonloop/config/environment.json'


def command():
    """{'argv', 'source', 'configured'}; argv is None when nothing is configured or detected."""
    cfg = (_env().get('testing') or {}).get('command')
    if cfg:
        argv = shlex.split(cfg, posix=os.name != 'nt') if isinstance(cfg, str) else [str(x) for x in cfg]
        argv = [a.strip('"') if os.name == 'nt' else a for a in argv]
        return {'argv': argv or None, 'source': 'configured: testing.command', 'configured': True}
    argv, source = detect()
    return {'argv': argv, 'source': source, 'configured': False}


def set_command(text):
    """Store testing.command (argv list) in environment.json; empty text clears it."""
    cfg = _env()
    text = (text or '').strip()
    if len(text) > 500:
        raise ValueError('Command too long')
    argv = shlex.split(text, posix=os.name != 'nt') if text else None
    if argv and any('\x00' in a for a in argv):
        raise ValueError('Invalid command')
    cfg.setdefault('testing', {})['command'] = [a.strip('"') if os.name == 'nt' else a for a in argv] if argv else None
    tmp = ENV.with_suffix('.tmp'); tmp.write_text(json.dumps(cfg, indent=2) + '\n', encoding='utf-8'); tmp.replace(ENV)


def _resolve(argv):
    exe = argv[0]
    if exe in ('python', 'python3', 'py'):
        return [sys.executable, *argv[1:]]
    found = shutil.which(exe)
    return [found or exe, *argv[1:]]


def _meta(rid):
    try:
        return json.loads((DIR / f'{rid}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _save(m):
    DIR.mkdir(parents=True, exist_ok=True)
    f = DIR / f"{m['id']}.json"
    tmp = f.with_suffix('.tmp'); tmp.write_text(json.dumps(m, indent=2), encoding='utf-8'); tmp.replace(f)


def _prune():
    for f in _ordered()[KEEP:]:
        f.unlink(missing_ok=True); f.with_suffix('.log').unlink(missing_ok=True)


def _ordered():
    # by recorded start time: ids only have one-second resolution plus a random suffix
    def at(f):
        m = _meta(f.stem)
        return m['started'] if m else 0
    return sorted(DIR.glob('T-*.json'), key=at, reverse=True)


def start():
    """Start a run in the background; returns its meta. One run at a time."""
    c = command()
    if not c['argv']:
        raise ValueError(c['source'])
    with _lock:
        if _active:
            raise ValueError('A test run is already in progress')
        rid = 'T-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
        timeout = int((_env().get('testing') or {}).get('timeout_seconds') or 300)
        m = {'id': rid, 'status': 'running', 'started': time.time(), 'argv': c['argv'], 'source': c['source'], 'timeout': timeout,
             'exit_code': None, 'seconds': None}
        _save(m); _active[rid] = None
    threading.Thread(target=_run, args=(m,), daemon=True).start()
    return m


def _run(m):
    rid, t0, log = m['id'], time.monotonic(), DIR / f"{m['id']}.log"
    try:
        argv = _resolve(m['argv'])
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        env = {**os.environ, 'AXONLOOP_PROJECT': str(ROOT), 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1'}
        with open(log, 'wb') as out:
            p = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, creationflags=flags)
            _active[rid] = p
            try:
                code = p.wait(timeout=m['timeout'])
                m.update(status='pass' if code == 0 else 'fail', exit_code=code)
            except subprocess.TimeoutExpired:
                p.kill(); p.wait(); m.update(status='timeout', exit_code=None)
                out.write(f"\n[AxonLoop] timed out after {m['timeout']}s\n".encode())
    except OSError as exc:
        log.write_text(f'[AxonLoop] could not start: {exc}\n', encoding='utf-8')
        m.update(status='error', exit_code=None)
    finally:
        m['seconds'] = round(time.monotonic() - t0, 2); m['finished'] = time.time()
        _save(m)
        _active.pop(rid, None)
        _prune()


def list_runs(limit=30):
    out = []
    for f in _ordered()[:limit]:
        m = _meta(f.stem)
        if not m:
            continue
        if m['status'] == 'running' and m['id'] not in _active:
            m['status'] = 'interrupted'  # the dashboard that started it is gone
        out.append(m)
    return out


def get(rid, tail=400):
    if not ID.fullmatch(rid or ''):
        raise ValueError('Invalid run id')
    m = _meta(rid)
    if not m:
        raise KeyError(rid)
    if m['status'] == 'running' and rid not in _active:
        m['status'] = 'interrupted'
    text = ''
    log = DIR / f'{rid}.log'
    if log.is_file():
        with open(log, 'rb') as f:
            size = log.stat().st_size
            f.seek(max(0, size - MAX_OUTPUT))
            text = f.read().decode('utf-8', 'replace')
        lines = text.splitlines()
        m['truncated'] = len(lines) > tail or size > MAX_OUTPUT
        text = '\n'.join(lines[-tail:])
    return {'run': m, 'output': text}


def stamp():
    """Cheap change marker for live updates."""
    try:
        return max((f.stat().st_mtime_ns for f in DIR.iterdir()), default=0)
    except OSError:
        return 0


def summary():
    runs = list_runs(1)
    return {'latest': runs[0] if runs else None, 'running': bool(_active), 'command': command()}
