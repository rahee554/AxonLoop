"""Autopilot: automatic decisions (auto-recommended or a supervisor agent), auto-unblock and auto-continue.

  autopilot [status]        settings, the last run and the questions waiting for the supervisor
  autopilot run             one pass now: decide due questions, unblock cleared tasks, continue the runner if enabled
  autopilot questions       open questions with their options and context
  autopilot brief           what the decision-supervisor reads: the project's intent, principles, the open questions and earlier decisions on each
  autopilot set [--decisions manual|auto|supervisor] [--auto-after MIN] [--supervisor-timeout MIN]
                [--auto-unblock on|off] [--auto-continue on|off]

Skill: project-decide. Agent: decision-supervisor.
"""
import argparse, json, sys
from axonloop.core import autopilot


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', nargs='?', default='status', choices=['status', 'run', 'set', 'questions', 'brief'])
    ap.add_argument('--decisions', choices=autopilot.MODES); ap.add_argument('--auto-after', type=int); ap.add_argument('--supervisor-timeout', type=int)
    ap.add_argument('--auto-unblock', choices=['on', 'off']); ap.add_argument('--auto-continue', choices=['on', 'off'])
    a = ap.parse_args()
    try:
        if a.cmd == 'set':
            d = {k: v for k, v in (('mode', a.decisions), ('auto_after_minutes', a.auto_after), ('supervisor_timeout_minutes', a.supervisor_timeout)) if v is not None}
            b = {k: v == 'on' for k, v in (('auto_unblock', a.auto_unblock), ('auto_continue', a.auto_continue)) if v is not None}
            out = {'settings': autopilot.save({'decisions': d, 'blockers': b})}
        elif a.cmd == 'run':
            out = autopilot.run('manual')
        elif a.cmd == 'questions':
            from axonloop.core.task_manager import read
            out = [{k: q.get(k) for k in ('id', 'question', 'options', 'recommended', 'context', 'tasks', 'asked_at')}
                   for q in read().get('questions', {}).values() if q.get('status') == 'open']
        elif a.cmd == 'brief':
            out = autopilot.brief()
        else:
            out = {'settings': autopilot.settings(), 'last_run': autopilot.last(),
                   'supervisor_pending': [q['id'] for q in autopilot.pending_for_supervisor()]}
    except ValueError as exc:
        print(str(exc), file=sys.stderr); return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
