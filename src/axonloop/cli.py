"""AxonLoop command line: `python .axonloop/axonloop.py <command>` in a project, `python -m axonloop <command>` anywhere.

Each command runs the engine script of the same name with the given arguments, against the project found by
axonloop.paths (AXONLOOP_PROJECT, CLAUDE_PROJECT_DIR, or the nearest folder holding .axonloop/).
"""
import os, runpy, shutil, subprocess, sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
S = 'scripts/'
COMMANDS = {
    'project': S + 'project.py', 'answer': S + 'answer.py', 'quality': S + 'quality.py', 'findings': S + 'findings.py',
    'autonomy': S + 'autonomy.py', 'configure': S + 'configure.py', 'doctor': S + 'doctor.py', 'runner': S + 'runner.py',
    'update': S + 'update.py', 'dashboard': S + 'dashboard.py', 'hub': S + 'dashboard.py', 'projects': S + 'projects.py',
    'agents': S + 'agents.py', 'environment': S + 'environment.py', 'maintenance': S + 'maintenance.py',
    'clean-stray': S + 'clean_stray.py', 'install': S + 'install.py', 'migrate': S + 'migrate.py', 'browser': S + 'browser.py',
    'import-markdown-tasks': S + 'import_markdown_tasks.py', 'analyze-project': S + 'analyze_project.py',
    'analyze-resources': S + 'analyze_resources.py', 'clean-logs': S + 'clean_logs.py', 'learn': S + 'learn.py', 'mcp': S + 'mcp_server.py',
    'fileops': S + 'fileops.py', 'envfile': S + 'envfile.py', 'manifest': S + 'manifest.py', 'commands': S + 'commands.py', 'recommend': S + 'recommend.py', 'mode': S + 'mode.py', 'perms': S + 'perms.py', 'ecosystem': S + 'ecosystem.py', 'setup-agent': S + 'setup_agent.py', 'learning': 'core/learning.py', 'project-setup': S + 'project_setup.py', 'autopilot': S + 'autopilot.py', 'setup': S + 'engine.py', 'vendor': S + 'engine.py', 'version': S + 'engine.py',
}
ENGINE_CMDS = {'setup', 'vendor', 'version'}
ALIASES = {'status': ('answer', ['summary']), 'task': ('project', []), 'test': ('quality', []), 'clean': ('maintenance', []),
           'backup': ('quality', ['snapshot']), 'restore': ('migrate', ['restore']), 'agent': ('agents', [])}
HOOKS = {'lifecycle': 'integrations/claude/hooks/lifecycle.py', 'bash-guard': 'integrations/claude/hooks/bash_guard.py'}
PROJECT_CMDS = {'project', 'answer', 'quality', 'findings', 'autonomy', 'configure', 'doctor', 'runner', 'agents', 'environment', 'maintenance',
                'clean-stray', 'browser', 'import-markdown-tasks', 'analyze-project', 'analyze-resources', 'clean-logs',
                'project-setup', 'autopilot', 'fileops', 'envfile', 'manifest', 'commands', 'recommend', 'mode', 'perms', 'ecosystem', 'migrate'}
# (label, argv, needs a project). argv None = a sub-prompt handled in _menu_action.
MENU = [
    ('Dashboard (hub for every project)', ['dashboard'], True),
    ('Claude Code in this project', ['claude'], True),
    ('Start: Claude Code and the dashboard', ['start'], True),
    ('Status: what is done, running, blocked', ['status'], True),
    ('Recommend: what to do next, dependencies and unblockers first', ['recommend'], True),
    ('Recommend and apply the safe ones', ['recommend', '--apply'], True),
    ('Mode: autonomous (no prompts) or standard', None, True),
    ('Runner: start / stop / status', None, True),
    ('Set up this project with an AI agent (full autonomy)', ['setup-agent'], True),
    ('Permissions: show, edit rules, force settings', ['perms'], True),
    ('Ecosystem: languages, tools, dependency repos, issues to help with', ['ecosystem', 'scan'], True),
    ('Research: similar projects, ranked, with feature ideas', ['ecosystem', 'research'], True),
    ('Doctor: check this install', ['doctor'], True),
    ('Configure: write .claude/settings.json from the policy', ['configure', '--apply'], True),
    ('Clean: housekeeping (stray files and old logs, per the maintenance policy)', ['maintenance'], True),
    ('Clean stray files: preview only', ['clean-stray'], True),
    ('Clean stray files: delete', ['clean-stray', '--delete'], True),
    ('Update this project to the newest engine', ['update', 'apply'], True),
    ('Projects on this machine', ['projects'], False),
    ('Engine version and install info', ['version'], False),
]


