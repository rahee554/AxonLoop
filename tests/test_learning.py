import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from axonloop.core import learning


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get('AXONLOOP_HOME')
        os.environ['AXONLOOP_HOME'] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop('AXONLOOP_HOME', None)
        else:
            os.environ['AXONLOOP_HOME'] = self.old
        self.tmp.cleanup()

    def run_cli(self, *a):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = learning.main(list(a))
        return code, out.getvalue(), err.getvalue()

    def test_redaction(self):
        r = learning.redact(r'fail at C:\Users\bob\proj\a.py and /home/bob/x and /Users/al/y mail bob@ex.com '
                            'hex ' + 'a1' * 20 + ' password hunter2 token=abc')
        for bad in ('bob', 'hunter2', 'a1a1a1', 'abc', 'C:\\'):
            self.assertNotIn(bad, r)
        for good in ('<path>', '<email>', '<redacted>'):
            self.assertIn(good, r)

    def test_stored_text_is_redacted(self):
        rec = learning.add('bug', 'crash in C:\\Users\\bob\\x.py', 'mail me bob@ex.com', project='secretname')
        raw = (Path(self.tmp.name) / 'learning' / 'observations.jsonl').read_text()
        self.assertNotIn('bob', raw)
        self.assertNotIn('secretname', raw)
        self.assertEqual(len(rec['project_hash']), 12)
        self.assertEqual(rec['status'], 'open')

    def test_unknown_category(self):
        code, _, err = self.run_cli('add', '--category', 'nope', '--summary', 'x')
        self.assertEqual(code, 1)
        self.assertIn('Unknown category', err)
        self.assertEqual(learning.read_all(), [])

    def test_summary_grouping(self):
        learning.add('docs', 'doc one'); learning.add('docs', 'doc two'); learning.add('bug', 'bug one')
        md = learning.summary_md()
        self.assertIn('## bug (1 total, 1 open)', md)
        self.assertIn('## docs (2 total, 2 open)', md)
        self.assertIn('- doc two', md)
        self.assertIn('Total observations: 3', md)
        self.assertIn('Engine version:', md)
        self.assertNotIn('## ux', md)

    def test_send(self):
        learning.add('ux', 'one'); learning.add('bug', 'two')
        code, out, _ = self.run_cli('send')
        self.assertEqual(code, 0)
        self.assertIn('pull request', out)
        files = list((Path(self.tmp.name) / 'learning' / 'outbox').glob('summary-*.md'))
        self.assertEqual(len(files), 1)
        self.assertIn('one', files[0].read_text())
        self.assertTrue(all(r['status'] == 'sent' for r in learning.read_all()))
        self.assertEqual(learning.listing('open'), [])

    def test_disabled(self):
        (Path(self.tmp.name) / 'settings.json').write_text(json.dumps({'learning': {'enabled': False}}))
        code, _, err = self.run_cli('add', '--category', 'bug', '--summary', 'x')
        self.assertEqual(code, 1)
        self.assertIn('disabled', err)
        self.assertEqual(learning.read_all(), [])
        (Path(self.tmp.name) / 'settings.json').write_text(json.dumps({'learning.enabled': False}))
        self.assertFalse(learning.enabled())


if __name__ == '__main__':
    unittest.main()
