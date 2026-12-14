"""0.7.6: projects are kept in the global registry, and `update all` / `--project PATH` update them from anywhere."""
import json, shutil, tempfile, unittest
from pathlib import Path
from support import install, fl, HOME


class UpdateAll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix='fl-upall-'))
        cls.a, cls.b = cls.base / 'a', cls.base / 'b'
        for p in (cls.a, cls.b):
            p.mkdir()
            install(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def test_installed_projects_are_in_global_registry(self):
        reg = json.loads((HOME / 'projects.json').read_text(encoding='utf-8'))
        keys = {str(Path(k).resolve()) for k in reg}
        self.assertIn(str(self.a.resolve()), keys)
        self.assertIn(str(self.b.resolve()), keys)

    def test_update_all_runs_in_each_registered_project(self):
        r = fl(self.a, 'update', 'all', '--dry-run', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        roots = {p['root'] for p in json.loads(r.stdout)['projects']}
        self.assertTrue({str(self.a.resolve()), str(self.b.resolve())} <= roots)

    def test_update_project_path(self):
        r = fl(self.a, 'update', 'status', '--project', str(self.b))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)['root'], str(self.b.resolve()))

    def test_full_replaces_edited_files_with_backup(self):
        files = json.loads((self.b / '.axonloop/installed.json').read_text(encoding='utf-8'))['files']
        rel = next(r for r in files if r.endswith('.md') and r.startswith('.claude/'))
        f = self.b / rel
        f.write_text('locally edited\n', encoding='utf-8')
        r = fl(self.b, 'update', 'apply', timeout=300)
        self.assertIn(rel, json.loads(r.stdout)['kept_edited'])
        r = fl(self.b, 'update', 'apply', '--full', timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertNotEqual(f.read_text(encoding='utf-8'), 'locally edited\n')
        self.assertEqual((self.b / out['backup'] / rel).read_text(encoding='utf-8'), 'locally edited\n')

    def test_project_path_must_be_axonloop(self):
        r = fl(self.a, 'update', 'status', '--project', str(self.base))
        self.assertNotEqual(r.returncode, 0)


if __name__ == '__main__':
    unittest.main()