def _run_file(path, argv):
    """Run an engine script as __main__ with argv; returns its exit code."""
    old = sys.argv
    sys.argv = [str(path), *argv]
    try:
        runpy.run_path(str(path), run_name='__main__')
        return 0
    except SystemExit as exc:
        c = exc.code
        if c is None:
            return 0
        if isinstance(c, int):
            return c
        print(c, file=sys.stderr)
        return 1
    finally:
        sys.argv = old


def _claude(cmd, args):
    from axonloop import paths
    exe = shutil.which('claude')
    if not exe:
        print('Claude Code not found. Install/sign in using official Claude Code instructions.', file=sys.stderr); return 1
    if '--isolated-dev' in args:
        import json
        policy = json.loads((paths.P / 'config/environment.json').read_text())
        if policy.get('mode') != 'dev':
            print('First configure explicit isolated dev mode.', file=sys.stderr); return 2
        args = [a for a in args if a != '--isolated-dev'] + ['--permission-mode', 'bypassPermissions']
    if cmd == 'start':
        subprocess.Popen([*paths.boot_argv(), 'dashboard'], cwd=paths.ROOT, env=paths.cli_env())
    return subprocess.call([exe, *args], cwd=paths.ROOT)


def _in_project():
    from axonloop import paths
    return (paths.P / 'config/environment.json').is_file()


