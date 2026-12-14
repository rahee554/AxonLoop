"""One port for every project: http://127.0.0.1:8765/p/<key>/ serves that project's dashboard.

Each project still runs its own small server (its own AxonLoop version, plan, locks and token) on a private
port chosen by the OS. The hub starts it on demand and proxies to it; people only ever use the hub's port.
"""
import argparse, hashlib, hmac, secrets, http.client, json, os, select, socket, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from http.cookies import SimpleCookie

HERE = Path(__file__).resolve()
if __package__ in (None, ''):  # started as a file (`python .../dashboard/hub.py`): make the engine package importable
    sys.path.insert(0, str(HERE.parents[2]))
from axonloop.core import registry; from axonloop.dashboard import wsproto; from axonloop.core import hubctl; from axonloop.dashboard import hubhome; from axonloop.dashboard import workspace; from axonloop.dashboard import newui; from axonloop.dashboard import chatbridge
from axonloop.paths import cli_env, boot_argv, VERSION

HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding', 'upgrade', 'host', 'origin', 'content-length'}
_start_lock = threading.Lock()
WORKERS = []  # project workers this hub started: they belong to the hub and stop with it


def key_of(root):
    return hashlib.sha1(str(Path(root).resolve()).casefold().encode()).hexdigest()[:10]


_cache = {'at': 0, 'items': []}


def find(key, fresh=False):
    """Registry lookup, cached for 3 s: a page load fetches ~30 files and must not re-probe every project each time."""
    if fresh or time.time() - _cache['at'] > 3:
        _cache.update(at=time.time(), items=registry.projects())
    for p in _cache['items']:
        if key_of(p['root']) == key:
            return p
    return None


def ensure(p):
    """URL of the project's own server, starting it if needed."""
    if p['online'] and p.get('url'):
        if p.get('engine') != VERSION and not os.environ.get('AXONLOOP_NO_HUB_RESTART'):
            hubctl.restart_project_server(p['root'])  # a server left on another engine: start it again on this one
            p = {**p, 'online': False}
        else:
            return p['url']
    with _start_lock:
        cur = find(key_of(p['root']), fresh=True)
        if cur and cur['online']:
            return cur['url']
        root = Path(p['root'])
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        legacy = root / '.axonloop/dashboard/server.py'
        if (root / '.axonloop/axonloop.py').is_file() or not legacy.is_file():
            # every project server runs this hub's engine (the global one): one engine for the whole machine
            argv = [*boot_argv(), 'dashboard', '--port', '0', '--no-browser']
        else:
            argv = [sys.executable, str(legacy), '--port', '0', '--no-browser']  # pre-0.5 project
        WORKERS.append(subprocess.Popen(argv, cwd=root, env=cli_env(root), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, start_new_session=os.name != 'nt'))
        for _ in range(60):
            time.sleep(0.25)
            cur = find(key_of(p['root']), fresh=True)
            if cur and cur['online']:
                return cur['url']
    raise OSError('project dashboard did not start')


