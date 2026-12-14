"""Know and update .env files without ever printing a value (agents are denied Read/Edit on .env, so this is how they work with it).

  envfile status [--dir DIR]                 per env folder: missing, empty, placeholder and needs_value keys, git-ignore state (names only)
  envfile list [--file .env]                 every key with set / empty / placeholder (no values)
  envfile sync [--dry-run] [--dir DIR]       create .env from .env.example, or add the keys it lacks (never changes a value; a Laravel
                                             APP_KEY is generated); in autonomous mode this also runs at every session start
  envfile set KEY --generate KIND | --stdin | --from-env NAME | --value V [--if-absent] [--file .env]
                                             KIND: laravel-key, hex32, urlsafe32, uuid. A secret-looking key (TOKEN, SECRET, PASSWORD,
                                             ..._KEY) refuses --value so the secret never lands on a command line
  envfile unset KEY [--file .env]
  envfile need KEY [--default V] [--note TEXT] [--dir DIR]    the code needs a new variable: add it to .env.example and .env (secret: left empty and
                                                              reported as needs_value for the owner)
  envfile example [--file .env] [--out .env.example]          write an example file from an env file with secret values blanked

Files keep their line ending and comments; every change is backed up to .axonloop/backups/envfile/.
"""
import argparse, json, os, sys
from axonloop.paths import ROOT
from axonloop.core import envtools as et, textfiles as tf


def folders(a):
    if getattr(a, 'dir', None):
        return [tf.project_path(a.dir)]
    return et.env_dirs(ROOT) or [ROOT]


def target(a):
    return tf.project_path(getattr(a, 'file', None) or '.env')


def main(argv=None):
    p = argparse.ArgumentParser(prog='envfile', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    for n in ('status', 'sync'):
        s = sub.add_parser(n); s.add_argument('--dir')
        if n == 'sync':
            s.add_argument('--dry-run', action='store_true')
    s = sub.add_parser('list'); s.add_argument('--file', default='.env')
    s = sub.add_parser('set'); s.add_argument('key'); s.add_argument('--file', default='.env'); s.add_argument('--if-absent', action='store_true')
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--value'); g.add_argument('--stdin', action='store_true'); g.add_argument('--generate'); g.add_argument('--from-env')
    s = sub.add_parser('unset'); s.add_argument('key'); s.add_argument('--file', default='.env')
    s = sub.add_parser('need'); s.add_argument('key'); s.add_argument('--default', default=''); s.add_argument('--note', default=''); s.add_argument('--dir')
    s = sub.add_parser('example'); s.add_argument('--file', default='.env'); s.add_argument('--out', default='.env.example')
    a = p.parse_args(argv)
    if a.cmd == 'status':
        rep = [et.status(d, root=ROOT) for d in folders(a)]
        print(et.dumps({'folders': rep, 'needs_value': sorted({k for r in rep for k in r['needs_value']})}))
    elif a.cmd == 'list':
        f = target(a)
        text, _ = tf.read_text(f)
        have = et.values(text)
        print(et.dumps({'file': tf.rel(f), 'keys': {k: ('placeholder' if v and et.PLACEHOLDER.match(v) else 'set' if v else 'empty') for k, v in have.items()}}))
    elif a.cmd == 'sync':
        print(et.dumps([et.sync(d, not a.dry_run) for d in folders(a)]))
    elif a.cmd == 'set':
        if a.value is not None:
            if et.is_secret_key(a.key):
                sys.exit(f'Refused: {a.key} looks like a secret. Use --generate, --stdin or --from-env so the value is not on the command line.')
            val = a.value
        elif a.stdin:
            val = sys.stdin.read().rstrip('\r\n')
        elif a.generate:
            val = et.generate(a.generate)
        else:
            if a.from_env not in os.environ:
                sys.exit(f'Refused: environment variable {a.from_env} is not set.')
            val = os.environ[a.from_env]
        print(json.dumps({'key': a.key, 'file': tf.rel(target(a)), 'action': et.set_key(target(a), a.key, val, a.if_absent)}))
    elif a.cmd == 'unset':
        print(json.dumps({'key': a.key, 'file': tf.rel(target(a)), 'action': et.unset_key(target(a), a.key)}))
    elif a.cmd == 'need':
        d = folders(a)[0]
        res = et.need(d, a.key, a.default, a.note)
        st = et.status(d, root=ROOT)
        print(et.dumps({**res, 'needs_value': st['needs_value'], 'owner_note': f'{a.key} needs a real value from the owner.' if a.key in st['needs_value'] else None}))
    elif a.cmd == 'example':
        src, out = target(a), tf.project_path(a.out)
        if tf.is_secret(out):
            sys.exit(f'Refused: {out.name} is a secret file; the example must not replace it.')
        text, eol = tf.read_text(src)
        tf.write_text(out, et.example_text(text), eol, 'envfile')
        print(json.dumps({'written': tf.rel(out), 'from': tf.rel(src), 'values': 'blanked except harmless defaults'}))


if __name__ == '__main__':
    main()
