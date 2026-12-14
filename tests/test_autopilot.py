"""0.7.3 autopilot: auto-recommended decisions, supervisor mode, auto-unblock (never credentials/external), settings validation."""
import json, shutil, tempfile, unittest
from pathlib import Path
from support import install, fl


class Autopilot(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='fl-auto-'))
        install(self.root)
        tasks = [{'id': f'T{i}', 'title': f'Autopilot task {i}', 'why': 'test', 'acceptance': ['works'], 'files': [f'f{i}.txt'], 'model': 'sonnet'} for i in (1, 2, 3)]
        (self.root / 'tasks.json').write_text(json.dumps(tasks), encoding='utf-8')
        self.ok('project', 'import', str(self.root / 'tasks.json'))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def ok(self, *args):
        r = fl(self.root, *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        try:
            return json.loads(r.stdout)
        except ValueError:
            return r.stdout

    def block(self, tid, kind, extra=()):
        lease = self.ok('project', 'claim', tid, 'tester')['lease']
        self.ok('project', 'block', tid, lease, f'blocked for {kind}', '--kind', kind, *extra)

    def status(self, tid):
        return self.ok('project', 'show', tid)['status']

    def test_manual_mode_does_nothing(self):
        self.block('T1', 'owner-decision')
        self.ok('project', 'ask', 'Which database engine?', '--option', 'MySQL', '--option', 'Postgres', '--recommend', '0', '--task', 'T1')
        out = self.ok('autopilot', 'run')
        self.assertEqual(out['answered'], [])
        self.assertEqual(self.status('T1'), 'blocked')

    def test_auto_answers_recommended_and_unblocks(self):
        self.block('T1', 'owner-decision')
        self.ok('project', 'ask', 'Which database engine?', '--option', 'MySQL', '--option', 'Postgres', '--recommend', '1', '--task', 'T1')
        self.ok('autopilot', 'set', '--decisions', 'auto', '--auto-unblock', 'on')
        out = self.ok('autopilot', 'run')
        self.assertEqual(out['answered'], ['Q-0001'], out)
        self.assertEqual(self.status('T1'), 'planned')
        q = self.ok('answer', 'summary')  # plan still valid after the automatic change
        self.assertIn('counts', q)

    def test_auto_unblock_never_clears_credentials_or_open_fix(self):
        self.block('T1', 'credentials')
        self.block('T3', 'dependency', ('--fix', 'T2'))
        self.ok('autopilot', 'set', '--auto-unblock', 'on')
        out = self.ok('autopilot', 'run')
        self.assertEqual(out['unblocked'], [], out)
        self.assertEqual(self.status('T1'), 'blocked')
        self.assertEqual(self.status('T3'), 'blocked')

    def test_supervisor_mode_lists_decide_items_and_waits(self):
        self.ok('project', 'ask', 'Cache store?', '--option', 'Memory', '--option', 'Redis', '--recommend', '0')
        self.ok('autopilot', 'set', '--decisions', 'supervisor', '--supervisor-timeout', '30')
        out = self.ok('autopilot', 'run')
        self.assertEqual(out['answered'], [])
        self.assertEqual(out['supervisor_pending'], ['Q-0001'])
        nxt = self.ok('answer', 'next')
        text = json.dumps(nxt)
        self.assertIn('"decide"', text)
        self.ok('project', 'answer', 'Q-0001', '--choice', '1', '--by', 'supervisor', '--text', 'Why: multi-instance invalidation')
        self.assertEqual(self.ok('autopilot', 'status')['supervisor_pending'], [])

    def test_supervisor_timeout_falls_back_to_recommended(self):
        self.ok('project', 'ask', 'Cache store?', '--option', 'Memory', '--option', 'Redis', '--recommend', '0')
        self.ok('autopilot', 'set', '--decisions', 'supervisor', '--supervisor-timeout', '0')
        self.assertEqual(self.ok('autopilot', 'run')['answered'], ['Q-0001'])

    def test_invalid_settings_refused(self):
        r = fl(self.root, 'autopilot', 'set', '--auto-after', '-5')
        self.assertNotEqual(r.returncode, 0)


if __name__ == '__main__':
    unittest.main()
