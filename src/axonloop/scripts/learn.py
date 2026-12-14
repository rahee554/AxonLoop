"""Lessons learned: short, deduplicated entries with a required category, confidence and expiry, fed to agents at claim time.

axonloop.py learn add "text" --category errors [--tags rust,build] [--kind worked|failed|convention] [--task ID] [--confidence 0.7] [--days 90]
axonloop.py learn list [--category C] [--tags a,b] [--limit 5]     top-N relevant, highest confidence first (cheap: for claim time)
axonloop.py learn summary [--refresh]                              per-category counts, 1-3 summary lines and trend (cached)
axonloop.py learn distill [--category C] [--min 2]                 repeated lessons per category: candidates for skill/agent/AGENTS.md upgrades
axonloop.py learn prune [--apply]                                  expired or low-confidence entries
axonloop.py learn confirm ID | refute ID | delete ID

Categories: workflow, owner-style, project, structure, errors, testing, performance, tooling.
"""
import argparse, json, sys
from axonloop.core import lessons as L


def main(argv=None):
    ap = argparse.ArgumentParser(prog='axonloop.py learn')
    ap.add_argument('cmd', choices=['add', 'list', 'summary', 'distill', 'prune', 'confirm', 'refute', 'delete'])
    ap.add_argument('arg', nargs='?')
    ap.add_argument('--category', choices=list(L.CATEGORIES)); ap.add_argument('--tags', default='')
    ap.add_argument('--kind', choices=L.KINDS, default='convention')
    ap.add_argument('--task'); ap.add_argument('--confidence', type=float, default=0.6)
    ap.add_argument('--days', type=int, default=90); ap.add_argument('--limit', type=int, default=5)
    ap.add_argument('--min', type=int, default=2); ap.add_argument('--apply', action='store_true'); ap.add_argument('--refresh', action='store_true')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'add':
            out = L.add(a.arg, a.category, a.tags, a.kind, a.task, a.confidence, a.days)
        elif a.cmd == 'list':
            out = L.listing(a.tags, a.category, a.limit)
        elif a.cmd == 'summary':
            out = L.summary(a.refresh)
        elif a.cmd == 'distill':
            out = L.distill(a.min, a.category)
        elif a.cmd == 'prune':
            out = L.prune(a.apply)
        elif a.cmd == 'delete':
            out = L.delete(a.arg)
        else:
            out = L.adjust(a.arg, 0.15 if a.cmd == 'confirm' else -0.3)
    except ValueError as exc:
        sys.exit(str(exc))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
