"""R-47 / R-48: light by default. Review and tests follow risk; the supervisor decides; a small question budget; owner-only questions stay with the owner."""
import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import support
from axonloop.core import autonomy

SPEC = {'id': 'L-1', 'title': 'Low risk task', 'acceptance': ['done'], 'files': ['a.txt'], 'deps': [], 'risk': 'low'}


class Light(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-')) / 'p'
        cls.root.mkdir()
        support.install(cls.root)

    def fl(self, *a, ok=True):
        r = support.fl(self.root, *a)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def import_task(self, spec, name):
        spec = {**spec, 'title': {'low': 'Write the low risk note', 'normal': 'Build the normal risk feature', 'low2': 'Tidy the second low risk file'}[name]}  # distinct titles: duplicates are refused
        f = self.root / f'{name}.json'
        f.write_text(json.dumps([spec]), encoding='utf-8')
        self.fl('project', 'import', str(f))

    def env(self):
        return json.loads((self.root / '.axonloop/config/environment.json').read_text(encoding='utf-8'))

    def test_new_installs_are_light(self):
        e = self.env()
        self.assertEqual(e['decisions']['mode'], 'supervisor'); self.assertEqual(e['decisions']['max_open_questions'], 3)
        self.assertEqual(e['review_quorum'], {'low': 0, 'normal': 1, 'high': 2, 'critical': 3})
        self.assertTrue(e['blockers']['auto_unblock'])
        self.assertEqual(e['testing']['test_risks'], ['normal', 'high', 'critical'])

    def test_light_helper_keeps_owner_choices_and_upgrades_old_defaults(self):
        old = {'decisions': {'mode': 'manual'}, 'review_quorum': {'normal': 1, 'high': 5, 'critical': 8}}
        autonomy.light(old)
        self.assertEqual(old['decisions']['mode'], 'supervisor'); self.assertEqual(old['review_quorum']['high'], 2)
        kept = {'decisions': {'mode': 'supervisor', 'supervisor_timeout_minutes': 45, 'max_open_questions': 1}}
        autonomy.light(kept)
        self.assertEqual((kept['decisions']['supervisor_timeout_minutes'], kept['decisions']['max_open_questions']), (45, 1))

    def test_low_risk_task_completes_without_a_reviewer_or_a_registered_test(self):
        self.import_task(SPEC, 'low')
        lease = json.loads(self.fl('project', 'claim', 'L-1', 'worker').stdout)['lease']
        self.fl('project', 'submit', 'L-1', lease, 'done: a.txt written')
        self.fl('project', 'complete', 'L-1')
        self.assertEqual(json.loads(self.fl('answer', 'task', 'L-1').stdout)['task']['status'], 'done')

    def test_normal_risk_still_needs_a_review_and_a_test(self):
        self.import_task({**SPEC, 'id': 'N-1', 'risk': 'normal', 'files': ['n.txt']}, 'normal')
        lease = json.loads(self.fl('project', 'claim', 'N-1', 'worker').stdout)['lease']
        self.fl('project', 'submit', 'N-1', lease, 'done: n.txt written')
        r = self.fl('project', 'complete', 'N-1', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn('quorum', r.stdout + r.stderr)

    def test_recommender_completes_finished_work(self):
        self.import_task({**SPEC, 'id': 'L-2', 'files': ['l2.txt']}, 'low2')
        lease = json.loads(self.fl('project', 'claim', 'L-2', 'worker').stdout)['lease']
        self.fl('project', 'submit', 'L-2', lease, 'done: l2.txt written')
        recs = json.loads(self.fl('recommend').stdout)
        self.assertTrue(any(r.get('kind') == 'complete' and r.get('id') == 'L-2' for r in recs.get('recommendations', recs)), recs)
        self.fl('recommend', '--apply')
        self.assertEqual(json.loads(self.fl('answer', 'task', 'L-2').stdout)['task']['status'], 'done')

    def test_question_budget_and_owner_only(self):
        for i in range(5):
            self.fl('project', 'ask', f'Which option number {i} should we use here?', '--option', 'A', '--option', 'B', '--recommend', '0', '--by', 'agent')
        self.fl('project', 'ask', 'Which payment provider should we pay for?', '--option', 'X', '--option', 'Y', '--recommend', '0')
        self.fl('project', 'ask', 'Approve this irreversible step?', '--option', 'Yes', '--option', 'No', '--recommend', '1', '--owner-only')
        self.fl('autopilot', 'run')
        qs = json.loads(self.fl('answer', 'summary').stdout)
        plan = support.plan(self.root)['questions']
        answered = [q for q in plan.values() if q['status'] != 'open']
        still_open = [q for q in plan.values() if q['status'] == 'open']
        self.assertEqual(len(answered), 2)  # five open ordinary questions, budget 3: the two beyond it take their recommended option
        self.assertTrue(all('question budget' in json.dumps(q) for q in answered))
        owner_open = [q for q in still_open if q.get('owner_only') or 'payment' in q['question']]
        self.assertEqual(len(owner_open), 2)  # flagged, and the payment question: neither is ever answered for the owner

    def test_supervisor_brief_carries_the_intent_and_earlier_decisions(self):
        """R-49: the supervisor reads scope, constraints, principles and earlier decisions; a decision that names its intent is marked."""
        (self.root / 'docs').mkdir(exist_ok=True)
        (self.root / 'docs/PRINCIPLES.md').write_text('Prefer boring storage. Never add a runtime dependency.\n', encoding='utf-8')
        prof = self.root / 'profile49.json'
        prof.write_text(json.dumps({'name': 'Demo', 'scope': 'A small invoicing tool', 'stack': ['Python'], 'constraints': ['No runtime dependencies'],
                                    'acceptance': ['invoices export to CSV'], 'assumptions': ['single user']}), encoding='utf-8')
        self.fl('project', 'onboard', str(prof))
        self.fl('project', 'ask', 'Which database engine should the invoicing storage use?', '--option', 'SQLite file', '--option', 'Postgres server', '--recommend', '0', '--context', 'storage choice')
        qid = max(support.plan(self.root)['questions'])
        self.fl('project', 'answer', qid, '--choice', '0', '--by', 'owner', '--text', 'Keep storage a local file')
        self.fl('project', 'ask', 'Should the invoicing storage engine support concurrent writers?', '--option', 'Yes', '--option', 'No', '--recommend', '1', '--context', 'storage engine')
        brief = json.loads(self.fl('autopilot', 'brief').stdout)
        self.assertEqual(brief['intent']['scope'], 'A small invoicing tool')
        self.assertEqual(brief['intent']['constraints'], ['No runtime dependencies'])
        self.assertIn('Never add a runtime dependency', brief['principles'])
        open_q = [q for q in brief['questions'] if 'concurrent writers' in q['question']]
        self.assertEqual(len(open_q), 1)
        self.assertTrue(any('local file' in d['text'] for d in open_q[0]['earlier_decisions']), open_q[0])
        self.assertIn('Intent:', brief['guidance'])
        qid2 = open_q[0]['id']
        self.fl('project', 'answer', qid2, '--choice', '1', '--by', 'supervisor', '--text', 'Why: single user. Intent: assumption single user')
        decided = [d for d in support.plan(self.root)['decisions'] if d.get('question') == qid2][0]
        self.assertTrue(decided['intent_cited'])


if __name__ == '__main__':
    unittest.main()
