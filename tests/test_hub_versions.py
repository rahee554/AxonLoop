"""Hub project list reports each project's pinned engine and the engine its server runs (0.6 project + 0.5-style legacy project)."""
import hashlib, json, os, shutil, signal, socket, subprocess, sys, tempfile, time, unittest, urllib.request
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

STUB = '''import argparse, json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'root': str(ROOT)}).encode()  # a 0.5 identity: root only, no engine
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int, default=0); ap.add_argument('--no-browser', action='store_true'); a = ap.parse_args()
srv = ThreadingHTTPServer(('127.0.0.1', a.port), H)
reg = Path(os.environ['AXONLOOP_HOME']) / 'projects.json'
data = json.loads(reg.read_text()) if reg.is_file() else {}
data[str(ROOT)] = {'name': ROOT.name, 'url': f'http://127.0.0.1:{srv.server_port}', 'seen': 0}
reg.write_text(json.dumps(data))
(ROOT / '.axonloop/runtime').mkdir(exist_ok=True); (ROOT / '.axonloop/runtime/dashboard.json').write_text(json.dumps({'pid': os.getpid()}))
srv.serve_forever()
'''


def key_of(root):
    return hashlib.sha1(str(Path(root).resolve()).casefold().encode()).hexdigest()[:10]


class HubVersions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.home = support.new_home(base / 'home')
        cls.new = base / 'proj06'; cls.new.mkdir()
        support.install(cls.new, home=cls.home)
        cls.pin = '0.6.0' if support.VERSION != '0.6.0' else '0.6.1'  # same major.minor: the launcher runs the installed engine
        (cls.new / '.axonloop/VERSION').write_text(cls.pin + '\n', encoding='utf-8')
        cls.old = base / 'proj05'
        (cls.old / '.axonloop/dashboard').mkdir(parents=True)
        (cls.old / '.axonloop/dashboard/server.py').write_text(STUB, encoding='utf-8')
        (cls.old / '.axonloop/project').mkdir()
        reg = {str(p.resolve()): {'name': p.name, 'seen': i} for i, p in enumerate((cls.old, cls.new), 1)}
        (cls.home / 'projects.json').write_text(json.dumps(reg), encoding='utf-8')
        s = socket.socket(); s.bind(('127.0.0.1', 0)); cls.port = s.getsockname()[1]; s.close()
        cls.hub = subprocess.Popen([sys.executable, str(support.ENGINE / 'dashboard/hub.py'), '--port', str(cls.port), '--no-browser'], cwd=cls.new,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=support.proj_env(home=cls.home))
        cls.hub.stdout.readline()

    @classmethod
    def tearDownClass(cls):
        cls.hub.terminate(); cls.hub.wait(10); cls.hub.stdout.close(); cls.hub.stderr.close()
        for p in (cls.new, cls.old):  # stop the project servers the hub started
            for f in (p / '.axonloop/runtime/dashboard.json',):
                try:
                    os.kill(json.loads(f.read_text())['pid'], signal.SIGTERM)
                except Exception:
                    pass
        time.sleep(0.5)
        shutil.rmtree(cls.tmp.name, ignore_errors=True)

    def get(self, path):
        with urllib.request.urlopen(f'http://127.0.0.1:{self.port}{path}', timeout=60) as r:
            return json.loads(r.read().decode())

    def test_legacy_and_current_project_behind_one_hub(self):
        before = {p['root']: p for p in self.get('/hub/projects')}
        self.assertEqual(len(before), 2)
        self.assertFalse(any(p['online'] for p in before.values()))
        # first request per project makes the hub start its own server (legacy: its server.py; 0.6: its launcher)
        self.assertEqual(Path(self.get(f'/p/{key_of(self.old)}/api/identity')['root']).resolve(), self.old.resolve())
        ident = self.get(f'/p/{key_of(self.new)}/api/identity')
        self.assertEqual(Path(ident['root']).resolve(), self.new.resolve())
        self.assertEqual(ident['engine'], support.VERSION)
        by = {Path(p['root']).resolve(): p for p in self.get('/hub/projects')}
        new, old = by[self.new.resolve()], by[self.old.resolve()]
        self.assertTrue(new['online'] and old['online'])
        self.assertEqual((new['pinned'], new['engine']), (self.pin, support.VERSION))
        self.assertIsNone(old['pinned']); self.assertIsNone(old['engine'])


if __name__ == '__main__':
    unittest.main()
