"""The project's commands: what exists, what is needed to run them, how to make them faster, and a runner that fixes what usually stops it.

  commands [list]                     every command found (Laravel, PHP, Rust, Node, Go, Python): id, folder, argv, kind, ready / needs
  commands check                      what is still needed before they run: missing dependencies, .env, stale cache, services down,
                                      tools not on PATH (with the place they were found), disk; each need says auto-fixable or owner
  commands fix [--authorized]         do the auto-fixable needs: sync .env, install dependencies (needs --authorized or the install grant),
                                      clear a stale cache
  commands run NAME [--unit DIR] [--authorized] [--no-fix] [--timeout S] [-- EXTRA ARGS]
                                      run a detected command (never free text). Output goes to .axonloop/logs; on failure the cause is
                                      named, a safe fix is applied and the command retried once (autonomous mode; --fix forces it)
  commands diagnose [FILE]            match a log (file or stdin) against the blocker playbook: cause, fix, owner or not
  commands speed [--apply [ID ...]]   speed-ups for Laravel / PHP / Rust / Node with their risk; --apply runs the safe ones (or the IDs named)
  commands playbook                   the blockers the engine knows and how it handles each

Owner overrides: .axonloop/config/commands.json {"commands": {"test": ["php", "artisan", "test", "--compact"], "app:lint": [...]}}.
install / format / clear-cache change files or run project scripts, so they need --authorized (autonomous mode: the install grant).
"""
import argparse, json, sys
from axonloop.paths import ROOT
from axonloop.core import blockers, projcmds


def out(x):
    print(json.dumps(x, indent=2))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if '--' in argv:
        i = argv.index('--')
        argv, extra = argv[:i], argv[i + 1:]
    p = argparse.ArgumentParser(prog='commands', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd')
    sub.add_parser('list'); sub.add_parser('check'); sub.add_parser('playbook')
    s = sub.add_parser('fix'); s.add_argument('--authorized', action='store_true')
    s = sub.add_parser('run'); s.add_argument('name'); s.add_argument('--unit'); s.add_argument('--authorized', action='store_true')
    s.add_argument('--timeout', type=int); g = s.add_mutually_exclusive_group(); g.add_argument('--fix', dest='fix', action='store_true', default=None); g.add_argument('--no-fix', dest='fix', action='store_false')
    s = sub.add_parser('diagnose'); s.add_argument('file', nargs='?')
    s = sub.add_parser('speed'); s.add_argument('--apply', nargs='*', default=None)
    a = p.parse_args(argv)
    cmd = a.cmd or 'list'
    if cmd == 'list':
        c = projcmds.check(ROOT)
        out({'commands': [{k: r[k] for k in ('id', 'unit', 'argv', 'kind', 'ready', 'needs') if k in r} | ({'note': r['tool_note']} if r.get('tool_note') else {}) for r in c['commands']],
             'needed': len(c['needed']), 'hint': 'axonloop commands check' if c['needed'] else 'axonloop commands run NAME'})
    elif cmd == 'check':
        out(projcmds.check(ROOT))
    elif cmd == 'fix':
        out({'done': projcmds.fix_needed(ROOT, a.authorized), 'still_needed': projcmds.check(ROOT)['needed']})
    elif cmd == 'run':
        r = projcmds.run(ROOT, a.name, a.unit, extra, a.authorized, a.fix, a.timeout)
        out(r)
        return 0 if r.get('ok') else 1
    elif cmd == 'diagnose':
        text = open(a.file, encoding='utf-8', errors='replace').read() if a.file else sys.stdin.read()
        d = blockers.diagnose(text)
        out({'matches': d or [], 'note': None if d else 'no known blocker matched; read the last 30 lines of the log'})
    elif cmd == 'speed':
        if a.apply is not None:
            out({'applied': projcmds.apply_speed(ROOT, a.apply or None)})
        else:
            out({'suggestions': projcmds.speed(ROOT), 'apply': 'axonloop commands speed --apply [ID ...]  (no ID: the safe ones)'})
    elif cmd == 'playbook':
        out([{k: v for k, v in x.items() if k != 'rx'} for x in blockers.PLAYBOOK])
    return 0


if __name__ == '__main__':
    sys.exit(main())
