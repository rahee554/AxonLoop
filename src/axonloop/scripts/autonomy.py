"""Autonomous mode: request, grant and inspect the owner's one-time permission grants.

  autonomy.py request           write .axonloop/project/autonomy-request.md (what the owner must grant)
  autonomy.py grant NAME...     record grants (or --all); the owner's approval, given once
  autonomy.py revoke NAME...    remove grants
  autonomy.py status            show mode, grants and what is still needed
"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from project import ROOT, ENV, load, atomic, read
from autonomy import GRANTS, REQUIRED, granted, request_text
from task_manager import now

REQ = ROOT / '.axonloop/project/autonomy-request.md'


def tags_of(s):
    return {str(x).casefold() for x in s.get('project', {}).get('stack', [])} | {
        t for t in ('rust', 'node', 'python', 'php', 'go', 'deploy') if any(t in str(x).casefold() for x in s.get('project', {}).get('stack', []))}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['request', 'grant', 'revoke', 'status'])
    ap.add_argument('names', nargs='*')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--by', default='owner', help='who granted (recorded with the grant)')
    a = ap.parse_args()
    env = load(ENV)
    if a.cmd in ('grant', 'revoke'):
        names = list(GRANTS) if a.all else a.names
        bad = [n for n in names if n not in GRANTS]
        if bad or not names:
            sys.exit(f'Unknown or missing grant: {bad or "none"}; choose from {", ".join(GRANTS)}')
        g = granted(env)
        g = g | set(names) if a.cmd == 'grant' else g - set(names)
        env['autonomy_grants'] = {'granted': sorted(g), 'by': a.by, 'at': now()}
        atomic(ENV, env)
    text, need = request_text(env, tags_of(read()))
    if a.cmd == 'request':
        REQ.write_text(text, encoding='utf-8')
    g = granted(env)
    print(json.dumps({'mode': env.get('mode'), 'granted': sorted(g), 'missing_required': [n for n in REQUIRED if n not in g],
                      'still_needed': [n for n in need if n not in g], 'request_file': str(REQ.relative_to(ROOT)) if REQ.exists() else None,
                      'next': 'python .axonloop/fl.py configure --mode autonomous --apply' if all(n in g for n in REQUIRED) and env.get('mode') != 'autonomous' else None}, indent=2))


if __name__ == '__main__':
    main()