class Hub(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _is_local(self):
        return self.client_address[0] in ('127.0.0.1', '::1', '::ffff:127.0.0.1')

    def _host_ok(self):
        token = getattr(self.server, 'token', None)
        port = self.server.server_port
        if self._is_local():
            # This machine's own browser never needs the token (the TCP peer is loopback, so it can't be spoofed remotely).
            return self.headers.get('Host', '') in (f'127.0.0.1:{port}', f'localhost:{port}', f'[::1]:{port}')
        if token:
            # Network mode, other machines: every request needs the token (query once, then the cookie it sets, or a Bearer header).
            q = parse_qs(urlsplit(self.path).query).get('token', [''])[0]
            c = SimpleCookie(self.headers.get('Cookie', '')).get('fl_hub')
            auth = self.headers.get('Authorization', '')
            ok = any(hmac.compare_digest(v, token) for v in (q, c.value if c else '', auth[7:] if auth.startswith('Bearer ') else '') if v)
            if ok and q:
                self._set_cookie = f'fl_hub={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000'
            return ok
        port = self.server.server_port
        return self.headers.get('Host', '') in (f'127.0.0.1:{port}', f'localhost:{port}')

    def end_headers(self):
        c = getattr(self, '_set_cookie', None)
        if c:
            self.send_header('Set-Cookie', c); self._set_cookie = None
        super().end_headers()

    def _json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)

    def _redirect(self, to):
        self.send_response(302); self.send_header('Location', to); self.send_header('Content-Length', '0'); self.end_headers()

    def do_GET(self): self._route()
    def do_POST(self): self._route()

    def _route(self):
        if not self._host_ok():
            self.send_error(403); return
        path = urlsplit(self.path).path
        if path == '/hub/workspace' or path.startswith('/hub/workspace/'):
            return workspace.route(self, path)
        if path == '/hub/new' or path.startswith('/hub/new/'):
            return newui.route(self, path)
        if path == '/hub/projects':
            return self._json(200, [{**p, 'key': key_of(p['root']), 'hub_url': f'/p/{key_of(p["root"])}/'} for p in registry.projects(self.server.current)])
        if path == '/api/identity':
            # engine, pid and root let `setup` and the hub itself restart it on a newer engine (hubctl)
            ident = {'hub': True, 'engine': VERSION}
            if self._is_local():
                ident.update(pid=os.getpid(), root=str(self.server.current))
            return self._json(200, ident)
        if path == '/hub/share':
            # Share links for other machines: only on this computer, so a LAN visitor can't read the token.
            if not self._is_local():
                self.send_error(403); return
            token = getattr(self.server, 'token', None)
            port = self.server.server_port
            if not token:
                return self._json(200, {'network': False, 'urls': [], 'token': None, 'hint': 'Start with --host 0.0.0.0 to share this hub.'})
            urls = [f'http://{ip}:{port}/?token={token}' for ip in lan_ips()]
            return self._json(200, {'network': True, 'token': token, 'urls': urls})
        if path in ('/', '/index.html', '/hub', '/hub/'):
            body = hubhome.PAGE.encode()
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body); return
        if path == '/hub/overview':
            return self._json(200, hubhome.overview(self.server.current, key_of))
        if path == '/hub/update':
            # only this computer's browser, only as a deliberate POST from the hub page
            if self.command != 'POST' or not self._is_local() or self.headers.get('X-AxonLoop') != '1':
                self.send_error(403); return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            except ValueError:
                req = {}
            keys = req.get('keys')
            keys = 'all' if keys == 'all' else [k for k in (keys or []) if isinstance(k, str)]
            return self._json(200, hubhome.start_update(keys, bool(req.get('full')), req.get('agent', True) is not False, self.server.current, key_of))
        if path == '/hub/job':
            key = parse_qs(urlsplit(self.path).query).get('key', [''])[0]
            return self._json(200, hubhome.job_detail(key, self.server.current, key_of))
        if path == '/hub/discover':
            if not self._is_local():
                self.send_error(403); return
            return self._json(200, hubhome.discover('refresh' in (urlsplit(self.path).query or '')))
        if path in ('/hub/add', '/hub/agent', '/hub/mode'):
            # starting agents or installing into folders: this computer's own browser only, deliberate POSTs only
            if self.command != 'POST' or not self._is_local() or self.headers.get('X-AxonLoop') != '1':
                self.send_error(403); return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            except ValueError:
                req = {}
            if path == '/hub/add':
                return self._json(200, hubhome.add_project(req.get('path'), bool(req.get('install')), bool(req.get('setup_agent')), key_of))
            if path == '/hub/mode':
                return self._json(200, hubhome.set_mode(str(req.get('key') or ''), str(req.get('mode') or ''), self.server.current, key_of))
            mode = req.get('mode') if req.get('mode') in ('edits', 'plan', 'auto') else 'auto'
            return self._json(200, hubhome.start_agent(str(req.get('key') or ''), str(req.get('prompt') or ''), mode, self.server.current, key_of))
        if path == '/hub/job/stop':
            if self.command != 'POST' or not self._is_local() or self.headers.get('X-AxonLoop') != '1':
                self.send_error(403); return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            except ValueError:
                req = {}
            return self._json(200, hubhome.stop_update(str(req.get('key') or '')))
        parts = path.split('/', 3)
        if len(parts) < 3 or parts[1] != 'p':
            # Dashboards older than 0.5 use root-absolute URLs (/css/.., /api/..): route them by the page that asked.
            ref = urlsplit(self.headers.get('Referer', '')).path.split('/')
            if len(ref) > 2 and ref[1] == 'p' and find(ref[2]):
                parts = ['', 'p', ref[2], path.lstrip('/')]
            else:
                self.send_error(404); return
        if len(parts) == 3:
            return self._redirect(path + '/')
        p = find(parts[2])
        if not p:
            self.send_error(404, 'Unknown project'); return
        try:
            target = ensure(p)
        except OSError as exc:
            self.send_error(502, str(exc)); return
        rest = '/' + parts[3] + (('?' + urlsplit(self.path).query) if urlsplit(self.path).query else '')
        if self.command == 'GET' and wsproto.is_upgrade(self.headers):
            return self._proxy_ws(target, rest)
        self._proxy(target, rest)

    def _proxy_ws(self, target, rest):
        """Pass a WebSocket upgrade through to the project's own server and relay bytes both ways until either side closes."""
        u = urlsplit(target)
        try:
            up = socket.create_connection((u.hostname, u.port), timeout=10)
        except OSError:
            self.send_error(502, 'project dashboard unreachable'); return
        head = [f'GET {rest} HTTP/1.1', f'Host: {u.netloc}', f'Origin: {target.rstrip("/")}']
        head += [f'{k}: {v}' for k, v in self.headers.items() if k.lower() not in ('host', 'origin')]
        self.close_connection = True
        client = self.connection
        try:
            up.sendall(('\r\n'.join(head) + '\r\n\r\n').encode('latin-1'))
            up.settimeout(None)
            while True:
                ready, _, _ = select.select([client, up], [], [], 30)
                for s in ready:
                    data = s.recv(65536)
                    if not data:
                        return
                    (up if s is client else client).sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            up.close()

    def _proxy(self, target, rest):
        u = urlsplit(target)
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers['Host'] = u.netloc
        if self.headers.get('Origin'):
            headers['Origin'] = target.rstrip('/')  # the child checks its own origin; the hub already checked Host
        if body is not None:
            headers['Content-Length'] = str(len(body))
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=None if rest.startswith('/api/events') else 400 if rest.startswith('/api/actions/') else 30)
        try:
            conn.request(self.command, rest, body=body, headers=headers)
            r = conn.getresponse()
            stream = 'text/event-stream' in (r.getheader('Content-Type') or '')
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            if stream:
                self.send_header('Connection', 'close'); self.end_headers()
                while True:
                    chunk = r.read1(65536) if hasattr(r, 'read1') else r.read(1)
                    if not chunk:
                        break
                    self.wfile.write(chunk); self.wfile.flush()
                self.close_connection = True
            else:
                data = r.read()
                self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
        except (OSError, http.client.HTTPException):
            self.close_connection = True
        finally:
            conn.close()

    def log_message(self, *args):
        pass


