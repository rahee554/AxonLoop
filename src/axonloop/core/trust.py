"""Mark a project folder as trusted in Claude Code's own config (the same flag the trust dialog sets).

Only the owner's explicit `install --apply` (or `trust` command) calls this. The global config is backed up first, and
duplicate keys already in the file are kept as they are, so no other project's entry is lost.
Override the config path with AXONLOOP_CLAUDE_CONFIG (used by the tests).
"""
import json, os, shutil, time
from pathlib import Path


class _Obj(list):
    """A JSON object kept as its ordered (key, value) pairs, so duplicate keys survive a round trip."""


def config_path():
    return Path(os.environ.get('AXONLOOP_CLAUDE_CONFIG') or (Path.home() / '.claude.json'))


def _load(text):
    return json.loads(text, object_pairs_hook=_Obj)


def _dump(v, indent=2, level=0):
    pad, inner = ' ' * (indent * (level + 1)), ' ' * (indent * level)
    if isinstance(v, _Obj):
        if not v: return '{}'
        body = [f'{pad}{json.dumps(k)}: {_dump(x, indent, level + 1)}' for k, x in v]
        return '{\n' + ',\n'.join(body) + '\n' + inner + '}'
    if isinstance(v, list):
        if not v: return '[]'
        body = [pad + _dump(x, indent, level + 1) for x in v]
        return '[\n' + ',\n'.join(body) + '\n' + inner + ']'
    return json.dumps(v, ensure_ascii=False)


def _key_for(folder):
    return str(Path(folder).resolve()).replace('\\', '/')


def accept_trust(folder, path=None):
    """Set hasTrustDialogAccepted=true for this folder. Returns a dict describing what happened (never raises on a missing config)."""
    cfg = Path(path) if path else config_path()
    key = _key_for(folder)
    if not cfg.is_file():
        return {'ok': False, 'reason': f'Claude config not found at {cfg}; accept the trust dialog once by running `claude` in the folder'}
    text = cfg.read_text(encoding='utf-8')
    data = _load(text)
    projects = next((x for k, x in data if k == 'projects'), None)
    if projects is None:
        projects = _Obj(); data.append(('projects', projects))
    entry = None
    for k, x in projects:
        if k == key and isinstance(x, _Obj):
            entry = x
    if entry is None:
        entry = _Obj(); projects.append((key, entry))
    if any(k == 'hasTrustDialogAccepted' and v is True for k, v in entry):
        return {'ok': True, 'changed': False, 'key': key, 'config': str(cfg)}
    entry = [(k, v) for k, v in entry if k != 'hasTrustDialogAccepted']
    entry.insert(0, ('hasTrustDialogAccepted', True))
    # rebuild the entry in place: replace the last matching project entry with the new one
    for i, (k, x) in enumerate(projects):
        if k == key: projects[i] = (k, _Obj(entry))
    backup = cfg.with_name(cfg.name + f'.axonloop-backup-{int(time.time())}')
    shutil.copy2(cfg, backup)
    tmp = cfg.with_suffix('.axonloop-tmp')
    try:
        tmp.write_text(_dump(data) + '\n', encoding='utf-8')
        os.replace(tmp, cfg)
    except OSError as exc:
        # Claude Code (or antivirus) can hold the file open on Windows. Report it; never crash the install.
        try: tmp.unlink()
        except OSError: pass
        return {'ok': False, 'reason': f'Could not update {cfg} ({exc.strerror or exc}); close Claude Code and run install again, or accept the trust dialog once by running `claude` in the folder', 'backup': str(backup)}
    return {'ok': True, 'changed': True, 'key': key, 'config': str(cfg), 'backup': str(backup)}
