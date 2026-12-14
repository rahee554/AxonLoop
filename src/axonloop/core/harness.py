"""Which files AxonLoop manages in a project, and the install record used for safe updates.

.axonloop/source.json     where this install came from: engine path, source repo, git remote, version, dates
.axonloop/installed.json  sha256 of every managed file as installed; a file whose hash differs was edited by the project
"""
import hashlib, json, subprocess, time
from pathlib import Path

# Project-owned: never overwritten by an update.
PROJECT_OWNED = {'.axonloop/config/environment.json', '.claude/settings.json', '.claude/settings.local.json',
                 '.claude/settings.backup.json', 'AGENTS.md', '.axonloop/source.json', '.axonloop/installed.json', '.axonloop/VERSION'}
# Engine code a 0.5 project carried inside .axonloop/; 0.6 projects keep only data there.
LEGACY_DIRS = ('core', 'scripts', 'dashboard', 'integrations', 'templates', 'tests', 'library')
LEGACY_FILES = ('manifest.json', 'README.md', 'CHANGELOG.md')
# Agents renamed in 0.6.4 (role names; the model lives in the frontmatter): old name -> new name.
RENAMED_AGENTS = {'worker-haiku-low': 'implementer-quick', 'worker-haiku-medium': 'implementer-quick', 'worker-sonnet-low': 'implementer-quick',
                  'worker-haiku-high': 'implementer', 'worker-sonnet-medium': 'implementer',
                  'worker-sonnet-high': 'implementer-deep', 'worker-opus-low': 'implementer-deep', 'worker-opus-medium': 'implementer-deep'}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def version(root):
    """Version pinned by a project, or of a source folder (repo or engine)."""
    for rel in ('.axonloop/VERSION', 'src/axonloop/VERSION', 'VERSION'):
        try:
            return (Path(root) / rel).read_text(encoding='utf-8').strip()
        except OSError:
            pass
    return ''


def vtuple(v):
    try:
        return tuple(int(x) for x in str(v).lstrip('v').split('.')[:3])
    except ValueError:
        return (0,)


def assets(engine, agents=None, skills=None, source_repo=False):
    """{project-relative path: engine source file} for every file AxonLoop manages in a project.
    agents/skills: names to include (None = all). source_repo: the AxonLoop repo itself, which keeps its own
    maintainer AGENTS.md, .claude/ and dev launcher, so only the .axonloop/ side is managed there."""
    engine = Path(engine); out = {}
    out['.axonloop/axonloop.py'] = engine / 'launcher/axonloop.py'
    out['.axonloop/.gitignore'] = engine / 'templates/axonloop.gitignore'
    for f in sorted((engine / 'docs/protocols').glob('*.md')):
        out['.axonloop/docs/protocols/' + f.name] = f
    for n in ('profile.json', 'tasks.json', 'test.json', 'browser.json'):  # input examples agents copy from
        out['.axonloop/docs/templates/' + n] = engine / 'templates' / n
    if source_repo:
        return out
    out['axonloop.cmd'] = engine / 'launcher/axonloop.cmd'
    out['AGENTS.md'] = engine / 'catalog/AGENTS.md'
    out['.claude/CLAUDE.md'] = engine / 'catalog/CLAUDE.md'
    for f in sorted((engine / 'catalog/agents').glob('*.md')):
        if agents is None or f.stem in agents:
            out['.claude/agents/' + f.name] = f
    for f in sorted((engine / 'catalog/library/agents').glob('*.md')):  # stack specialists (rust-engineer, ...), by tag only
        if agents is not None and f.stem in agents:
            out['.claude/agents/' + f.name] = f
    for d in sorted(x for x in (engine / 'catalog/skills').iterdir() if x.is_dir()):
        if skills is not None and d.name not in skills:
            continue
        for f in sorted(d.rglob('*')):
            if f.is_file() and '__pycache__' not in f.parts:
                out['.claude/skills/' + d.name + '/' + f.relative_to(d).as_posix()] = f
    return out


def managed(engine, agents=None, skills=None):
    return sorted(assets(engine, agents, skills))


def is_source_repo(root):
    return (Path(root) / 'src/axonloop/cli.py').is_file()


def engine_source(engine):
    """The AxonLoop repo an engine came from: its parent repo when run from source, else what setup recorded."""
    engine = Path(engine)
    if engine.parent.name == 'src' and (engine.parent.parent / 'pyproject.toml').is_file():
        return engine.parent.parent
    info = load_json(engine.parent / 'source.json') or {}
    return Path(info['source']) if info.get('source') else None


def git_remote(src_root):
    try:
        r = subprocess.run(['git', '-C', str(src_root), 'remote', 'get-url', 'origin'], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def record(dest, engine, files):
    """Write source.json and installed.json after an install or update. files: rel paths now matching the engine."""
    dest = Path(dest); engine = Path(engine)
    prev = load_json(dest / '.axonloop/installed.json') or {}
    hashes = {**prev.get('files', {}), **{rel: sha(dest / rel) for rel in files if (dest / rel).is_file()}}
    hashes = {k: v for k, v in hashes.items() if (dest / k).is_file()}
    # Catalog core agents/skills the project does not have were removed on purpose: updates never re-add them.
    cat = load_json(engine / 'templates/catalog.json') or {}
    declined = set(prev.get('declined', []))
    if not is_source_repo(dest):
        declined |= {'agents/' + a for a in cat.get('agents', {}).get('core', []) if not (dest / '.claude/agents' / (a + '.md')).is_file()}
        declined |= {'skills/' + s for s in cat.get('skills', {}).get('core', []) if not (dest / '.claude/skills' / s).is_dir()}
    v = version(engine)
    keep = {k: prev[k] for k in ('setup_gate',) if k in prev}  # the setup gate marker survives updates
    write_json(dest / '.axonloop/installed.json', {'version': v, 'files': hashes, 'declined': sorted(declined), **keep})
    old = load_json(dest / '.axonloop/source.json') or {}
    src = engine_source(engine)
    write_json(dest / '.axonloop/source.json', {'source': str(src.resolve()) if src else old.get('source'), 'engine': str(engine.resolve()),
                                                 'repo': (git_remote(src) if src else None) or old.get('repo'),
                                                 'version': v, 'installed_at': old.get('installed_at') or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                                 'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})


MCP_ENTRY = {'command': 'python', 'args': ['.axonloop/axonloop.py', 'mcp']}


def register_mcp(root):
    """Add the axonloop MCP server to the project's .mcp.json, keeping any other servers.
    Returns 'added', 'updated', 'unchanged' or 'invalid' (an unreadable .mcp.json is left alone)."""
    f = Path(root) / '.mcp.json'
    data = load_json(f) if f.is_file() else {}
    if not isinstance(data, dict) or not isinstance(data.get('mcpServers', {}), dict):
        return 'invalid'
    servers = data.setdefault('mcpServers', {})
    cur = servers.get('axonloop')
    from axonloop.paths import python_cmd
    want = {**MCP_ENTRY, 'command': python_cmd().strip('"')}  # never the Windows Store stub
    if cur == want:
        return 'unchanged'
    servers['axonloop'] = want
    write_json(f, data)
    return 'updated' if cur else 'added'


def load_json(p):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def write_json(p, data):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + '.tmp'); tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8'); tmp.replace(p)
