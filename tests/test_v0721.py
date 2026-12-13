"""0.7.21: permissions editor (rules survive configure, force write, agents cannot edit permissions)."""
import json, os, shutil, stat, sys, tempfile, unittest
from pathlib import Path
from support import install, fl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/axonloop/core'))
import perms


class V0721(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
        install(cls.root, standard=False)

    @classmethod
    def tearDownClass(cls):
        for p in cls.root.rglob('*'):
            try: os.chmod(p, stat.S_IREAD | stat.S_IWRITE)
            except OSError: pass
        shutil.rmtree(cls.root, ignore_errors=True)

    def settings(self):
        return json.loads((self.root / '.claude/settings.json').read_text(encoding='utf-8'))['permissions']

    def test_rules_survive_configure_and_remove(self):
        r = fl(self.root, 'perms', 'allow', 'Bash(cargo *)'); self.assertEqual(r.returncode, 0, r.stderr)
        r = fl(self.root, 'perms', 'deny', 'Bash(curl *)'); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Bash(cargo *)', self.settings()['allow']); self.assertIn('Bash(curl *)', self.settings()['deny'])
        self.assertEqual(fl(self.root, 'configure', '--full', '--apply').returncode, 0)  # regeneration keeps them
        self.assertIn('Bash(cargo *)', self.settings()['allow'])
        self.assertEqual(fl(self.root, 'perms', 'ask', 'Bash(cargo *)').returncode, 0)  # moves between lists
        self.assertNotIn('Bash(cargo *)', self.settings()['allow'])
        self.assertEqual(fl(self.root, 'perms', 'remove', 'Bash(curl *)', 'Bash(cargo *)').returncode, 0)
        self.assertNotIn('Bash(curl *)', self.settings()['deny']); self.assertNotIn('Bash(cargo *)', self.settings().get('ask', []))
        self.assertEqual(fl(self.root, 'perms', 'reset').returncode, 0)

    def test_agents_cannot_edit_permissions_and_preset(self):
        self.assertIn('Bash(python .axonloop/fl.py perms *)', self.settings()['deny'])
        self.assertEqual(fl(self.root, 'perms', 'preset', 'standard').returncode, 0)
        self.assertEqual(self.settings()['defaultMode'], 'default')
        self.assertEqual(fl(self.root, 'perms', 'preset', 'autonomous').returncode, 0)
        self.assertEqual(self.settings()['defaultMode'], 'bypassPermissions')
        r = fl(self.root, 'perms', 'default-mode', 'nonsense'); self.assertNotEqual(r.returncode, 0)

    def test_force_write_unlocks_a_read_only_file(self):
        f = self.root / '.claude/settings.json'
        os.chmod(f, stat.S_IREAD)
        r = fl(self.root, 'perms', 'force'); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.access(f, os.W_OK)); self.assertEqual(self.settings()['defaultMode'], 'bypassPermissions')
        out = json.loads(r.stdout); self.assertTrue(out['applied'])

    def test_local_settings_conflict_is_settled(self):
        loc = self.root / '.claude/settings.local.json'
        loc.write_text(json.dumps({'permissions': {'defaultMode': 'default', 'ask': ['Bash(rm *)']}}), encoding='utf-8')
        self.assertTrue(perms.show(self.root)['warnings'])
        self.assertEqual(fl(self.root, 'perms', 'force').returncode, 0)
        p = json.loads(loc.read_text(encoding='utf-8'))['permissions']
        self.assertEqual(p['defaultMode'], 'bypassPermissions'); self.assertEqual(p['ask'], [])


if __name__ == '__main__':
    unittest.main()
