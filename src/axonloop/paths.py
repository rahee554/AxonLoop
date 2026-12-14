"""Where things are: the engine (this package) and the project it works on.

ENGINE  the axonloop package directory: code, frontend, templates, catalog, protocol sources.
ROOT    the project root: AXONLOOP_PROJECT, else CLAUDE_PROJECT_DIR, else the nearest ancestor of the
        working directory holding .axonloop/axonloop.py, .axonloop/project or .axonloop/config (else the cwd).
P       ROOT/.axonloop: project data only (project/, config/, runtime/, logs/, archive/, backups/, docs/, VERSION).
"""
import os, sys
from pathlib import Path

# The old name still works: FORGELOOP_X is read as AXONLOOP_X when the new variable is not set.
for _k, _v in list(os.environ.items()):
    if _k.startswith('FORGELOOP_') and ('AXONLOOP_' + _k[10:]) not in os.environ:
        os.environ['AXONLOOP_' + _k[10:]] = _v

ENGINE = Path(__file__).resolve().parent
VERSION = (ENGINE / 'VERSION').read_text(encoding='utf-8').strip()
LAUNCHER = 'axonloop.py'
LEGACY_LAUNCHER = 'fl.py'  # <= 0.7.22: kept as a small shim after the project is moved
MARKERS = (LAUNCHER, LEGACY_LAUNCHER, 'project', 'config')


def is_project(d):
    f = Path(d) / '.axonloop'
    return any((f / m).exists() for m in MARKERS)


def find_root(start=None):
    for var in ('AXONLOOP_PROJECT', 'CLAUDE_PROJECT_DIR'):
        v = os.environ.get(var)
        if v and Path(v).is_dir() and (var == 'AXONLOOP_PROJECT' or is_project(v)):
            return Path(v).resolve()
    cur = Path(start or os.getcwd()).resolve()
    for d in (cur, *cur.parents):
        if is_project(d):
            return d
    return cur


ROOT = find_root()
P = ROOT / '.axonloop'


def home():
    return Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')


def real_python(name='python'):
    """True when `name` on PATH is a working interpreter. On Windows the WindowsApps `python.exe` is a Store stub
    that only prints "Python was not found", so hooks and MCP servers launched as `python` silently fail."""
    import shutil
    exe = shutil.which(name)
    return bool(exe) and 'windowsapps' not in exe.replace('\\', '/').lower()


def python_cmd():
    """Interpreter for commands Claude Code runs (hooks, MCP): `python` when it works, else this interpreter's
    absolute path (forward slashes, quoted when it holds spaces)."""
    if real_python('python'):
        return 'python'
    exe = Path(sys.executable).as_posix()
    return f'"{exe}"' if ' ' in exe else exe


def boot_argv(engine=ENGINE):
    """argv prefix that runs the axonloop CLI of `engine` in a fresh interpreter."""
    code = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
    return [sys.executable, '-c', code, str(Path(engine).parent)]


def launcher(root=None):
    """The project's launcher file (axonloop.py, or fl.py before the project was moved), or None."""
    d = Path(root or ROOT) / '.axonloop'
    return next((d / n for n in (LAUNCHER, LEGACY_LAUNCHER) if (d / n).is_file()), None)


def cli_argv(*args, root=None):
    """Command that runs an AxonLoop CLI command for a project: its own launcher if present (pinned version)."""
    root = Path(root or ROOT)
    fl = launcher(root)
    if fl and root.resolve() != ROOT.resolve():
        return [sys.executable, str(fl), *args]
    return [*boot_argv(), *args]


def cli_env(root=None):
    return {**os.environ, 'AXONLOOP_PROJECT': str(Path(root or ROOT))}
