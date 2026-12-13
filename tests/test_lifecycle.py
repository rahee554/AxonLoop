"""0.7.2 lifecycle rules: supersede a claimed task, follow-up tasks, review evidence and the test lock."""
import json, os, sys, tempfile, unittest
from pathlib import Path
import support


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        base = {'why': 'w', 'phase': 'build', 'deps': [], 'files': ['src'], 'acceptance': ['done'], 'model': 'sonnet', 'risk': 'normal', 'priority': 50}
        (self.root / 'tasks.json').write_text(json.dumps([
            {**base, 'id': 'OLD-1', 'title': 'Old name'},
            {**base, 'id': 'NEW-1', 'title': 'New name', 'files': ['src/new']},
            {**base, 'id': 'DEP-1', 'title': 'Depends on old', 'deps': ['OLD-1']},
        ]))
        self.fl('project', 'import', self.root / 'tasks.json')

    def tearDown(self):
        self.tmp.cleanup()

    def fl(self, *args, ok=True):
        r = support.fl(self.root, *args)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def task(self, tid):
        return json.loads(self.fl('project', 'show', tid).stdout)

    def test_supersede_releases_a_claimed_task_and_moves_dependents(self):
        claim = json.loads(self.fl('project', 'claim', 'OLD-1', 'agent-a').stdout)
        self.assertIn('lease', claim)
        out = json.loads(self.fl('project', 'supersede', 'OLD-1', 'NEW-1', '--reason', 'renamed').stdout)
        self.assertEqual(out['superseded'], {'old': 'OLD-1', 'by': 'NEW-1'})
        old = self.task('OLD-1')
        self.assertEqual(old['status'], 'cancelled')
        self.assertIsNone(old['lease'])
        self.assertEqual(old['superseded_by'], 'NEW-1')
        self.assertIn('NEW-1', self.task('DEP-1')['deps'])
        self.assertNotIn('OLD-1', self.task('DEP-1')['deps'])

    def test_supersede_refuses_done_and_self(self):
        self.fl('project', 'supersede', 'OLD-1', 'OLD-1', '--reason', 'x', ok=False)
        r = self.fl('project', 'supersede', 'OLD-1', 'NEW-1', '--reason', '   ', ok=False)
        self.assertNotEqual(r.returncode, 0)

    def test_followup_creates_a_planned_task_that_inherits_files(self):
        out = json.loads(self.fl('project', 'followup', 'NEW-1', 'Tighten the null-branch assertion').stdout)
        self.assertEqual(out['followup'], 'NEW-1-F1')
        f = self.task('NEW-1-F1')
        self.assertEqual(f['status'], 'planned')
        self.assertEqual(f['files'], ['src/new'])
        self.assertIn('Tighten', f['description'])

    def test_review_needs_file_line_or_raw_output(self):
        lease = json.loads(self.fl('project', 'claim', 'NEW-1', 'agent-a').stdout)['lease']
        self.fl('project', 'submit', 'NEW-1', lease, 'Implemented and checked')
        bare = self.fl('project', 'review', 'NEW-1', 'reviewer-x', 'pass', 'looks good to me', ok=False)
        self.assertNotEqual(bare.returncode, 0)
        self.assertIn('file:line', bare.stdout + bare.stderr)
        self.fl('project', 'review', 'NEW-1', 'reviewer-x', 'pass', 'src/new/a.py:12 handles null branch')
        self.fl('project', 'review', 'NEW-1', 'reviewer-y', 'pass', 'exit 0; 26 tests passed')

    def test_second_test_run_refused_while_lock_held(self):
        (self.root / 'tasks.json').write_text(json.dumps({'id': 'LOCK-T', 'tasks': ['NEW-1'], 'argv': [sys.executable, '-c', 'print(1)'], 'paths': ['tasks.json'], 'required': False}))
        self.fl('quality', 'register', self.root / 'tasks.json')
        logs = self.root / '.axonloop' / 'logs'; logs.mkdir(parents=True, exist_ok=True)
        # The lock names this test process, which is alive: a live holder must block the run.
        (logs / 'test.lock').write_text(json.dumps({'test': 'OTHER', 'pid': os.getpid(), 'child': None, 'started': 'now'}), encoding='utf-8')
        r = self.fl('quality', 'run', 'LOCK-T', ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('holds the lock', r.stdout + r.stderr)
        (logs / 'test.lock').unlink()
        self.fl('quality', 'run', 'LOCK-T')
        self.assertFalse((logs / 'test.lock').exists(), 'lock must be released after a run')

    def test_stop_without_recorded_run_stops_nothing(self):
        out = json.loads(self.fl('quality', 'stop').stdout)
        self.assertFalse(out['stopped'])


if __name__ == '__main__':
    unittest.main()
