"""An owner answer given in the dashboard is recorded, leaves the open list, and unblocks the linked task."""
import json, subprocess, sys, tempfile, unittest, urllib.request
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run


class OwnerAnswer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        (self.root / 'tasks.json').write_text(json.dumps([{'id': 'T-001', 'title': 'Needs a decision', 'why': 'owner', 'phase': 'build',
                                                           'deps': [], 'files': ['src'], 'acceptance': ['done'], 'model': 'sonnet', 'risk': 'normal', 'priority': 50}]))
        self.fl('project', 'import', self.root / 'tasks.json')
        self.fl('project', 'ask', 'Which option should T-001 use?', '--option', 'A', '--option', 'B', '--recommend', '0', '--task', 'T-001', '--context', 'test')
        self.dash = subprocess.Popen([sys.executable, str(self.root / '.axonloop/axonloop.py'), 'dashboard', '--port', '0', '--no-browser'], cwd=self.root,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=support.proj_env())
        self.url = self.dash.stdout.readline().strip().split()[-1]
        self.token = self.get('/api/state')['token']

    def tearDown(self):
        self.dash.terminate()
        try:
            self.dash.wait(10)
        except subprocess.TimeoutExpired:
            self.dash.kill()
        self.dash.stdout.close(); self.dash.stderr.close()
        self.tmp.cleanup()

    def fl(self, *args):
        r = support.fl(self.root, *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def get(self, path):
        return json.loads(urllib.request.urlopen(self.url + path, timeout=60).read())

    def post(self, path, body):
        req = urllib.request.Request(self.url + path, method='POST', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json', 'Origin': self.url, 'X-Project-Token': self.token})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    def test_dashboard_answer_is_recorded_and_clears_the_open_list(self):
        before = self.get('/api/state')
        self.assertEqual([q for q in before['questions'].values() if q['status'] == 'open'][0]['id'], 'Q-0001')
        self.post('/api/answer', {'id': 'Q-0001', 'choice': 1})
        after = self.get('/api/state')
        q = after['questions']['Q-0001']
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['answer']['value'], 'B')
        self.assertEqual(q['answer']['by'], 'owner')
        self.assertEqual([x for x in after['questions'].values() if x['status'] == 'open'], [])
        self.assertTrue(any(d.get('question') == 'Q-0001' for d in after['decisions']))
        task = next(t for t in after['tasks'] if t['id'] == 'T-001')
        self.assertNotEqual(task['status'], 'blocked')

    def test_accept_recommendation_records_the_recommended_option(self):
        self.fl('project', 'ask', 'Second question for the recommended path?', '--option', 'Yes', '--option', 'No', '--recommend', '1', '--task', 'T-001', '--context', 'test')
        self.post('/api/answer', {'id': 'Q-0002', 'recommended': True})
        q = self.get('/api/state')['questions']['Q-0002']
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['answer']['choice'], 1)
        self.assertEqual(q['answer']['value'], 'No')

    def test_recommended_flag_refuses_an_already_answered_question(self):
        self.fl('project', 'answer', 'Q-0001', '--choice', '0', '--by', 'owner')
        r = support.fl(self.root, 'project', 'answer', 'Q-0001', '--recommended', '--by', 'owner')
        self.assertNotEqual(r.returncode, 0)  # a question can only be answered once


if __name__ == '__main__':
    unittest.main()
