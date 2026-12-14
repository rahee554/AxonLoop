"""Dashboard quick actions: a fixed whitelist of AxonLoop commands the owner can run from the Actions page.

Each action runs `axonloop.py` subcommands (never a shell, never free-form arguments) and returns their parsed output.
"agent" actions do not run code: they post an instruction to the runner chat for the coordinator agent.
"""
import json, subprocess
from axonloop.paths import ROOT, P, cli_argv, cli_env

# id: (group, label, description, [argv lists] | None for agent actions, writes?, agent prompt)
ACTIONS = {
    'analyze-project': ('Analyze', 'Analyze project', 'Detect stack, manifests and files.', [['analyze-project']], False, None),
    'analyze-plan': ('Analyze', 'Analyze plan', 'Validate the DAG, audit it and report health: stale work, risks, bottlenecks.', [['project', 'validate'], ['project', 'audit'], ['answer', 'health']], False, None),
    'critical-path': ('Analyze', 'Critical path', 'The chain of tasks that decides the finish date.', [['answer', 'critical']], False, None),
    'next-work': ('Analyze', 'Next work', 'What agents should do next, in order, with reasons.', [['answer', 'next']], False, None),
    'analyze-resources': ('Analyze', 'Analyze resources', 'CPU, memory, disk and build-cache usage.', [['analyze-resources']], False, None),
    'blockers': ('Analyze', 'Blocker report', 'Every blocked task and what it needs.', [['answer', 'blockers']], False, None),
    'setup-status': ('Setup', 'Setup status', 'The setup gate: every step and what is missing.', [['project-setup', 'status']], False, None),
    'setup-fix': ('Setup', 'Repair setup files', 'Root CLAUDE.md section, .mcp.json and machine registration.', [['project-setup', 'fix']], True, None),
    'doctor': ('Setup', 'Doctor', 'Health check of the install, hooks, MCP and instructions.', [['doctor']], False, None),
    'repair-hooks': ('Setup', 'Repair hooks and settings', 'Regenerate .claude/settings.json from the project policy.', [['configure', '--apply']], True, None),
    'environment': ('Setup', 'Detect environment', 'Toolchains found and the dependency actions planned (nothing is installed).', [['environment']], False, None),
    'update-check': ('Maintain', 'Check for updates', 'Compare this project\'s AxonLoop version with the newest.', [['update', 'check', '--force']], False, None),
    'update-apply': ('Maintain', 'Update project', 'Move this project to the newest installed AxonLoop. Files you edited are kept, and the new versions are staged. The dashboard restarts afterwards; reload the page.', [['update', 'apply'], ['project-setup', 'fix']], True, None),
    'update-apply-full': ('Maintain', 'Full update', 'Update and also replace managed files you edited, and delete files the engine removed. Every file is backed up first under .axonloop/runtime/update/backup/. The dashboard restarts afterwards; reload the page.', [['update', 'apply', '--full'], ['project-setup', 'fix']], True, None),
    'agent-update': ('Ask the agent', 'Update and adapt', 'Ask the agent to follow the project-update skill: apply, adapt the project to the changelog, re-verify setup, add missing tasks.', None, True, 'Run skill /project-update now: update AxonLoop for this project, adapt CLAUDE.md, agents, skills and docs to the changelog, re-verify project-setup, and add any missing work to the plan with project import.'),
    'autopilot': ('Maintain', 'Run autopilot', 'Decide due questions, unblock cleared tasks, continue if enabled.', [['autopilot', 'run']], True, None),
    'maintenance': ('Maintain', 'Run maintenance', 'Stray-file report, old logs and lesson pruning.', [['maintenance']], True, None),
    'stray-report': ('Maintain', 'Stray files report', 'Files that look like leftovers (report only, nothing deleted).', [['clean-stray']], False, None),
    'lessons-summary': ('Maintain', 'Lessons summary', 'What the project has learned, by category.', [['learn', 'summary']], False, None),
    'lessons-distill': ('Maintain', 'Distill lessons', 'Merge and rank lessons into the summary agents read.', [['learn', 'distill']], True, None),
    'agent-audit': ('Ask the agent', 'Audit project (agent)', 'Ask the running coordinator to run the axonloop-audit skill.', None, True,
                    'Owner request: run the axonloop-audit skill on this project now, fix what it finds, record lessons, then continue the plan.'),
    'agent-review-plan': ('Ask the agent', 'Review the plan (agent)', 'Ask the coordinator to compare the plan with the requirements and fix gaps.', None, True,
                          'Owner request: run project-analyze against docs/REQUIREMENTS.md and the plan; import missing tasks, merge duplicates, cancel obsolete ones with reasons, then run project-ponytail on large tasks and continue.'),
    'agent-docs': ('Ask the agent', 'Update project docs (agent)', 'Ask the coordinator to bring README, GUIDE, ARCHITECTURE, LOGIC and FILESTRUCTURE up to date.', None, True,
                   'Owner request: run the project-docs skill: bring README.md, docs/GUIDE.md, ARCHITECTURE.md, LOGIC.md and FILESTRUCTURE.md in line with the code as a docs task, then continue.'),
    'agent-skills': ('Ask the agent', 'Find skills and agents (agent)', 'Ask the coordinator to search online for skills, agents and MCP servers that fit.', None, True,
                     'Owner request: run the project-skill-scout skill now: find, review and install fitting skills, agents and MCP servers, list the rest in docs/SKILLS-SUGGESTED.md, then continue.'),
}


def catalog():
    return [{'id': k, 'group': g, 'label': l, 'description': d, 'agent': argv is None, 'writes': w} for k, (g, l, d, argv, w, _) in ACTIONS.items()]


def _parse(text):
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        return text[-20000:]


def run(action):
    if action not in ACTIONS:
        raise ValueError('Unknown action')
    group, label, _, argvs, _, prompt = ACTIONS[action]
    if argvs is None:
        from axonloop.core import runnerchat
        rec = runnerchat.add_message(P / 'runtime/runner', prompt)
        running = False
        try:
            running = json.loads((P / 'runtime/runner/runner.json').read_text(encoding='utf-8')).get('state') in ('running', 'starting')
        except (OSError, ValueError):
            pass
        return {'action': action, 'label': label, 'ok': True, 'steps': [{'command': 'runner message', 'exit': 0,
                'output': {'queued': rec['id'], 'note': 'Delivered to the running coordinator.' if running else 'Queued: the coordinator reads it when the runner starts (Runner page, or `axonloop.py runner start`).'}}]}
    steps, ok = [], True
    for argv in argvs:
        try:
            r = subprocess.run(cli_argv(*argv), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=180)
            code, out = r.returncode, _parse(r.stdout or r.stderr)
            if r.returncode and r.stderr and r.stdout:
                out = {'output': _parse(r.stdout), 'error': r.stderr.strip()[-2000:]}
        except subprocess.TimeoutExpired:
            code, out = -1, 'Timed out after 180 s'
        ok = ok and code == 0
        steps.append({'command': 'axonloop.py ' + ' '.join(argv), 'exit': code, 'output': out})
    return {'action': action, 'label': label, 'ok': ok, 'steps': steps}
