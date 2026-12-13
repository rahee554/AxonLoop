"""One-click mode change for this project (settings are rewritten and read back).

  mode                       show the mode and what .claude/settings.json really says
  mode autonomous            full autonomy: every permission granted, no prompts, questions take their recommended option
  mode standard              prompts back (agents ask before risky actions)

Start a new Claude Code session afterwards: a running session keeps the permissions it started with.
"""
import json, subprocess, sys
from pathlib import Path
from axonloop.paths import ROOT, cli_argv, cli_env


def show():
    try:
        env = json.loads((ROOT / '.axonloop/config/environment.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        env = {}
    try:
        cfg = json.loads((ROOT / '.claude/settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        cfg = {}
    return {'mode': env.get('mode'), 'bypass_permissions': bool((env.get('runner') or {}).get('bypass_permissions')),
            'settings_default_mode': (cfg.get('permissions') or {}).get('defaultMode')}


def main():
    a = sys.argv[1:]
    if a and a[0] in ('autonomous', 'standard'):
        args = ['configure', '--full', '--apply'] if a[0] == 'autonomous' else ['configure', '--mode', 'standard', '--bypass', 'off', '--apply']
        r = subprocess.run(cli_argv(*args), cwd=ROOT, env=cli_env(), capture_output=True, text=True)
        if r.returncode:
            sys.exit((r.stderr or r.stdout).strip()[-400:])
    elif a:
        sys.exit(__doc__)
    out = show()
    if a and out['mode'] != a[0]:
        sys.exit(f'The mode was not saved: {out}')
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
