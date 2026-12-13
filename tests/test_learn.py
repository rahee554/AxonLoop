import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'src'


class LearnTest(unittest.TestCase):
    def run_fl(self, *args):
        r = subprocess.run([sys.executable, '-m', 'axonloop', 'learn', *args], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        (root / '.axonloop').mkdir()
        self.env = {**os.environ, 'PYTHONPATH': str(SRC), 'AXONLOOP_PROJECT': str(root), 'AXONLOOP_HOME': str(root / 'home')}

    def tearDown(self): self.tmp.cleanup()

    def test_dedupe_rank_prune(self):
        lid = self.run_fl('add', 'Use cargo check in edit loops', '--category', 'tooling', '--tags', 'rust,build')['added']
        self.assertEqual(self.run_fl('add', 'use cargo check in edit loops.', '--category', 'tooling', '--tags', 'rust')['updated'], lid)
        self.run_fl('add', 'Old note', '--category', 'tooling', '--tags', 'go', '--days', '0')
        top = self.run_fl('list', '--category', 'tooling', '--tags', 'rust')
        self.assertEqual([x['id'] for x in top], [lid])
        self.assertEqual(len(self.run_fl('prune', '--apply')['pruned']), 1)
        self.assertIn('rust', self.run_fl('distill')['candidates']['tooling'])


if __name__ == '__main__':
    unittest.main()
