"""0.7.22: ForgeLoop -> AxonLoop. An old project is moved by its first command; the plan is moved, never edited."""
import json, os, re, shutil, sys, tempfile, unittest
from pathlib import Path
from support import install, dev, dev_env, HOME

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from axonloop.core import legacy_name


def old_name(s):
    return re.sub(r'axonloop', lambda m: 'forgeloop', re.sub(r'AxonLoop', 'ForgeLoop', re.sub(r'AXONLOOP', 'FORGELOOP', s)), flags=re.I) if False else s.replace('AXONLOOP', 'FORGELOOP').replace('AxonLoop', 'ForgeLoop').replace('axonloop', 'forgeloop')


def make_legacy(root):
    """An installed project turned back into what 0.7.21 left on disk."""
    new = root / '.axonloop'
    os.replace(new, root / '.forgeloop')
    old = root / '.forgeloop'
    for p in [root / 'AGENTS.md', root / '.mcp.json', root / '.claude/settings.json', *(old / 'docs').rglob('*.md'), *(old / 'config').glob('*.json')]:
        if p.is_file():
            p.write_text(old_name(p.read_text(encoding='utf-8')), encoding='utf-8')
    rec = json.loads((old / 'installed.json').read_text(encoding='utf-8'))
    rec['files'] = {old_name(k): v for k, v in rec['files'].items()}
    (old / 'installed.json').write_text(json.dumps(rec), encoding='utf-8')
    if (root / 'axonloop.cmd').is_file():
        (root / 'axonloop.cmd').replace(root / 'forgeloop.cmd')
        (root / 'forgeloop.cmd').write_text(old_name((root / 'forgeloop.cmd').read_text(encoding='utf-8')), encoding='utf-8')
    (old / 'fl.py').write_text('# old launcher\nimport sys\nsys.exit("old launcher")\n', encoding='utf-8')


class Rename(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
        install(self.root, standard=False)
        make_legacy(self.root)
        self.plan = (self.root / '.forgeloop/project/plan.json').read_bytes() if (self.root / '.forgeloop/project/plan.json').exists() else None

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_text_mapping_renames_the_repository_url(self):
        self.assertEqual(legacy_name.rename_text('ForgeLoop forgeloop FORGELOOP_HOME .forgeloop/fl.py'), 'AxonLoop axonloop AXONLOOP_HOME .axonloop/fl.py')
        self.assertIn('github.com/rahee554/AxonLoop', legacy_name.rename_text('https://github.com/rahee554/AxonLoop.git'))

    def test_migrate_project_moves_and_rewrites(self):
        self.assertEqual(legacy_name.legacy_root(self.root), self.root.resolve())
        r = legacy_name.migrate_project(self.root)
        self.assertTrue(r['moved'])
        self.assertFalse((self.root / '.forgeloop').exists()); self.assertTrue((self.root / '.axonloop/fl.py').is_file())
        self.assertIn('.axonloop/fl.py', (self.root / '.claude/settings.json').read_text(encoding='utf-8'))
        self.assertNotIn('forgeloop', (self.root / '.claude/settings.json').read_text(encoding='utf-8').lower())
        self.assertIn('axonloop', json.loads((self.root / '.mcp.json').read_text(encoding='utf-8'))['mcpServers'])
        self.assertTrue((self.root / 'axonloop.cmd').is_file()); self.assertFalse((self.root / 'forgeloop.cmd').exists())
        self.assertTrue(list((self.root / '.axonloop/backups').glob('rename-*/AGENTS.md')))  # originals are kept
        if self.plan is not None:
            self.assertEqual((self.root / '.axonloop/project/plan.json').read_bytes(), self.plan)  # never edited
        rec = json.loads((self.root / '.axonloop/installed.json').read_text(encoding='utf-8'))
        self.assertTrue(all(not k.startswith('.forgeloop') for k in rec['files']))
        self.assertIsNone(legacy_name.legacy_root(self.root))
        self.assertFalse(legacy_name.migrate_project(self.root)['moved'])  # a second run does nothing

    def test_first_command_moves_the_project_and_runs(self):
        r = dev('answer', 'summary', cwd=self.root, env=dev_env(AXONLOOP_PROJECT=str(self.root)), check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('moved', r.stderr); self.assertTrue((self.root / '.axonloop').is_dir()); self.assertFalse((self.root / '.forgeloop').exists())
        self.assertIn('{', r.stdout)

    def test_a_running_runner_blocks_the_move(self):
        d = self.root / '.forgeloop/runtime/runner'; d.mkdir(parents=True, exist_ok=True)
        (d / 'runner.json').write_text(json.dumps({'state': 'running', 'supervisor_pid': os.getpid()}), encoding='utf-8')
        with self.assertRaises(RuntimeError):
            legacy_name.migrate_project(self.root)
        self.assertTrue((self.root / '.forgeloop').is_dir())

    def test_old_environment_variables_are_still_read(self):
        r = dev('version', env=dev_env(FORGELOOP_X_TEST='1'), check=False)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_home_moves_and_old_engines_go(self):
        base = Path(tempfile.mkdtemp(prefix='axonloop-tests-')); old = base / 'old'; new = base / 'new'
        try:
            (old / 'engines/0.7.21/forgeloop').mkdir(parents=True); (old / 'engines/0.7.21/forgeloop/cli.py').write_text('x', encoding='utf-8')
            (old / 'engines/current.txt').write_text('0.7.21\n', encoding='utf-8'); (old / 'projects.json').write_text('{"a": 1}', encoding='utf-8')
            (old / 'bin').mkdir(); (old / 'bin/forgeloop.cmd').write_text('x', encoding='utf-8')
            r = legacy_name.migrate_home(new, old)
            self.assertTrue(r['moved']); self.assertEqual((new / 'projects.json').read_text(encoding='utf-8'), '{"a": 1}')
            self.assertFalse((new / 'engines/0.7.21').exists()); self.assertFalse((new / 'engines/current.txt').exists())
            self.assertFalse((new / 'bin/forgeloop.cmd').exists())
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
