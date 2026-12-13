"""`project audit` is read-only and reports double completions, reopened tasks and done tasks with no completion event (archive included)."""
import json, tempfile, unittest
from pathlib import Path
import support


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        (self.root / 'tasks.json').write_text(json.dumps([{'id': 'T-001', 'title': 'First task', 'why': 'w', 'phase': 'build', 'deps': [],
                                                           'files': ['src'], 'acceptance': ['done'], 'model': 'sonnet', 'risk': 'normal', 'priority': 50}]))
        self.fl('project', 'import', self.root / 'tasks.json')

    def tearDown(self):
        self.tmp.cleanup()

    def fl(self, *args):
        r = support.fl(self.root, *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def audit(self):
        return json.loads(self.fl('project', 'audit').stdout)

    def test_clean_plan_reports_nothing_wrong(self):
        before = (self.root / '.axonloop/project/plan.json').read_text(encoding='utf-8')
        a = self.audit()
        self.assertEqual(a['done'], 0)
        self.assertEqual(a['completed_more_than_once'], [])
        self.assertEqual(a['done_without_completion_event'], [])
        self.assertEqual(a['reopened_then_done'], [])
        self.assertEqual((self.root / '.axonloop/project/plan.json').read_text(encoding='utf-8'), before, 'audit must not write the plan')

    def test_detects_double_completion_in_archive(self):
        hist = self.root / '.axonloop/project/history'; hist.mkdir(parents=True, exist_ok=True)
        lines = [{'at': '2026-12-01T00:00:00+00:00', 'action': 'complete', 'task': 'T-001', 'actor': None},
                 {'at': '2026-12-02T00:00:00+00:00', 'action': 'complete', 'task': 'T-001', 'actor': None},
                 {'at': '2026-12-02T00:00:01+00:00', 'action': 'reopen', 'task': 'T-001', 'reason': 'x'}]
        (hist / 'events-2026-12.jsonl').write_text('\n'.join(json.dumps(l) for l in lines) + '\n', encoding='utf-8')
        a = self.audit()
        self.assertEqual(a['completed_more_than_once'], ['T-001'])
        self.assertEqual(a['reopen_events'], 1)
        self.assertGreaterEqual(a['events_scanned'], 3)  # the 3 archived events plus the live log's own events


if __name__ == '__main__':
    unittest.main()
