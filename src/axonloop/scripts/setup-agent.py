"""Set up a project with a separate full-autonomy Claude Code session.

  setup-agent [DIR] [--model opus|sonnet|haiku] [--audit] [--print-prompt]
  --audit: analyse, fix and upgrade a project that is already set up (clears dependencies and blockers first)

Installs AxonLoop's core into DIR if it is missing (`install --minimal`), then runs `claude -p` there with every permission
(bypassPermissions) and all sub-agents. The agent decides which agents and skills the project needs before copying them,
merges them into the project's own agents, tailors them, builds custom agents and finishes the project-setup steps
(skipping the ones the project does not need). Output streams to the terminal; the full log is kept in the project's
.axonloop/runtime/setup-agent.log.
"""
import argparse, json, os, subprocess, sys
from pathlib import Path
from axonloop.paths import boot_argv, ENGINE
import setup_agent  # core/ is on sys.path when run through the CLI


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dir', nargs='?', default=None); ap.add_argument('--model'); ap.add_argument('--print-prompt', action='store_true'); ap.add_argument('--audit', action='store_true', help='audit and upgrade an already set up project instead of setting it up')
    a = ap.parse_args()
    if a.print_prompt:
        print(setup_agent.AUDIT_PROMPT if a.audit else setup_agent.prompt()); return 0
    root = Path(a.dir or os.environ.get('AXONLOOP_PROJECT') or '.').resolve()
    if not root.is_dir():
        sys.exit(f'Folder not found: {root}')
    env = {**os.environ, 'AXONLOOP_PROJECT': str(root), 'AXONLOOP_MODE': 'autonomous'}
    if not (root / '.axonloop/fl.py').is_file():
        r = subprocess.run([*boot_argv(), 'install', str(root), '--apply', '--minimal'], cwd=root, env=env)
        if r.returncode:
            sys.exit('install failed')
    cmd = setup_agent.argv(a.model, a.audit)
    if not cmd:
        sys.exit('The claude CLI is not on PATH.')
    log = root / '.axonloop/runtime/setup-agent.log'; log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, 'wb') as out:
        p = subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        p.stdin.write(setup_agent.prompt_for(a.audit).encode('utf-8')); p.stdin.close()
        for raw in p.stdout:
            out.write(raw); out.flush()
            try:
                e = json.loads(raw)
            except ValueError:
                print(raw.decode('utf-8', 'replace').rstrip()); continue
            if e.get('type') == 'assistant':
                for c in (e.get('message') or {}).get('content') or []:
                    if c.get('type') == 'text' and c.get('text', '').strip():
                        print(c['text'].strip()[:500], flush=True)
            elif e.get('type') == 'result':
                print(f"[done] {e.get('subtype')} turns={e.get('num_turns')}", flush=True)
        return p.wait()


if __name__ == '__main__':
    raise SystemExit(main())
