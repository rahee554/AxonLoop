"""FL-061: `pip install <repo>` (git/clone only, no PyPI) into a clean venv, then `axonloop setup` and a project's axonloop.py work.

Offline: the repo is copied to a temp dir and installed with --no-build-isolation --no-deps, so setuptools must be importable by
the interpreter running the tests (its folder is put on PYTHONPATH for the pip step). Otherwise the test is skipped.
"""
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VERSION = (REPO / 'src/axonloop/VERSION').read_text().strip()


def _reason():
    try:
        import setuptools, venv  # noqa: F401
        import wheel  # noqa: F401  (bdist_wheel: older setuptools needs the wheel package)
    except ImportError as e:
        return f'{e.name} is not importable here; pip install needs it offline (--no-build-isolation)'
    return None


@unittest.skipIf(_reason(), _reason() or '')
class PipInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import setuptools
        cls.tmp = Path(tempfile.mkdtemp(prefix='axonloop-pip-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.home = cls.tmp / 'home'
        cls.env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'AXONLOOP_PROJECT', 'CLAUDE_PROJECT_DIR', 'AXONLOOP_MODE')}
        cls.env.update(AXONLOOP_HOME=str(cls.home), PIP_DISABLE_PIP_VERSION_CHECK='1', PYTHONIOENCODING='utf-8')
        # a copy of the repo, so the build leaves no build/ or egg-info in the working tree
        cls.srcdir = cls.tmp / 'repo'
        cls.srcdir.mkdir()
        shutil.copytree(REPO / 'src', cls.srcdir / 'src', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for f in ('pyproject.toml', 'README.md'):
            shutil.copy2(REPO / f, cls.srcdir / f)
        cls.venv = cls.tmp / 'venv'
        subprocess.run([sys.executable, '-m', 'venv', str(cls.venv)], check=True, capture_output=True, timeout=300)
        scripts = cls.venv / ('Scripts' if os.name == 'nt' else 'bin')
        cls.py = scripts / ('python.exe' if os.name == 'nt' else 'python')
        cls.cli = scripts / ('axonloop.exe' if os.name == 'nt' else 'axonloop')
        r = subprocess.run([str(cls.py), '-m', 'pip', 'install', '--no-build-isolation', '--no-deps', '--no-index', str(cls.srcdir)],
                           capture_output=True, text=True, timeout=600,
                           env={**cls.env, 'PYTHONPATH': str(Path(setuptools.__file__).resolve().parents[1])})  # setuptools only for the build
        if r.returncode:
            raise AssertionError('pip install failed:\n' + r.stdout + r.stderr)

    def run_py(self, *args, cwd=None, check=True):
        r = subprocess.run([str(self.py), *map(str, args)], cwd=cwd or self.tmp, env=self.env, capture_output=True, text=True, timeout=180)
        if check and r.returncode:
            raise AssertionError(r.stdout + r.stderr)
        return r

    def test_1_package_data_is_installed(self):
        pkg = Path(self.run_py('-I', '-c', 'import axonloop.cli as c; print(c.ENGINE)').stdout.strip())
        self.assertIn('site-packages', pkg.parts, str(pkg))
        for rel in ('VERSION', 'cli.py', 'launcher/axonloop.py', 'launcher/global.py', 'dashboard/assets', 'dashboard/frontend',
                    'integrations/claude/profiles', 'integrations/claude/hooks/lifecycle.py', 'templates', 'catalog/skills', 'catalog/agents'):
            self.assertTrue((pkg / rel).exists(), 'missing from the installed package: ' + rel)
        self.assertTrue(list((pkg / 'docs/protocols').glob('*.md')), 'protocols missing')
        self.assertTrue(list((pkg / 'dashboard/frontend').rglob('*.js')), 'dashboard JS missing')
        self.assertEqual((pkg / 'VERSION').read_text().strip(), VERSION)

    def test_2_setup_install_and_fl(self):
        self.assertTrue(self.cli.is_file(), 'console script not created: ' + str(self.cli))
        out = json.loads(subprocess.run([str(self.cli), 'setup'], cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=180, check=True).stdout)
        self.assertEqual(out['version'], VERSION)
        eng = self.home / 'engines' / VERSION / 'axonloop'
        self.assertTrue((eng / 'cli.py').is_file())
        self.assertTrue((eng / 'VERSION').is_file() and any((eng / 'dashboard/frontend').rglob('*.js')))
        self.assertEqual((self.home / 'engines/current.txt').read_text().strip(), VERSION)
        self.assertTrue((self.home / 'bin/axonloop.py').is_file())
        proj = self.tmp / 'proj'
        proj.mkdir()
        subprocess.run(['git', 'init', '-q', str(proj)], check=False, capture_output=True)
        r = subprocess.run([str(self.cli), 'install', str(proj), '--apply'], cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        fl = proj / '.axonloop/axonloop.py'
        self.assertTrue(fl.is_file())
        # global engine copy in AXONLOOP_HOME
        s = self.run_py(fl, 'status', cwd=proj)
        self.assertTrue(s.stdout.strip(), s.stderr)
        v = self.run_py(fl, 'version', cwd=proj)
        info = json.loads(v.stdout)
        self.assertEqual(info['engine'], VERSION)
        self.assertEqual(Path(info['engine_path']).resolve(), eng.resolve())

    def test_3_launcher_falls_back_to_importable_package(self):
        proj = self.tmp / 'proj'
        if not (proj / '.axonloop/axonloop.py').is_file():
            self.skipTest('depends on test_2')
        shutil.rmtree(self.home / 'engines')  # no engine in AXONLOOP_HOME: the pip-installed package must be used
        v = self.run_py(proj / '.axonloop/axonloop.py', 'version', cwd=proj)
        self.assertIn('site-packages', Path(json.loads(v.stdout)['engine_path']).parts)
        s = self.run_py(proj / '.axonloop/axonloop.py', 'status', cwd=proj)
        self.assertTrue(s.stdout.strip(), s.stderr)


if __name__ == '__main__':
    unittest.main()
