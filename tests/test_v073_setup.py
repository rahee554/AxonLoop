"""0.7.3: install writes root CLAUDE.md, registers the project and starts the setup gate; the gate is ordered and blocks claims."""
import json, os, shutil, tempfile, unittest
from pathlib import Path
from support import install, fl, proj_env, HOME, SRC
import sys

sys.path.insert(0, str(SRC))


def gate_env():
    e = proj_env()
    e.pop('AXONLOOP_SETUP_GATE', None)
    return e


class SetupGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='fl-setup-'))
        install(cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def run_fl(self, *args):
        r = fl(self.root, *args, env=gate_env())
        return r

    def test_install_writes_root_claude_md_registry_and_gate(self):
        text = (self.root / 'CLAUDE.md').read_text(encoding='utf-8')
        self.assertIn('<!-- axonloop:setup -->', text)
        self.assertIn('project-setup', text)
        reg = json.loads((HOME / 'projects.json').read_text(encoding='utf-8'))
        self.assertIn(str(self.root.resolve()), reg)
        self.assertTrue((self.root / '.axonloop/config/setup.json').is_file())
        for s in ('project-setup', 'project-analyze', 'project-update', 'project-agents', 'axonloop-audit'):
            self.assertTrue((self.root / '.claude/skills' / s / 'SKILL.md').is_file(), s)

    def test_status_lists_ordered_steps(self):
        r = self.run_fl('project-setup', 'status')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse(out['complete'])
        ids = [s['step'] for s in out['steps']]
        self.assertEqual(ids[:3], ['toolchain', 'register', 'instructions'])
        self.assertIn('lessons', ids)

    def test_record_refuses_out_of_order_and_bad_evidence(self):
        r = self.run_fl('project-setup', 'record', 'research', 'x' * 200 + ' https://example.org')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('first', r.stderr)
        r = self.run_fl('project-setup', 'record', 'register', 'done')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('automatically', r.stderr)

    def test_claim_blocked_until_complete(self):
        tasks = self.root / 'tasks.json'
        tasks.write_text(json.dumps([{'id': 'T1', 'title': 'Gate test', 'why': 'gate', 'acceptance': ['works'], 'files': ['a.txt'], 'model': 'sonnet'}]), encoding='utf-8')
        r = fl(self.root, 'project', 'import', str(tasks))  # gate off: importing is planning, always allowed
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_fl('project', 'claim', 'T1', 'tester')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('setup is not complete', r.stdout + r.stderr)
        r = self.run_fl('project-setup', 'complete')
        self.assertEqual(r.returncode, 1)


class GateIntegrity(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='fl-gate-'))
        install(self.root)
        self.f = self.root / '.axonloop/config/setup.json'

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def claim_refused(self):
        tasks = self.root / 'tasks.json'
        tasks.write_text(json.dumps([{'id': 'T1', 'title': 'Gate test', 'why': 'gate', 'acceptance': ['works'], 'files': ['a.txt'], 'model': 'sonnet'}]), encoding='utf-8')
        fl(self.root, 'project', 'import', str(tasks))
        r = fl(self.root, 'project', 'claim', 'T1', 'tester', env=gate_env())
        return r.returncode != 0, r.stdout + r.stderr

    def test_deleting_setup_json_does_not_open_the_gate(self):
        self.f.unlink()
        refused, out = self.claim_refused()
        self.assertTrue(refused, out)
        self.assertIn('setup.json is missing', out)

    def test_hand_edited_completion_is_refused(self):
        s = json.loads(self.f.read_text(encoding='utf-8')); s['completed_at'] = 1.0
        self.f.write_text(json.dumps(s), encoding='utf-8')
        refused, out = self.claim_refused()
        self.assertTrue(refused, out)
        self.assertIn('seal', out)

    def test_project_in_progress_is_grandfathered(self):
        self.f.unlink()
        m = self.root / '.axonloop/installed.json'
        d = json.loads(m.read_text(encoding='utf-8')); d.pop('setup_gate', None); m.write_text(json.dumps(d), encoding='utf-8')
        refused, out = self.claim_refused()  # imports a task: the project is now in progress, with no gate (pre-0.7.3)
        self.assertFalse(refused, out)
        r = fl(self.root, 'project-setup', 'init', env=gate_env())
        self.assertTrue(json.loads(r.stdout)['grandfathered'], r.stdout + r.stderr)
        r = fl(self.root, 'project', 'list', '--brief', env=gate_env())
        self.assertEqual(r.returncode, 0)

    def test_bypass_needs_test_home(self):
        e = gate_env(); e['AXONLOOP_SETUP_GATE'] = 'off'; e['AXONLOOP_HOME'] = str(HOME).replace('axonloop-tests-', 'x-')
        sys.path.insert(0, str(SRC / 'axonloop/core'))
        old = dict(os.environ)
        try:
            os.environ.update(AXONLOOP_SETUP_GATE='off', AXONLOOP_HOME=e['AXONLOOP_HOME'])
            import setup_gate
            self.assertFalse(setup_gate.bypassed())
        finally:
            os.environ.clear(); os.environ.update(old)


class PythonCmd(unittest.TestCase):
    def test_store_stub_is_not_a_real_python(self):
        from axonloop import paths
        import shutil as sh
        old = sh.which
        try:
            sh.which = lambda n: r'C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe'
            self.assertFalse(paths.real_python())
            self.assertNotEqual(paths.python_cmd(), 'python')
            sh.which = lambda n: '/usr/bin/python'
            self.assertTrue(paths.real_python())
            self.assertEqual(paths.python_cmd(), 'python')
        finally:
            sh.which = old


if __name__ == '__main__':
    unittest.main()
