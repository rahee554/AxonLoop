"""Data and owner actions behind the dashboard's Environment page: .env files, project commands, speed-ups and the blocker playbook.

Names, counts and statuses only. A .env value never reaches the page: `envtools.status` already reports names, and every other
field here comes from `projcmds` / `blockers`, which print no values.
"""
from pathlib import Path

from axonloop.core import blockers, envtools, projcmds

ACTIONS = ('sync', 'fix', 'speed')


def _folder(root, d):
    try:
        return envtools.status(d, root=root)
    except (OSError, SystemExit):  # unreadable, or saved as UTF-16 / another non-UTF-8 encoding
        rel = Path(d).relative_to(root).as_posix()
        return {'file': '.env' if rel == '.' else rel + '/.env', 'error': 'not UTF-8 text: re-save it as UTF-8'}


def _speed(root):
    return [{**{k: v for k, v in s.items() if k != 'apply'}, 'applicable': bool(s['apply'])} for s in projcmds.speed(root)]


def show(root):
    """Everything the page draws, in one read-only call. No command is run; only local files and a few TCP probes are looked at."""
    root = Path(root)
    units = projcmds.units(root)
    check = projcmds.check(root)
    return {
        'stack': sorted({u['kind'] for u in units}),
        'units': [{'dir': u['dir'], 'kind': u['kind']} for u in units],
        'env': [_folder(root, d) for d in envtools.env_dirs(root)],
        'commands': check['commands'],
        'needed': check['needed'],
        'ready': check['ready'],
        'disk_free_gib': check['disk_free_gib'],
        'speed': _speed(root),
        'playbook': [{'id': p['id'], 'cause': p['cause'], 'fix': p['fix'].get('note', ''), 'auto': bool(p.get('auto')),
                      'owner': bool(p.get('owner')), 'kind': p.get('kind', '')} for p in blockers.PLAYBOOK],
    }


def act(root, action, ids=None):
    """Run one owner action, then return `show()` plus what was done.

    sync   make every .env complete from its .env.example (never changes an existing value)
    fix    do every auto-fixable need: sync, install dependencies, clear a stale cache (the owner's click is the authorisation)
    speed  apply the named speed-ups, or the safe ones when none are named
    """
    root = Path(root)
    if action not in ACTIONS:
        raise ValueError('Unknown action')
    done = []
    if action == 'sync':
        for d in envtools.env_dirs(root):
            if (d / '.env.example').is_file():
                try:
                    r = envtools.sync(d, True)
                except (OSError, SystemExit):
                    done.append({'env': ('.env' if d == root else d.relative_to(root).as_posix() + '/.env'), 'error': 'not UTF-8 text'})
                    continue
                if r.get('applied'):
                    done.append({'env': r['file'], 'created': bool(r.get('created')), 'added': r.get('added', []), 'generated': r.get('generated', [])})
    else:
        try:  # the file tools exit instead of raising on a file they refuse (a UTF-16 .env, a missing anchor): answer 400 with the reason
            if action == 'fix':
                done = projcmds.fix_needed(root, authorized=True)
            else:
                done = projcmds.apply_speed(root, [i for i in (ids or []) if isinstance(i, str)][:20] or None)
        except SystemExit as exc:
            msg = exc.code if isinstance(exc.code, str) else 'A file could not be changed'
            raise ValueError(msg.encode('ascii', 'replace').decode()) from None  # the HTTP status line is Latin-1
    return {'action': action, 'done': done, **show(root)}
