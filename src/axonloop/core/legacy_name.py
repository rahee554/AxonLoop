"""Move a machine and its projects from the old name (ForgeLoop, `.forgeloop`) to AxonLoop (`.axonloop`).

Nothing is lost: project data (plan, config, logs) is moved, not copied, and every text file that is rewritten is first
saved under `.axonloop/backups/rename-<time>/`. The plan and other project data files are never edited, only moved.

  migrate_project(root)   `.forgeloop/` -> `.axonloop/`, launcher, shim, hooks, MCP entry, docs, hash record.
  migrate_home()          `~/.forgeloop` -> `~/.axonloop`; old engines are dropped, `setup` installs the new one.
  adopt_launcher(root)    0.7.23: `.axonloop/fl.py` -> `.axonloop/axonloop.py`; `fl.py` stays as a small shim.
  LEGACY_STUB             a tiny `forgeloop` engine left at `~/.forgeloop/engines/0.99.0/forgeloop` so an old project
                          launcher (`.forgeloop/fl.py`) hands over to AxonLoop, which migrates the project on first use.
"""
import hashlib, json, os, re, shutil, subprocess, time
from pathlib import Path

OLD, NEW = '.forgeloop', '.axonloop'
PROTECT = {'rahee554/AxonLoop': '\x00A\x00', 'rahee554/forgeloop': '\x00B\x00'}  # the GitHub repository keeps its name until it is renamed there
PAT = re.compile(r'forgeloop', re.I)
TEXT_EXT = {'.md', '.json', '.txt', '.cmd', '.yml', '.yaml', '.toml', '.py', ''}

# What `.axonloop/fl.py` becomes: the old name keeps working (hooks in a running session, MCP entries, habits).
LAUNCHER_SHIM = '''"""Deprecated name of axonloop.py (since 0.7.23). Kept so old hooks, MCP entries and habits keep working."""
import runpy, sys
from pathlib import Path

_new = Path(__file__).resolve().with_name('axonloop.py')
sys.argv[0] = str(_new)
runpy.run_path(str(_new), run_name='__main__')
'''
LAUNCHER_PAT = re.compile(r'\bfl\.py\b')

LEGACY_STUB = '''"""Hands over to AxonLoop (the renamed ForgeLoop). Left so an old project launcher keeps working until it is migrated."""
import os, subprocess, sys
from pathlib import Path


def main(argv):
    if argv[:1] == ['hook']:
        return 0  # a hook must never block; the project is migrated by the next real command
    root = os.environ.get('FORGELOOP_PROJECT') or os.environ.get('AXONLOOP_PROJECT') or os.getcwd()
    home = Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')
    try:
        cur = (home / 'engines/current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        sys.stderr.write('ForgeLoop is now AxonLoop. Run `python -m axonloop setup` from the AxonLoop repository once.\\n')
        return 2
    eng = home / 'engines' / cur
    code = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
    sys.stderr.write('ForgeLoop is now AxonLoop: handing over (this project moves to .axonloop on the first command).\\n')
    return subprocess.call([sys.executable, '-c', code, str(eng), *argv], env={**os.environ, 'AXONLOOP_PROJECT': root}, cwd=root)
'''


def rename_text(s):
    for k, v in PROTECT.items():
        s = s.replace(k, v)

    def m(x):
        t = x.group(0)
        return 'AXONLOOP' if t.isupper() else 'AxonLoop' if t == 'ForgeLoop' else 'axonloop' if t.islower() else 'Axonloop'
    s = PAT.sub(m, s)
    for k, v in PROTECT.items():
        s = s.replace(v, k)
    return s


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.name == 'nt':
        r = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def legacy_root(start=None):
    """The project that still uses `.forgeloop` (and has no `.axonloop` yet), from the environment or the working directory."""
    cands = [os.environ.get(v) for v in ('AXONLOOP_PROJECT', 'FORGELOOP_PROJECT', 'CLAUDE_PROJECT_DIR')]
    cur = Path(start or os.getcwd()).resolve()
    cands += [str(d) for d in (cur, *cur.parents)]
    for c in cands:
        if not c:
            continue
        d = Path(c)
        if (d / NEW).exists():
            return None
        if (d / OLD).is_dir() and any((d / OLD / m).exists() for m in ('fl.py', 'project', 'config')):
            return d.resolve()
    return None


def _move(src, dst):
    try:
        os.replace(src, dst)
    except OSError:  # a handle is open (editor, antivirus): copy, then remove what can be removed
        shutil.copytree(src, dst, dirs_exist_ok=True)
        shutil.rmtree(src, ignore_errors=True)


