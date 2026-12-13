"""Project setup gate: the ordered steps a project finishes before any task is claimed or the runner starts.

  project-setup [status]            every step, what is missing, and the exact commands for the next one
  project-setup next                only the next open step
  project-setup record STEP "text"  evidence for a step a machine cannot judge (requirements, research, environment, agents, skills)
  project-setup skip STEP "why"     mark a step not needed here (research, environment, agents, skills); it then passes
  project-setup fix                 create/repair root CLAUDE.md, .mcp.json and the machine registration
  project-setup complete            verify every step and open the gate (exit 1 while a step is open)
  project-setup init [--restart]    start the gate for a project that has none; a project already in progress is
                                    grandfathered (not blocked; run skill axonloop-audit). --restart reopens every step

Steps run in order. Only research, environment, agents and skills may be skipped, with a reason. Skill: .claude/skills/project-setup/SKILL.md.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
import setup_gate


def main():
    a = sys.argv[1:] or ['status']
    cmd = a[0]
    try:
        if cmd == 'status':
            out = setup_gate.status()
        elif cmd == 'next':
            out = setup_gate.status()
            out = {'complete': out['complete'], 'done': out['done'], 'total': out['total'], 'next': out['next'], 'rule': out['rule']}
        elif cmd == 'record':
            if len(a) < 3:
                sys.exit('Usage: project-setup record STEP "evidence"')
            out = setup_gate.record(a[1], ' '.join(a[2:]))
        elif cmd == 'skip':
            if len(a) < 3:
                sys.exit('Usage: project-setup skip STEP "why this project does not need it"')
            out = setup_gate.skip(a[1], ' '.join(a[2:]))
        elif cmd == 'fix':
            out = setup_gate.fix()
        elif cmd == 'init':
            setup_gate.init(force='--restart' in a); out = setup_gate.status()
        elif cmd == 'complete':
            out = setup_gate.complete()
            print(json.dumps(out, indent=2))
            return 0 if out['complete'] else 1
        else:
            sys.exit(__doc__)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
