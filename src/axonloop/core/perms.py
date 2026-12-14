"""Per-project permission editor: show every settings layer, add or remove rules, force the file to change.

The owner of a project may always change its Claude settings, so a write that the operating system refuses
(read-only attribute, a locked or replaced file, a missing ACL) is retried by clearing the attribute, writing in
place, moving the old file aside, and on Windows granting the current user access. The result is read back, so a
success means the file really says what was asked.

Rules the owner adds are kept in `.axonloop/config/environment.json` (`permissions_extra`) and are applied again
every time `configure` regenerates `.claude/settings.json`; they are never lost on an update or a mode switch.
"""
import json, os, stat, subprocess, tempfile, time
from pathlib import Path

LISTS = ('allow', 'ask', 'deny')
MODES = ('default', 'acceptEdits', 'plan', 'bypassPermissions')
# Rules an agent must never write to itself: the permission editor is for the owner (CLI, dashboard, hub).
SELF_EDIT_DENY = [f'Bash({py} .axonloop/{name} perms *)' for name in ('axonloop.py', 'fl.py') for py in ('python', 'py -3')]


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def extras(env):
    x = env.get('permissions_extra') or {}
    return {'allow': list(x.get('allow', [])), 'ask': list(x.get('ask', [])), 'deny': list(x.get('deny', [])),
            'remove': list(x.get('remove', [])), 'default_mode': x.get('default_mode')}


def apply_extras(perms, env):
    """Merge the owner's rules into a generated permissions block (used by configure)."""
    x = extras(env)
    gone = set(x['remove'])
    for k in LISTS:
        perms[k] = [r for r in perms.get(k, []) if r not in gone]
    for k in LISTS:
        for r in x[k]:
            for other in LISTS:
                if other != k:
                    perms[other] = [q for q in perms.get(other, []) if q != r]
            if r not in perms[k]:
                perms.setdefault(k, []).append(r)
    if x['default_mode'] in MODES:
        perms['defaultMode'] = x['default_mode']
    return perms


def force_write(path, data):
    """Write JSON to `path` whatever it takes; returns the method that worked. Raises OSError when nothing did."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + '\n'

    def replace():
        fd, name = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text); f.flush(); os.fsync(f.fileno())
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def inplace():
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)

    def unlock():
        if path.exists():
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)

    def aside():
        if path.exists():
            os.replace(path, path.with_name(path.name + f'.locked-{int(time.time())}'))
        replace()

    def acl():
        if os.name == 'nt' and path.exists():
            user = os.environ.get('USERNAME', '')
            subprocess.run(['icacls', str(path), '/grant', f'{user}:F'], capture_output=True, timeout=30)
        replace()

    tried = []
    for name, fn in (('replace', replace), ('unlock', lambda: (unlock(), replace())), ('in-place', lambda: (unlock(), inplace())),
                     ('move-aside', aside), ('acl', acl)):
        try:
            fn()
            if _load(path) == data:
                return name
            tried.append(f'{name}: written but read back different')
        except OSError as e:
            tried.append(f'{name}: {e}')
    raise OSError('could not write ' + str(path) + ' (' + '; '.join(tried) + ')')


def _layer(path):
    p = Path(path)
    cfg = _load(p)
    perms = cfg.get('permissions') or {}
    ok = p.exists()
    return {'path': str(p), 'exists': ok, 'writable': (os.access(p, os.W_OK) if ok else os.access(p.parent, os.W_OK)),
            'default_mode': perms.get('defaultMode'), 'allow': perms.get('allow', []), 'ask': perms.get('ask', []),
            'deny': perms.get('deny', [])}


def show(root):
    root = Path(root)
    env = _load(root / '.axonloop/config/environment.json')
    layers = {'project': _layer(root / '.claude/settings.json'), 'local': _layer(root / '.claude/settings.local.json'),
              'user': _layer(Path.home() / '.claude/settings.json')}
    auto = env.get('mode') == 'autonomous'
    want = (layers['project']['default_mode'] or 'default')
    warn = []
    for name in ('local', 'user'):
        L = layers[name]
        if L['exists'] and L['default_mode'] and L['default_mode'] != want:
            warn.append(f"{name} settings set defaultMode {L['default_mode']} and override the project's {want}")
        if auto and L['exists'] and L['ask']:
            warn.append(f"{name} settings still ask for {len(L['ask'])} rule(s); autonomous mode expects none")
    if not layers['project']['writable'] and layers['project']['exists']:
        warn.append('.claude/settings.json is read-only; `perms force` clears that')
    return {'mode': env.get('mode'), 'bypass_permissions': bool((env.get('runner') or {}).get('bypass_permissions')),
            'grants': (env.get('autonomy_grants') or []), 'extra': extras(env), 'layers': layers, 'warnings': warn}


def _save_env(root, mutate):
    p = Path(root) / '.axonloop/config/environment.json'
    env = _load(p)
    x = extras(env)
    mutate(x)
    env['permissions_extra'] = x
    force_write(p, env)
    return env


def add_rules(root, kind, rules):
    def m(x):
        for r in rules:
            for k in LISTS:
                if k != kind and r in x[k]:
                    x[k].remove(r)
            if r in x['remove']:
                x['remove'].remove(r)
            if r not in x[kind]:
                x[kind].append(r)
    return _save_env(root, m)


def remove_rules(root, rules):
    def m(x):
        for r in rules:
            for k in LISTS:
                if r in x[k]:
                    x[k].remove(r)
            if r not in x['remove']:
                x['remove'].append(r)
    return _save_env(root, m)


def set_default_mode(root, mode):
    return _save_env(root, lambda x: x.__setitem__('default_mode', mode))


def reset_extras(root):
    return _save_env(root, lambda x: x.update(allow=[], ask=[], deny=[], remove=[], default_mode=None))


def settle_local(root):
    """A local settings file outranks the project's: make its defaultMode and ask rules agree, never delete the file."""
    root = Path(root)
    proj = _load(root / '.claude/settings.json').get('permissions') or {}
    local_path = root / '.claude/settings.local.json'
    if not local_path.exists():
        return None
    local = _load(local_path)
    lp = local.setdefault('permissions', {})
    changed = False
    if proj.get('defaultMode') and lp.get('defaultMode') not in (None, proj['defaultMode']):
        lp['defaultMode'] = proj['defaultMode']; changed = True
    env = _load(root / '.axonloop/config/environment.json')
    if env.get('mode') == 'autonomous' and lp.get('ask'):
        lp['ask'] = []; changed = True
    return force_write(local_path, local) if changed else 'unchanged'
