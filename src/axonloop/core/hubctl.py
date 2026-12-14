"""Keep the running dashboards on the newest engine after an upgrade.

- The hub (port 8765 by default) records itself in AXONLOOP_HOME/hub.json and reports its engine on /api/identity.
- restart_hub(): after `setup` installs a new engine, a hub running an older engine is stopped and started again
  on the newest installed engine (engines/current.txt), on the same port and host, for the same project.
- restart_project_server(root): after `update apply` re-pins a project, its own dashboard server (the one the hub
  proxies to) is stopped; the hub starts it again on the new pin the next time the project is opened.
- The hub also watches engines/current.txt itself and restarts when a newer engine appears (auto-update installs).
Only processes that answer /api/identity as the expected server are stopped. Never raises.
"""
import json, os, signal, socket, subprocess, sys, time
from pathlib import Path


def home():
    return Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')


def vt(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip('v').split('.')[:3])
    except ValueError:
        return ()


def current_engine():
    """(version, engine dir) of engines/current.txt, or (None, None)."""
    try:
        v = (home() / 'engines/current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return None, None
    e = home() / 'engines' / v / 'axonloop'
    return (v, e) if (e / 'cli.py').is_file() else (None, None)


def identity(port, host='127.0.0.1'):
    try:
        with socket.create_connection((host, port), timeout=0.5) as s:
            s.sendall(f'GET /api/identity HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n'.encode())
            data = b''
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
        body = data.split(b'\r\n\r\n', 1)[1] if b'\r\n\r\n' in data else b''
        return json.loads(body.decode('utf-8', 'replace') or '{}')
    except (OSError, ValueError):
        return None


def record_hub(port, host, root, engine_version):
    try:
        f = home() / 'hub.json'; f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({'port': port, 'host': host, 'root': str(root), 'engine': engine_version, 'pid': os.getpid(), 'started': time.time()}, indent=2), encoding='utf-8')
    except OSError:
        pass


def hub_info():
    try:
        return json.loads((home() / 'hub.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def kill(pid):
    try:
        pid = int(pid)
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=20)  # /T: its child servers too
        else:
            os.kill(pid, signal.SIGTERM)
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def listener_pid(port):
    """PID of the process listening on 127.0.0.1:port (netstat on Windows, lsof elsewhere), or None."""
    try:
        if os.name == 'nt':
            out = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True, timeout=15).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3].upper() == 'LISTENING' and parts[1].rsplit(':', 1)[-1] == str(port):
                    return int(parts[4])
        else:
            out = subprocess.run(['lsof', '-nP', f'-iTCP:{port}', '-sTCP:LISTEN', '-t'], capture_output=True, text=True, timeout=15).stdout.split()
            return int(out[0]) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def _recent_root():
    """The most recently used registered project (to start a hub for when an old hub did not record its own)."""
    try:
        data = json.loads((home() / 'projects.json').read_text(encoding='utf-8'))
        roots = sorted(((e.get('seen', 0), r) for r, e in data.items() if Path(r, '.axonloop/axonloop.py').is_file() or Path(r, '.axonloop/fl.py').is_file()), reverse=True)
        return roots[0][1] if roots else None
    except (OSError, ValueError, AttributeError):
        return None


def _wait(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.25)
    return False


def start_hub(root, port=8765, host='127.0.0.1', engine=None):
    """Start the hub detached on the given (default: newest) engine. Returns True when it answers."""
    if engine is None:
        _, engine = current_engine()
    if engine is None:
        return False
    code = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
    argv = [sys.executable, '-c', code, str(Path(engine).parent), 'dashboard', '--no-browser', '--host', host, '--port', str(port)]
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
    env = {**os.environ, 'AXONLOOP_PROJECT': str(root)}
    env.pop('PYTHONPATH', None)  # the new hub must load the installed engine, not a source checkout
    # the hub is meant to outlive us; keeping the handle stops Python warning "subprocess is still running" when it is collected
    _SPAWNED.append(subprocess.Popen(argv, cwd=str(root), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=flags, start_new_session=os.name != 'nt'))
    return _wait(lambda: (identity(port) or {}).get('hub') is True, 15)


_SPAWNED = []


def _isolated():
    """A test or temporary AXONLOOP_HOME: never touch the owner's real hub."""
    return 'axonloop-tests-' in os.environ.get('AXONLOOP_HOME', '')


def restart_hub(force=False):
    """Restart a running hub that is older than the newest installed engine. Returns what happened."""
    if os.environ.get('AXONLOOP_NO_HUB_RESTART'):
        return {'hub': 'skipped (AXONLOOP_NO_HUB_RESTART)'}
    v, engine = current_engine()
    info = hub_info()
    port = int(info.get('port') or 8765); host = info.get('host') or '127.0.0.1'
    if _isolated() and port == 8765:
        # a test home must never take over the owner's real hub on 8765 (a test hub on its own port is fine)
        return {'hub': 'skipped (test home, default hub port)'}
    ident = identity(port)
    if not ident or ident.get('hub') is not True:
        return {'hub': 'not running', 'port': port}
    running_v = ident.get('engine')
    if not force and running_v and v and vt(running_v) >= vt(v):
        return {'hub': 'current', 'engine': running_v, 'port': port}
    # the process really listening on the port; hub.json may name an older hub that has already exited
    pid = ident.get('pid') or listener_pid(port) or info.get('pid')
    root = ident.get('root') or info.get('root') or _recent_root()
    if not pid or not root or not Path(root).is_dir():
        return {'hub': 'not restarted: could not find the hub process or a project to start it for', 'engine': running_v}
    kill(pid)
    _wait(lambda: identity(port) is None, 10)
    ok = start_hub(root, port, host, engine)
    return {'hub': 'restarted' if ok else 'stopped; restart failed (run `axonloop dashboard`)', 'from': running_v, 'to': v, 'port': port}


def restart_project_server(root):
    """Stop a project's own dashboard server so the hub restarts it on the project's new pin."""
    root = Path(root)
    try:
        d = json.loads((root / '.axonloop/runtime/dashboard.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'server': 'not running'}
    url, pid = d.get('url', ''), d.get('pid')
    try:
        port = int(url.rsplit(':', 1)[1].split('/')[0])
    except (IndexError, ValueError):
        return {'server': 'not running'}
    ident = identity(port)
    if not ident or not ident.get('root') or Path(ident['root']).resolve() != root.resolve():
        return {'server': 'not running'}
    if not pid or not kill(pid):
        return {'server': 'could not stop'}
    return {'server': 'stopped; the hub starts it on the new version when the project is opened'}


def watch_engine(own_version, on_newer, interval=30):
    """Hub thread: call on_newer(version) once a newer engine is installed (engines/current.txt)."""
    while True:
        time.sleep(interval)
        try:
            v, engine = current_engine()
            if v and vt(v) > vt(own_version):
                on_newer(v, engine)
                return
        except Exception:
            pass