def _targets(root, new):
    root = Path(root)
    for n in ('AGENTS.md', 'CLAUDE.md', 'GEMINI.md', '.mcp.json', '.gitignore'):
        if (root / n).is_file():
            yield root / n
    if (root / '.claude').is_dir():
        for p in (root / '.claude').rglob('*'):
            if p.is_file() and p.suffix.lower() in ('.md', '.json') and 'backups' not in p.parts:
                yield p
    for sub in ('docs', 'merge', 'config'):
        d = new / sub
        if d.is_dir():
            for p in d.rglob('*'):
                if p.is_file() and p.suffix.lower() in ('.md', '.json', '.txt'):
                    yield p
    for n in ('AGENTS.forgeloop.md', 'AGENTS.axonloop.md', 'project/autonomy-request.md', '.gitignore'):
        if (new / n).is_file():
            yield new / n


def rename_skill_dirs(root):
    """`.claude/skills/forgeloop-setup` -> `axonloop-setup` (and any other folder or file named after the old name)."""
    out = []
    base = Path(root) / '.claude'
    if base.is_dir():
        for p in sorted(base.rglob('*'), key=lambda x: -len(x.parts)):
            if PAT.search(p.name) and 'backups' not in p.parts:
                dst = p.with_name(rename_text(p.name))
                if not dst.exists():
                    os.replace(p, dst); out.append(dst.relative_to(root).as_posix())
    return out


