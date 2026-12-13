"""Languages, tools, dependencies, their source repositories, issues to contribute to, and similar projects.

  ecosystem                      show the last scan and research (nothing is fetched)
  ecosystem scan [--offline]     detect languages, toolchains and dependencies; find each dependency's repository and open
                                 'good first issue' / 'help wanted' issues (and whether a PR exists, with GITHUB_TOKEN)
  ecosystem research [--top N]   search GitHub for the closest projects, rank them (stars, freshness, fit), read their
                                 READMEs and list features they share that this project does not describe
  ecosystem search TEXT          is there already an issue or PR about TEXT in a dependency repository?
  ecosystem adjust [--apply]     permission rules that make the detected toolchains usable without prompts
  ecosystem footprint            what AxonLoop leaves in this project folder

Only public package names and scope keywords are sent to crates.io, npm, PyPI, Packagist and GitHub search. The one cache
file is .axonloop/runtime/ecosystem.json (ignored by git, under 60 KB). Nothing is written to the project folder.
"""
import json, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from axonloop.paths import ROOT, cli_argv, cli_env
import ecolib as eco


def _scope():
    try:
        r = subprocess.run(cli_argv('answer', 'summary'), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=60)
        return (json.loads(r.stdout[r.stdout.index('{'):]).get('project') or {}).get('scope', '')
    except (ValueError, OSError, subprocess.SubprocessError):
        return ''


def _own_repo():
    try:
        u = subprocess.run(['git', 'remote', 'get-url', 'origin'], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        return eco._github(u)
    except (OSError, subprocess.SubprocessError):
        return None


def main():
    a = sys.argv[1:]
    cmd = a[0] if a else 'show'
    if cmd == 'show':
        print(json.dumps({'scan': eco.last(ROOT), 'research': eco.last_research(ROOT)}, indent=2))
    elif cmd == 'scan':
        print(json.dumps(eco.scan(ROOT, network='--offline' not in a), indent=2))
    elif cmd == 'research':
        top = int(a[a.index('--top') + 1]) if '--top' in a and a.index('--top') + 1 < len(a) else 10
        det = eco.last(ROOT) or eco.detect(ROOT)
        lang = (det.get('languages') or [{}])[0].get('name')
        scope = _scope()
        if not scope:
            sys.exit('No project scope found. Set it with `fl.py project profile` first; research searches by the words in it.')
        print(json.dumps(eco.research(ROOT, scope, lang, _own_repo(), top=max(3, min(top, 20))), indent=2))
    elif cmd == 'search':
        text = ' '.join(a[1:]).strip()
        if not text:
            sys.exit('ecosystem search needs the text to look for, e.g. ecosystem search "mailer per tenant"')
        repos = (eco.last(ROOT) or eco.scan(ROOT)).get('dependencies', [])
        hits, errors = eco.search(repos, text)
        print(json.dumps({'query': text, 'found': bool(hits), 'hits': hits, 'errors': errors[:3],
                          'note': '' if hits else 'No matching issue or PR in the dependency repositories: it is safe to open one.'}, indent=2))
    elif cmd == 'adjust':
        det = eco.detect(ROOT)
        rules = eco.permission_rules(det)
        if '--apply' in a:
            import perms
            perms.add_rules(ROOT, 'allow', rules)
            r = subprocess.run(cli_argv('configure', '--apply'), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=180)
            if r.returncode:
                sys.exit((r.stderr or r.stdout).strip()[-500:])
        print(json.dumps({'languages': det['languages'], 'tools': det['tools'], 'rules': rules, 'applied': '--apply' in a}, indent=2))
    elif cmd == 'footprint':
        print(json.dumps(eco.footprint(ROOT), indent=2))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
