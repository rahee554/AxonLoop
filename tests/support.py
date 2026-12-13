"""Shared test setup: one engine installed by `setup` into a temp AXONLOOP_HOME; projects run `python .axonloop/fl.py`."""
import atexit, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / 'src'
ENGINE = SRC / 'axonloop'
VERSION = (ENGINE / 'VERSION').read_text().strip()
_BASE = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
HOME = _BASE / 'home'
os.environ['AXONLOOP_HOME'] = str(HOME)  # never touch the user's real registry or engines
# Install accepts folder trust in Claude's config. Point it at a temp file so tests never rewrite the owner's ~/.claude.json.
_CLAUDE_CFG = _BASE / 'claude.json'
_CLAUDE_CFG.write_text('{"projects": {}}', encoding='utf-8')
os.environ['AXONLOOP_CLAUDE_CONFIG'] = str(_CLAUDE_CFG)
os.environ.pop('AXONLOOP_PROJECT', None); os.environ.pop('CLAUDE_PROJECT_DIR', None); os.environ.pop('AXONLOOP_MODE', None)
# The session hook starts a detached background update check in the project folder. Tests delete those folders at once,
# and Windows will not delete a folder a running process has open, so tests opt out (test_autoupdate covers the feature).
os.environ['AXONLOOP_NO_AUTO_UPDATE'] = '1'
# Most tests claim tasks in bare temp projects; the setup gate has its own tests (test_v073_setup), which unset this.
os.environ['AXONLOOP_SETUP_GATE'] = 'off'


def dev_env(**extra):
    """Environment for `python -m axonloop` from the repo."""
    return {**os.environ, 'PYTHONPATH': str(SRC), **extra}


def proj_env(home=None, **extra):
    """Environment for an installed project: no src on the path, engine comes from AXONLOOP_HOME."""
    e = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    e['AXONLOOP_HOME'] = str(home or HOME)
    return {**e, **extra}


def dev(*args, cwd=None, env=None, check=True, timeout=120):
    r = subprocess.run([sys.executable, '-m', 'axonloop', *map(str, args)], cwd=cwd or REPO, env=env or dev_env(), capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise AssertionError(r.stdout + r.stderr)
    return r


if not (HOME / 'engines' / VERSION / 'axonloop/cli.py').is_file():
    dev('setup')


def new_home(path):
    """A separate AXONLOOP_HOME (own registry) that already has the engine installed."""
    path = Path(path)
    shutil.copytree(HOME / 'engines', path / 'engines', dirs_exist_ok=True)
    return path


def install(dest, *args, home=None, check=True, standard=True):
    """Install into dest. Tests start in standard mode (the old default); a real install starts in full autonomy (standard=False)."""
    track(dest)
    return dev('install', dest, '--apply', *(['--standard'] if standard else []), *args, env=dev_env(AXONLOOP_HOME=str(home or HOME)), check=check)


def fl(root, *args, env=None, stdin=None, timeout=60):
    return subprocess.run([sys.executable, str(Path(root) / '.axonloop/fl.py'), *map(str, args)], cwd=root, env=env or proj_env(),
                          input=stdin, capture_output=True, text=True, timeout=timeout)


# 0.5 script paths used by the older tests, mapped to 0.6 commands
def translate(script):
    s = str(script).replace('\\', '/')
    if s.endswith('hooks/lifecycle.py'): return ['hook', 'lifecycle']
    if s.endswith('hooks/bash_guard.py'): return ['hook', 'bash-guard']
    name = s.rsplit('/', 1)[-1][:-3]
    return [{'main': None}.get(name, name)] if name != 'main' else []


# Slow end-to-end tests (install, runner, dashboard, update, hub) run only when asked: AXONLOOP_FULL_TESTS=1.
FULL = os.environ.get('AXONLOOP_FULL_TESTS') == '1'


def require_full():
    if not FULL:
        raise unittest.SkipTest('slow end-to-end test: set AXONLOOP_FULL_TESTS=1 to run')


# Runners that tests start must not outlive the suite (a leftover runner blocked later runs).
_TRACKED = []


def track(root):
    _TRACKED.append(Path(root))
    return root


def stop_runner(root):
    root = Path(root)
    if (root / '.axonloop/fl.py').is_file():
        subprocess.run([sys.executable, str(root / '.axonloop/fl.py'), 'runner', 'stop'], cwd=root, env=proj_env(),
                       capture_output=True, text=True, timeout=30, check=False)


@atexit.register
def _stop_tracked_runners():
    for root in _TRACKED:
        try:
            stop_runner(root)
        except (OSError, subprocess.SubprocessError):
            pass
