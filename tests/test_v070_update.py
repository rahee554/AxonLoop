"""0.7.0 update availability, changelog extraction and the update-adapter trigger."""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

sys.path.insert(0, str(support.ENGINE / 'scripts')); sys.path.insert(0, str(support.SRC))
import update

CL = "# Changelog\n\n## 0.9.2\n\n- **Docs:** new `x`.\n  continued line.\n- Second.\n\n## 0.9.1\n\n- Patch.\n\n## 0.9.0\n\n- Old.\n"


class Changelog(unittest.TestCase):
    def test_parse_and_window(self):
        secs = update.parse_changelog(CL)
        self.assertEqual([s['version'] for s in secs], ['0.9.2', '0.9.1', '0.9.0'])
        self.assertEqual(secs[0]['bullets'][0], '**Docs:** new `x`. continued line.')
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'CHANGELOG.md').write_text(CL, encoding='utf-8')
            got = update.changelog_between('0.9.0', '0.9.2', [d])
            self.assertEqual([s['version'] for s in got], ['0.9.2', '0.9.1'])
            self.assertEqual([s['version'] for s in update.changelog_between('0.9.0', '0.9.1', [d])], ['0.9.1'])


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def fl(self, *a):
        return support.fl(self.root, *a)

    def test_check_sees_newer_source_checkout_and_writes_changelog(self):
        (self.root / '.axonloop/VERSION').write_text('0.0.1\n')
        repo = Path(self.tmp.name) / 'repo'
        shutil.copytree(support.ENGINE, repo / 'src/axonloop', ignore=shutil.ignore_patterns('__pycache__'))
        (repo / 'src/axonloop/VERSION').write_text('99.0.0\n')
        (repo / 'CHANGELOG.md').write_text("## 99.0.0\n\n- Change docs.\n\n## 0.0.0\n\n- Ancient.\n", encoding='utf-8')
        out = json.loads(self.fl('update', 'check', '--force', '--from', str(repo)).stdout)
        self.assertTrue(out['available']); self.assertEqual((out['current'], out['latest']), ('0.0.1', '99.0.0'))
        cache = json.loads((self.root / '.axonloop/runtime/update.json').read_text(encoding='utf-8'))
        self.assertEqual([s['version'] for s in cache['changelog']], ['99.0.0'])
        for k in ('current', 'latest', 'available', 'checked_at'):
            self.assertIn(k, cache)

    def test_adapt_prints_instruction_and_writes_request(self):
        r = self.fl('update', 'adapt')
        self.assertIn('use the update-adapter agent on .axonloop/runtime/update/*', r.stdout)
        req = json.loads((self.root / '.axonloop/runtime/update/adapt-request.json').read_text(encoding='utf-8'))
        self.assertEqual(req['agent'], 'update-adapter')

    def test_adapter_agent_is_installed_and_documented(self):
        a = self.root / '.claude/agents/update-adapter.md'
        self.assertTrue(a.is_file()); self.assertIn('model: sonnet', a.read_text(encoding='utf-8'))
        doc = (support.ENGINE / 'docs/protocols/commands.md').read_text(encoding='utf-8')
        self.assertIn('Changelog discipline', doc)


if __name__ == '__main__':
    unittest.main()
