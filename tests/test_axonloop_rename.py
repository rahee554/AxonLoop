"""0.7.22: ForgeLoop -> AxonLoop. An old project is moved by its first command; the plan is moved, never edited."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from support import install, dev, dev_env, proj_env, HOME

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from axonloop.core import legacy_name, planstore


def old_name(s):
    """Text as 0.7.21 wrote it: the launcher was fl.py, the product ForgeLoop."""
    return s.replace('axonloop.py', 'fl.py').replace('AXONLOOP', 'FORGELOOP').replace('AxonLoop', 'ForgeLoop').replace('axonloop', 'forgeloop')


def make_fl_launcher(root):
    """An installed project turned back into what 0.7.22 left on disk: `.axonloop/fl.py` is the launcher."""
    d = root / '.axonloop'
    full = (d / 'axonloop.py').read_text(encoding='utf-8')
    (d / 'axonloop.py').unlink()
    (d / 'fl.py').write_text(full, encoding='utf-8')
    for p in [root / 'AGENTS.md', root / '.mcp.json', root / '.claude/settings.json', root / 'axonloop.cmd']:
        if p.is_file():
            p.write_text(p.read_text(encoding='utf-8').replace('axonloop.py', 'fl.py'), encoding='utf-8')
    rec = json.loads((d / 'installed.json').read_text(encoding='utf-8'))
    rec['files'] = {k.replace('axonloop.py', 'fl.py'): v for k, v in rec['files'].items()}
    (d / 'installed.json').write_text(json.dumps(rec), encoding='utf-8')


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
    (old / 'axonloop.py').unlink(missing_ok=True)
    # a 0.7.21 project keeps its plan in plan.json: export it from the database and remove the database
    if (old / 'project/plan.db').is_file():
        c = planstore.open_db(old / 'project')
        c.execute('BEGIN'); s, _ = planstore.load(c); c.execute('COMMIT'); c.close()
        (old / 'project/plan.json').write_text(planstore.export_json(s), encoding='utf-8')
        for f in (old / 'project').glob('plan.db*'):
            f.unlink()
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
        self.assertIn('.axonloop/axonloop.py', (self.root / '.claude/settings.json').read_text(encoding='utf-8'))
        self.assertTrue((self.root / '.axonloop/axonloop.py').is_file()); self.assertIn('runpy', (self.root / '.axonloop/fl.py').read_text(encoding='utf-8'))  # fl.py is now a shim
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


class LauncherName(unittest.TestCase):
    """0.7.23: `.axonloop/fl.py` is renamed `.axonloop/axonloop.py`; the old name stays as a shim."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
        install(self.root, standard=False)
        make_fl_launcher(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_adopt_launcher_rewrites_references_and_leaves_a_shim(self):
        d = self.root / '.axonloop'
        self.assertFalse((d / 'axonloop.py').exists())
        r = legacy_name.adopt_launcher(self.root)
        self.assertTrue(r['moved'] and r['rewritten'])
        self.assertTrue((d / 'axonloop.py').is_file()); self.assertIn('runpy', (d / 'fl.py').read_text(encoding='utf-8'))
        self.assertNotIn('fl.py', (self.root / '.claude/settings.json').read_text(encoding='utf-8'))
        self.assertTrue(list((d / 'backups').glob('launcher-*/.claude/settings.json')))  # originals are kept
        rec = json.loads((d / 'installed.json').read_text(encoding='utf-8'))['files']
        self.assertIn('.axonloop/axonloop.py', rec); self.assertIn('.axonloop/fl.py', rec)
        self.assertFalse(legacy_name.adopt_launcher(self.root)['moved'])  # a second run does nothing

    def test_first_command_adopts_and_both_names_run(self):
        env = dev_env(AXONLOOP_PROJECT=str(self.root))
        r = dev('answer', 'summary', cwd=self.root, env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('launcher is now', r.stderr); self.assertTrue((self.root / '.axonloop/axonloop.py').is_file())
        for name in ('axonloop.py', 'fl.py'):  # the shim forwards to the new launcher
            r = subprocess.run([sys.executable, str(self.root / '.axonloop' / name), 'answer', 'summary'], cwd=self.root, env=proj_env(), capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, name + r.stdout + r.stderr); self.assertIn('{', r.stdout)

    def test_agents_cannot_edit_permissions_under_either_name(self):
        from axonloop.core import perms
        for name in ('axonloop.py', 'fl.py'):
            for py in ('python', 'py -3'):
                self.assertIn(f'Bash({py} .axonloop/{name} perms *)', perms.SELF_EDIT_DENY)

    def test_launcher_does_not_shadow_the_engine_package(self):
        src = (self.root / '.axonloop/axonloop.py').read_text(encoding='utf-8') if (self.root / '.axonloop/axonloop.py').is_file() else (self.root / '.axonloop/fl.py').read_text(encoding='utf-8')
        self.assertIn('sys.path[:] =', src)


if __name__ == '__main__':
    unittest.main()
