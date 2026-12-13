"""Recommend what to do next on the owner's behalf: dependency clearance and unblockers first, reviews last.

  recommend [--apply]     list recommendations with the exact command; --apply runs the safe ones
                          (answer a question with its recommended option, unblock a cleared task, recover a stale lease,
                          send a failed review back for rework)

Autonomous projects run this every runner cycle. Audit a project from scratch with the axonloop-audit skill and the
recommender agent.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from project import read


def main():
    import recommender, runner
    s = read()
    recs = recommender.recommend(s, runner_alive=runner.alive(runner._read().get('supervisor_pid')))
    out = {'recommendations': recs, 'count': len(recs)}
    if '--apply' in sys.argv[1:]:
        out.update(recommender.apply(recs))
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
