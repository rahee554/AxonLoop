"""Report agent lifecycle from any AI runtime (Codex, Cursor, Gemini, Aider, scripts...).

Claude Code reports automatically through hooks. Other runtimes call this CLI so the
dashboard shows their sessions and agents next to Claude's. Metadata only: no prompts.

  python .axonloop/fl.py agents session-start --runtime codex --session S1
  python .axonloop/fl.py agents start --runtime codex --session S1 --agent A1 --type backend-engineer
  python .axonloop/fl.py agents beat  --runtime codex --session S1 --agent A1 --tool edit
  python .axonloop/fl.py agents stop  --runtime codex --session S1 --agent A1
  python .axonloop/fl.py agents session-end --runtime codex --session S1
"""
import argparse, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from agent_manager import record

KINDS = {'session-start': 'SessionStart', 'session-end': 'SessionEnd', 'start': 'SubagentStart', 'stop': 'SubagentStop', 'beat': 'Heartbeat'}
SAFE = re.compile(r'^[A-Za-z0-9._-]{1,100}$')


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('action', choices=KINDS)
    p.add_argument('--runtime', required=True, help='codex, cursor, gemini, aider, claude, ...')
    p.add_argument('--session', required=True)
    p.add_argument('--agent', default='')
    p.add_argument('--type', default='')
    p.add_argument('--tool', default='')
    a = p.parse_args()
    for name in ('runtime', 'session', 'agent', 'type', 'tool'):
        value = getattr(a, name)
        if value and not SAFE.match(value):
            p.error(f'--{name} may contain only letters, digits, dot, dash and underscore')
    if a.action in ('start', 'stop', 'beat') and not a.agent:
        p.error('--agent is required for ' + a.action)
    record({'session_id': f'{a.runtime.lower()}:{a.session}', 'agent_id': a.agent, 'agent_type': a.type,
            'tool_name': a.tool, 'hook_event_name': KINDS[a.action]})
    print('recorded ' + a.action)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
