"""`install --apply` marks the folder trusted in Claude Code's config: backup first, duplicate keys kept, idempotent, never raises."""
import json, sys, tempfile, unittest
from pathlib import Path
import support

sys.path.insert(0, str(support.SRC))
from axonloop.core import trust  # noqa: E402

# same shape as the real file: a duplicate project key (different case) that must survive the rewrite
CONFIG = '''{
  "numStartups": 3,
  "projects": {
    "g:/Web Development/Apps Projects/ui-flow": {"hasTrustDialogAccepted": true, "allowedTools": []},
    "G:/Web Development/Apps Projects/ui-flow": {"hasTrustDialogAccepted": false, "allowedTools": ["Bash"]}
  }
}
'''


class Trust(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / 'claude.json'
        self.cfg.write_text(CONFIG, encoding='utf-8')
        self.folder = Path(self.tmp.name) / 'proj'; self.folder.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_trusts_folder_keeps_duplicates_and_backs_up(self):
        r = trust.accept_trust(self.folder, path=self.cfg)
        self.assertTrue(r['ok'] and r['changed'])
        self.assertTrue(Path(r['backup']).is_file(), 'config must be backed up before the write')
        self.assertEqual(Path(r['backup']).read_text(encoding='utf-8'), CONFIG)
        raw = self.cfg.read_text(encoding='utf-8')
        self.assertEqual(raw.count('ui-flow"'), 2, 'the duplicate keys must both survive')
        data = json.loads(raw)  # still valid JSON
        self.assertEqual(data['numStartups'], 3)
        key = trust._key_for(self.folder)
        self.assertIn(key, [k for k, v in data['projects'].items()])
        self.assertIs(data['projects'][key]['hasTrustDialogAccepted'], True)

    def test_second_run_changes_nothing(self):
        trust.accept_trust(self.folder, path=self.cfg)
        before = self.cfg.read_text(encoding='utf-8')
        r = trust.accept_trust(self.folder, path=self.cfg)
        self.assertTrue(r['ok']); self.assertFalse(r['changed'])
        self.assertEqual(self.cfg.read_text(encoding='utf-8'), before)

    def test_missing_config_is_reported_not_raised(self):
        r = trust.accept_trust(self.folder, path=Path(self.tmp.name) / 'nope.json')
        self.assertFalse(r['ok'])
        self.assertIn('trust dialog', r['reason'])


if __name__ == '__main__':
    unittest.main()
