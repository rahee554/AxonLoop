"""0.7.6 dashboard Actions: whitelisted fl.py commands and agent requests."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from support import install, proj_env, HOME, VERSION

CODE = ('import sys,json;sys.path[:0]=[sys.argv[1]+"/axonloop/dashboard",sys.argv[1]+"/axonloop/core",sys.argv[1]+"/axonloop/scripts",sys.argv[1]];'
        'import actions;a=sys.argv[2];print(json.dumps(actions.catalog() if a=="catalog" else actions.run(a)))')


class Actions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='fl-actions-'))
        install(cls.root)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def call(self, action):
        engine = HOME / 'engines' / VERSION
        r = subprocess.run([sys.executable, '-c', CODE, str(engine), action], cwd=self.root,
                           env={**proj_env(), 'AXONLOOP_PROJECT': str(self.root)}, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_catalog_groups(self):
        groups = {a['group'] for a in self.call('catalog')}
        self.assertTrue({'Analyze', 'Setup', 'Maintain', 'Ask the agent'} <= groups)

    def test_analyze_plan_runs_validate_audit_health(self):
        out = self.call('analyze-plan')
        self.assertEqual([s['command'] for s in out['steps']], ['fl.py project validate', 'fl.py project audit', 'fl.py answer health'])
        self.assertEqual(out['steps'][0]['exit'], 0, out)

    def test_analyze_project(self):
        out = self.call('analyze-project')
        self.assertTrue(out['ok'], out)
        self.assertIn('stack', out['steps'][0]['output'])

    def test_agent_action_queues_runner_message(self):
        out = self.call('agent-audit')
        self.assertIn('queued', out['steps'][0]['output'])

    def test_unknown_action_refused(self):
        engine = HOME / 'engines' / VERSION
        r = subprocess.run([sys.executable, '-c', CODE, str(engine), 'rm-rf'], cwd=self.root, env={**proj_env(), 'AXONLOOP_PROJECT': str(self.root)},
                           capture_output=True, text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Unknown action', r.stderr)


if __name__ == '__main__':
    unittest.main()
