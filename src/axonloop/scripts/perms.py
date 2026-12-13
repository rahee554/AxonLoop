"""Edit this project's Claude permissions from the command line (owner only; agents are denied this command).

  perms                          show every settings layer, your extra rules and any conflicts
  perms allow RULE [RULE ...]    always allow, e.g. 'Bash(cargo *)'
  perms ask RULE [RULE ...]      always ask
  perms deny RULE [RULE ...]     always refuse
  perms remove RULE [RULE ...]   drop a rule from every list, even one AxonLoop generated
  perms default-mode MODE        default | acceptEdits | plan | bypassPermissions
  perms preset NAME              locked (prompts) | standard | autonomous (full rights, no prompts) | bypass (alias)
  perms force                    rewrite .claude/settings.json (and settings.local.json) now, whatever the file's state
  perms reset                    forget your extra rules

Every change regenerates .claude/settings.json and reads it back. A file the system refuses to write is unlocked
(read-only attribute, ACL, in-place write, move aside) because the project owner has the right to change it.
Start a new Claude Code session afterwards: a running session keeps the permissions it started with.
"""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from axonloop.paths import ROOT, cli_argv, cli_env
import perms


def _configure(*args):
    r = subprocess.run(cli_argv('configure', '--apply', *args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=180)
    if r.returncode:
        sys.exit((r.stderr or r.stdout).strip()[-600:] or 'configure failed')


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('show', 'status'):
        print(json.dumps(perms.show(ROOT), indent=2)); return
    cmd, rest = a[0], a[1:]
    if cmd in ('allow', 'ask', 'deny'):
        if not rest:
            sys.exit(f'perms {cmd} needs at least one rule, e.g. "Bash(cargo *)"')
        perms.add_rules(ROOT, cmd, rest); _configure()
    elif cmd == 'remove':
        if not rest:
            sys.exit('perms remove needs at least one rule')
        perms.remove_rules(ROOT, rest); _configure()
    elif cmd == 'default-mode':
        if not rest or rest[0] not in perms.MODES:
            sys.exit('default-mode is one of: ' + ', '.join(perms.MODES))
        perms.set_default_mode(ROOT, rest[0]); _configure()
    elif cmd == 'preset':
        name = (rest or [''])[0]
        if name in ('autonomous', 'bypass', 'full'):
            perms.set_default_mode(ROOT, None); _configure('--full')
        elif name in ('standard', 'locked'):
            perms.set_default_mode(ROOT, None); _configure('--mode', 'standard', '--bypass', 'off')
        else:
            sys.exit('preset is one of: locked, standard, autonomous, bypass')
    elif cmd == 'force':
        _configure()
    elif cmd == 'reset':
        perms.reset_extras(ROOT); _configure()
    else:
        sys.exit(__doc__)
    out = perms.show(ROOT)
    out['applied'] = True
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