def _registered():
    import json
    from axonloop import paths
    try:
        d = json.loads((paths.home() / 'projects.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    roots = d if isinstance(d, list) else list(d)
    return [str(r) for r in roots if Path(str(r)).is_dir()]


def _no_project_message():
    reg = _registered()
    return (f'Not inside an AxonLoop project: {Path.cwd()}\nOpen a terminal in a project folder, or pick one from the menu (run `axonloop`).\n'
            'New project: `axonloop install . --apply` or `axonloop setup-agent .`' + ('\nRegistered: ' + '; '.join(reg[:8]) if reg else ''))


def _pick_project():
    reg = _registered()
    if not reg:
        print('No registered projects. In a project folder run `axonloop install . --apply`, or `axonloop setup-agent PATH`.'); return None
    for i, r in enumerate(reg, 1):
        print(f'  {i}. {Path(r).name}  ({r})')
    try:
        n = int(input('Project number (0 = cancel): '))
    except (ValueError, EOFError):
        return None
    return reg[n - 1] if 1 <= n <= len(reg) else None


def _sub(root, argv):
    """Run a command in a project (or anywhere) in a fresh interpreter with that project selected."""
    from axonloop import paths
    env = {**os.environ}
    if root:
        env['AXONLOOP_PROJECT'] = str(root)
    else:
        env.pop('AXONLOOP_PROJECT', None)
    return subprocess.call([*paths.boot_argv(), *argv], cwd=root or None, env=env)


def _menu():
    from axonloop import paths
    cur = str(paths.ROOT) if _in_project() else None
    while True:
        print('\n' + help_text().splitlines()[0] + ('   project: ' + Path(cur).name + '  (' + cur + ')' if cur else '   (no project here: pick one with p)'))
        for i, (label, _, _) in enumerate(MENU, 1):
            print(f'{i:>2}. {label}')
        print(' p. Pick another project\n 0. Exit')
        try:
            raw = input('Select: ').strip().lower()
        except EOFError:
            return 0
        if raw in ('0', 'q', 'exit'):
            return 0
        if raw == 'p':
            cur = _pick_project() or cur
            continue
        if not raw.isdigit() or not 1 <= int(raw) <= len(MENU):
            print('Choose a number from the list.'); continue
        label, argv, needs = MENU[int(raw) - 1]
        if needs and not cur:
            cur = _pick_project()
            if not cur:
                continue
        if argv is None:
            argv = _prompt_argv(label)
            if not argv:
                continue
        if argv[0] == 'setup-agent':
            argv = argv + [cur]
        _sub(cur if needs else None, argv)


def _prompt_argv(label):
    if label.startswith('Mode'):
        v = input('Mode (autonomous / standard, empty = show): ').strip().lower()
        return ['mode'] + ([v] if v in ('autonomous', 'standard') else [])
    v = input('Runner (start / stop / status): ').strip().lower()
    return ['runner', v] if v in ('start', 'stop', 'status') else None


def help_text():
    return ('AxonLoop ' + (ENGINE / 'VERSION').read_text().strip() + '\nCommands: ' + ', '.join(sorted(COMMANDS)) +
            '\nAliases: ' + ', '.join(sorted(ALIASES)) + ', start, claude\nHooks: hook lifecycle | hook bash-guard')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        if not sys.stdin.isatty():
            print(help_text()); return 0
        return _menu()
    cmd, args = argv[0], argv[1:]
    if cmd in ('-h', '--help', 'help'):
        print(help_text()); return 0
    if cmd == 'hook':  # runs on every tool call: dispatch at once, before the migration front doors
        if not args or args[0] not in HOOKS:
            print('Usage: hook lifecycle|bash-guard', file=sys.stderr); return 2
        d = os.environ.get('CLAUDE_PROJECT_DIR') or os.environ.get('AXONLOOP_PROJECT') or os.getcwd()
        if os.path.isdir(os.path.join(d, '.forgeloop')) and not os.path.exists(os.path.join(d, '.axonloop')):
            return 0  # an unmigrated project: hooks never block, the next real command migrates it
        return _run_file(ENGINE / HOOKS[args[0]], args[1:])
    moved = _legacy_front_door(argv)
    if moved is not None:
        return moved
    _launcher_front_door(argv)
    if cmd in ('--version', '-V'):
        cmd = 'version'
    if cmd in ('claude', 'start'):
        return _claude(cmd, args)
    if cmd in ALIASES:
        cmd, pre = ALIASES[cmd]; args = pre + args
    if cmd not in COMMANDS:
        print('Unknown command: ' + cmd + '\n' + help_text(), file=sys.stderr); return 2
    if cmd in PROJECT_CMDS and not _in_project():
        print(_no_project_message(), file=sys.stderr); return 2
    if cmd in ENGINE_CMDS:
        args = [cmd, *args]
    return _run_file(ENGINE / COMMANDS[cmd], args)


def _launcher_front_door(argv):
    """0.7.23: a project that still has `.axonloop/fl.py` gets `axonloop.py` (and `fl.py` becomes a shim) on its first command."""
    if argv[:1] in (['setup'], ['version'], ['vendor'], ['help'], ['hook']) or os.environ.get('AXONLOOP_NO_MIGRATE'):
        return
    from axonloop import paths
    d = paths.ROOT / '.axonloop'
    if not (d / 'fl.py').is_file() or (d / 'axonloop.py').is_file():
        return
    try:
        from axonloop.core import legacy_name
        r = legacy_name.adopt_launcher(paths.ROOT)
    except OSError as e:
        print(f'AxonLoop: could not rename the launcher ({e}); fl.py keeps working.', file=sys.stderr)
        return
    if r.get('moved'):
        print(f"AxonLoop: the launcher is now .axonloop/axonloop.py ({len(r.get('rewritten', []))} text files updated, originals in {r.get('backup')}); fl.py stays as a shim.", file=sys.stderr)


def _legacy_front_door(argv):
    """A project that still has `.axonloop/` is moved to `.axonloop/` by the first command, then the command runs again there."""
    if argv[:1] in (['setup'], ['version'], ['vendor'], ['help']) or os.environ.get('AXONLOOP_NO_MIGRATE'):
        return None
    from axonloop.core import legacy_name
    root = legacy_name.legacy_root()
    if root is None:
        return None
    if argv[:1] == ['hook']:
        return 0  # hooks never block; the next command migrates
    try:
        r = legacy_name.migrate_project(root)
    except RuntimeError as e:
        print(str(e), file=sys.stderr); return 3
    print(f"AxonLoop: moved {root} from .forgeloop to .axonloop ({len(r.get('rewritten', []))} text files updated, originals in {r.get('backup')}).", file=sys.stderr)
    from axonloop.paths import boot_argv
    env = {**os.environ, 'AXONLOOP_PROJECT': str(root)}
    subprocess.run([*boot_argv(), 'configure', '--apply'], cwd=root, env=env, capture_output=True)
    return subprocess.call([*boot_argv(), *argv], cwd=root, env=env)


if __name__ == '__main__':
    sys.exit(main())
