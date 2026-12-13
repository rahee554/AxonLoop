"""0.6.5: self-unblocking work: refusals carry next_action, answer next is one queue, list filters."""
import json, tempfile, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

TASKS = [
    {'id': 'A-1', 'title': 'Build the parser', 'acceptance': ['parses'], 'files': ['src/parser/'], 'priority': 60},
    {'id': 'A-2', 'title': 'Build the printer', 'acceptance': ['prints'], 'files': ['src/printer/'], 'deps': ['A-1']},
    {'id': 'A-3', 'title': 'Write docs', 'acceptance': ['docs exist'], 'files': ['docs/']},
]


class SelfUnblock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        (self.root / 'tasks.json').write_text(json.dumps(TASKS)); self.fl('project', 'import', self.root / 'tasks.json')
        env = self.root / '.axonloop/config/environment.json'; cfg = json.loads(env.read_text(encoding='utf-8'))
        cfg.setdefault('health', {})['max_review_backlog'] = 0; cfg['health']['enforce_review_limit'] = True; cfg['review'] = {'defer': False}; env.write_text(json.dumps(cfg), encoding='utf-8')
        lease = json.loads(self.fl('project', 'claim', 'A-1', 'w1').stdout)['lease']
        self.fl('project', 'submit', 'A-1', lease, 'tests pass')

    def tearDown(self):
        self.tmp.cleanup()

    def fl(self, *args, ok=True):
        r = support.fl(self.root, *args)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_claim_over_cap_returns_next_action(self):
        r = self.fl('project', 'claim', 'A-3', 'w2', ok=False)
        self.assertEqual(r.returncode, 1)
        out = json.loads(r.stdout)
        self.assertIn('exceeds limit 0', out['error'])
        self.assertEqual(out['next_action'], {'do': 'review', 'tasks': ['A-1']})

    def test_dependency_refusal_points_to_deps(self):
        out = json.loads(self.fl('project', 'claim', 'A-2', 'w2', ok=False).stdout)
        self.assertEqual(out['next_action'], {'do': 'work-dependencies', 'tasks': ['A-1']})

    def test_answer_next_puts_reviews_first(self):
        out = json.loads(self.fl('answer', 'next', '--limit', '5').stdout)
        self.assertTrue(out['over_review_limit'])
        self.assertEqual((out['items'][0]['id'], out['items'][0]['do']), ('A-1', 'review'))
        self.assertTrue(all(x['reason'] for x in out['items']))
        self.assertIn('A-3', [x['id'] for x in out['items'] if x['do'] == 'claim'])
        self.assertGreaterEqual(out['batch'], 1)

    def test_list_filters(self):
        rows = json.loads(self.fl('project', 'list', '--status', 'review').stdout)
        self.assertEqual([t['id'] for t in rows], ['A-1'])
        rows = json.loads(self.fl('project', 'list', '--status', 'planned', '--brief', '--limit', '1').stdout)
        self.assertEqual(len(rows), 1); self.assertEqual(set(rows[0]), {'id', 'title', 'status', 'priority', 'model', 'owner'})
        self.assertEqual([t['id'] for t in json.loads(self.fl('project', 'list', '--owner', 'w1').stdout)], ['A-1'])
        self.assertNotEqual(self.fl('project', 'list', '--status', 'bogus', ok=False).returncode, 0)


if __name__ == '__main__':
    unittest.main()