def running(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3) as s:
            s.sendall(f'GET /api/identity HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n'.encode())
            return b'"hub": true' in s.recv(4096)
    except OSError:
        return False


def hub_token():
    """Persistent token for network mode, in AXONLOOP_HOME/hub-token (created once, owner-readable)."""
    f = Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop') / 'hub-token'
    if f.is_file() and f.read_text().strip():
        return f.read_text().strip()
    f.parent.mkdir(parents=True, exist_ok=True)
    t = secrets.token_urlsafe(24); f.write_text(t)
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return t


def lan_ips():
    try:
        return sorted({i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET) if not i[4][0].startswith('127.')})
    except OSError:
        return []


def main(root=None, port=8765, browser=True, host='127.0.0.1'):
    from axonloop.paths import ROOT
    root = Path(root or ROOT).resolve()
    url = f'http://127.0.0.1:{port}/p/{key_of(root)}/'
    network = host not in ('127.0.0.1', 'localhost', '::1')
    if not network and running(port):
        print('AxonLoop hub already running: ' + url, flush=True)
        if browser:
            webbrowser.open(url)
        return 0
    srv = Hub((host, port), Handler); srv.current = root
    chatbridge.HUB_URL = f'http://127.0.0.1:{srv.server_port}'  # the chat permission bridge calls back on loopback
    if network:
        # Anyone who can reach this port could start unattended agents: require a token for every request.
        srv.token = hub_token()
        url += f'?token={srv.token}'
        for ip in lan_ips():
            print(f'AxonLoop hub (network): http://{ip}:{port}/p/{key_of(root)}/?token={srv.token}', flush=True)
    print('AxonLoop hub: ' + url, flush=True)
    hubctl.record_hub(port, host, root, VERSION)
    if browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    restart = {}

    def newer(v, engine):
        # A newer engine was installed (setup or auto-update): hand the port over to a hub on that engine.
        print(f'AxonLoop {v} installed: restarting the hub on it', flush=True)
        restart.update(v=v, engine=engine)
        srv.shutdown()
    if not os.environ.get('AXONLOOP_NO_HUB_RESTART'):
        threading.Thread(target=hubctl.watch_engine, args=(VERSION, newer), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        for w in WORKERS:  # one app: the hub's project workers stop with it
            if w.poll() is None:
                hubctl.kill(w.pid)
    if restart:
        hubctl.start_hub(root, port, host, restart['engine'])
    return 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=8765); ap.add_argument('--no-browser', action='store_true'); ap.add_argument('--host', default='127.0.0.1')
    a = ap.parse_args(); raise SystemExit(main(port=a.port, browser=not a.no_browser, host=a.host))