def migrate_project(root, engine=None):
    """Returns {'moved': bool, 'rewritten': [...], 'backup': path}. Raises RuntimeError while a runner is still running."""
    root = Path(root).resolve()
    old, new = root / OLD, root / NEW
    if not old.is_dir() or new.exists():
        return {'moved': False, 'rewritten': []}
    try:
        st = json.loads((old / 'runtime/runner/runner.json').read_text(encoding='utf-8'))
        if st.get('state') == 'running' and pid_alive(st.get('supervisor_pid')):
            raise RuntimeError(f'The runner of {root} is running: stop it first (python .forgeloop/fl.py runner stop).')
    except (OSError, ValueError):
        pass
    _move(old, new)
    from axonloop.paths import ENGINE, VERSION
    stamp = time.strftime('%Y%m%d-%H%M%S')
    bak = new / 'backups' / f'rename-{stamp}'
    done = []
    pre = {}
    for p in _targets(root, new):
        try:
            raw = p.read_bytes()
            text = raw.decode('utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        out = rename_text(text)
        pre[p] = _sha(raw)
        if out != text:
            b = bak / p.relative_to(root)
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(raw)
            p.write_bytes(out.encode('utf-8'))
            done.append(p.relative_to(root).as_posix())
    if (new / 'AGENTS.forgeloop.md').is_file():
        os.replace(new / 'AGENTS.forgeloop.md', new / 'AGENTS.axonloop.md')
    done += rename_skill_dirs(root)
    # launcher, pin and the root shim come from the engine that is doing the migration
    (new / 'fl.py').write_text(LAUNCHER_SHIM, encoding='utf-8')  # adopt_launcher below installs axonloop.py and rewrites the references
    (new / 'VERSION').write_text(VERSION + '\n', encoding='utf-8')
    shim = root / 'axonloop.cmd'
    if (root / 'forgeloop.cmd').is_file() and 'fl.py' in (root / 'forgeloop.cmd').read_text(encoding='utf-8', errors='replace'):
        shutil.copy2(ENGINE / 'launcher/axonloop.cmd', shim)
        (root / 'forgeloop.cmd').unlink()
    # hash record: same files under the new names; an unedited file stays "unedited" after the text rewrite
    rec = new / 'installed.json'
    try:
        j = json.loads(rec.read_text(encoding='utf-8'))
        files = {}
        for k, h in (j.get('files') or {}).items():
            nk = rename_text(k)
            f = root / nk
            # an untouched file stays untouched after the text rewrite; an edited one stays edited
            files[nk] = _sha(f.read_bytes()) if f.is_file() and pre.get(f) == h else h
        files['.axonloop/fl.py'] = _sha((new / 'fl.py').read_bytes())
        if shim.is_file():
            files['axonloop.cmd'] = _sha(shim.read_bytes()); files.pop('forgeloop.cmd', None)
        j['files'] = files; j['version'] = VERSION
        rec.write_text(json.dumps(j, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError):
        pass
    try:
        s = json.loads((new / 'source.json').read_text(encoding='utf-8'))
        s['engine'] = str(ENGINE); s['version'] = VERSION
        (new / 'source.json').write_text(json.dumps(s, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError):
        pass
    done += adopt_launcher(root).get('rewritten', [])
    return {'moved': True, 'root': str(root), 'rewritten': done, 'backup': str(bak) if done else None}


def _launcher_targets(root, new):
    yield from _targets(root, new)
    for n in ('axonloop.cmd', 'axonloop'):
        if (root / n).is_file():
            yield root / n


def adopt_launcher(root):
    """`.axonloop/fl.py` -> `.axonloop/axonloop.py` in a project that still has the old launcher name.

    Installs the new launcher, rewrites every text reference (hooks, MCP entry, instructions, agents, skills, docs, shims;
    originals saved under `.axonloop/backups/launcher-<time>/`), turns `fl.py` into a small shim and updates the hash record.
    Safe to run twice; a running runner keeps working because the shim forwards to the new launcher."""
    root = Path(root).resolve()
    new = root / NEW
    old_l, new_l = new / 'fl.py', new / 'axonloop.py'
    if not old_l.is_file() or new_l.is_file():
        return {'moved': False, 'rewritten': []}
    from axonloop.paths import ENGINE
    shutil.copy2(ENGINE / 'launcher/axonloop.py', new_l)
    bak = new / 'backups' / f'launcher-{time.strftime("%Y%m%d-%H%M%S")}'
    done, pre, post = [], {}, {}
    for p in _launcher_targets(root, new):
        try:
            raw = p.read_bytes()
            text = raw.decode('utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        out = LAUNCHER_PAT.sub('axonloop.py', text)
        pre[p.relative_to(root).as_posix()] = _sha(raw)
        if out != text:
            b = bak / p.relative_to(root)
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(raw)
            p.write_bytes(out.encode('utf-8'))
            done.append(p.relative_to(root).as_posix())
        post[p.relative_to(root).as_posix()] = _sha(p.read_bytes())
    old_l.write_text(LAUNCHER_SHIM, encoding='utf-8')
    rec = new / 'installed.json'
    try:
        j = json.loads(rec.read_text(encoding='utf-8'))
        files = j.get('files') or {}
        for k, h in list(files.items()):
            if k in pre and pre[k] == h:
                files[k] = post[k]  # an untouched file stays "unedited"; an edited one stays edited
        files['.axonloop/axonloop.py'] = _sha(new_l.read_bytes())
        files['.axonloop/fl.py'] = _sha(old_l.read_bytes())
        j['files'] = files
        rec.write_text(json.dumps(j, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError):
        pass
    return {'moved': True, 'root': str(root), 'rewritten': done, 'backup': str(bak) if done else None}


def migrate_home(new_home, old_home=None):
    """`~/.forgeloop` -> `~/.axonloop`. Old engines (package `forgeloop`) are dropped; `setup` installs the new one."""
    old = Path(old_home or os.environ.get('FORGELOOP_HOME') or Path.home() / '.forgeloop')
    new_home = Path(new_home)
    if not old.is_dir() or old.resolve() == new_home.resolve():
        return {'moved': False}
    moved = not new_home.exists()
    if moved:
        _move(old, new_home)
    eng = new_home / 'engines'
    if eng.is_dir():
        for d in eng.iterdir():
            if d.is_dir() and (d / 'forgeloop/cli.py').is_file() and not (d / 'axonloop/cli.py').is_file():
                shutil.rmtree(d, ignore_errors=True)
    cur = eng / 'current.txt'
    if cur.is_file() and not (eng / cur.read_text(encoding='utf-8').strip() / 'axonloop/cli.py').is_file():
        cur.unlink()
    for n in ('forgeloop.py', 'forgeloop.cmd', 'forgeloop'):
        try:
            (new_home / 'bin' / n).unlink()
        except OSError:
            pass
    return {'moved': moved, 'from': str(old), 'to': str(new_home)}


def write_legacy_stub(new_home):
    """Leave the hand-over engine and `forgeloop` shims so old launchers and PATH entries keep working."""
    old = Path(os.environ.get('FORGELOOP_HOME') or Path.home() / '.forgeloop')
    stub = old / 'engines/0.99.0/forgeloop'
    stub.mkdir(parents=True, exist_ok=True)
    (stub / '__init__.py').write_text('', encoding='utf-8')
    (stub / 'cli.py').write_text(LEGACY_STUB, encoding='utf-8')
    (old / 'engines/current.txt').write_text('0.99.0\n', encoding='utf-8')
    return stub
