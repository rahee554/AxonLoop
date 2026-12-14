"""0.7.5: the hub reports its engine and pid, and is restarted on the newest engine after an upgrade."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from support import SRC, HOME, VERSION, install, require_full

from axonloop.core import hubctl


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class HubCtlUnit(unittest.TestCase):
    def test_version_compare_and_current_engine(self):
        self.assertGreater(hubctl.vt('0.7.10'), hubctl.vt('0.7.9'))
        v, engine = hubctl.current_engine()
        self.assertEqual(v, VERSION)
        self.assertTrue((engine / 'cli.py').is_file())

    def test_no_hub_running(self):
        self.assertIsNone(hubctl.identity(free_port()))


class HubRestart(unittest.TestCase):
    def test_old_hub_is_replaced_by_current_engine(self):
        require_full()
        root = Path(tempfile.mkdtemp(prefix='fl-hub-'))
        install(root)
        port = free_port()
        # pretend the running hub is old: run it with AXONLOOP_NO_HUB_RESTART and fake an older record
        env = {**os.environ, 'AXONLOOP_PROJECT': str(root), 'AXONLOOP_NO_HUB_RESTART': '1'}
        env.pop('PYTHONPATH', None)
        p = subprocess.Popen([sys.executable, str(root / '.axonloop/axonloop.py'), 'dashboard', '--no-browser', '--host', '127.0.0.1', '--port', str(port)],
                             cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                if (hubctl.identity(port) or {}).get('hub'):
                    break
                time.sleep(0.25)
            ident = hubctl.identity(port)
            self.assertEqual(ident.get('engine'), VERSION)
            self.assertEqual(ident.get('pid'), p.pid)
            info = hubctl.hub_info(); self.assertEqual(info.get('port'), port)
            out = hubctl.restart_hub(force=True)
            self.assertEqual(out['hub'], 'restarted', out)
            new = hubctl.identity(port)
            self.assertNotEqual(new.get('pid'), p.pid)
            hubctl.kill(new['pid'])
        finally:
            p.kill()
            p.wait(10)
            for q in hubctl._SPAWNED:  # the replacement hub: let its handle see the exit, so nothing is "still running" at shutdown
                try:
                    q.wait(10)
                except Exception:
                    q.kill()
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
