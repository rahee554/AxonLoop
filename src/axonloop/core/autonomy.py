"""Autonomous mode: owner grants permissions once, agents then never ask and keep working until the plan is finished.

Grants map to Claude Code permission rules. Anything not granted is denied (never asked), so the agent records an
owner-decision blocker and continues with other work instead of waiting for a prompt.
"""
import json

from axonloop.paths import ROOT
STOP_STATE = ROOT / '.axonloop/runtime/autonomy-stop.json'
MAX_IDLE_STOPS = 3  # stops allowed in a row with no plan progress before the session may end

# name: (what the owner is granting, permission rules added to allow)
GRANTS = {
    'edit': ('Read, create and edit files inside the project', ['Read', 'Glob', 'Grep', 'Edit', 'Write', 'NotebookEdit']),
    'shell': ('Run shell commands inside the project: builds, tests, linters, scripts', ['Bash', 'PowerShell']),
    'agents': ('Launch sub-agents and nested sub-agents within the model quotas', ['Agent', 'Task']),
    'web': ('Search and read public web pages for documentation', ['WebSearch', 'WebFetch']),
    'install': ('Install project dependencies (cargo, npm, pip, composer, go)', []),
    'containers': ('Use Docker or a local VM for tests', []),
    'git-commit': ('Create local commits on a work branch (never main)', []),
    'git-push': ('Push the work branch (never main, never force)', []),
}
REQUIRED = ['edit', 'shell', 'agents']

# Always denied in autonomous mode: destructive, irreversible, owner-only or secret access.
DENY = [
    'Bash(git push --force*)', 'Bash(git push -f*)', 'Bash(git push * --force*)', 'Bash(git push * main*)',
    'Bash(git push * master*)', 'Bash(git reset --hard*)', 'Bash(git clean -fdx*)', 'Bash(git checkout -- *)',
    'Bash(git branch -D *)', 'Bash(git tag *)', 'Bash(git merge *)', 'Bash(git rebase *)',
    'Bash(rm -rf /*)', 'Bash(rm -rf ~*)', 'Bash(rm -rf ..*)', 'Bash(sudo *)', 'Bash(shutdown*)', 'Bash(format *)',
    'Bash(gh release *)', 'Bash(npm publish*)', 'Bash(cargo publish*)',
    'AskUserQuestion',  # nobody answers in an unattended run: agents decide, record a decision or block for the owner
    'Read(**/.env)', 'Read(**/.env.*)', 'Edit(**/.env)', 'Edit(**/.env.*)', 'Read(**/*.pem)', 'Read(**/*.key)',
]
DENY_UNLESS = {
    'install': ['Bash(npm install *)', 'Bash(pip install *)', 'Bash(cargo install *)', 'Bash(composer require *)', 'Bash(go install *)'],
    'containers': ['Bash(docker *)', 'Bash(vagrant *)', 'Bash(VBoxManage *)', 'Bash(incus *)'],
    'git-commit': ['Bash(git commit *)'],
    'git-push': ['Bash(git push *)'],
}


def granted(env):
    return set(env.get('autonomy_grants', {}).get('granted', []))


def enable_full(env, by='owner'):
    """Full autonomy: every grant, autonomous mode and no permission prompts (bypassPermissions). The DENY list still applies."""
    import time
    env['autonomy_grants'] = {'granted': sorted(GRANTS), 'by': by, 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    env['mode'] = 'autonomous'
    env.setdefault('runner', {})['bypass_permissions'] = True
    # the owner is not waiting at the keyboard: questions take their recommended option and cleared blockers lift by themselves
    light(env)
    return env


def light(env):
    """Low-friction defaults (ROADMAP R-47, R-48): the Opus supervisor decides and the recommended option is the fallback, a small question budget,
    review in proportion to risk, tests required where a mistake costs something, blockers lift and work continues by themselves."""
    d = {**(env.get('decisions') or {})}
    env['decisions'] = {'mode': 'supervisor', 'auto_after_minutes': 0, 'supervisor_timeout_minutes': 10, 'max_open_questions': 3, **{k: v for k, v in d.items() if k not in ('mode',)}}
    if d.get('mode') in (None, 'manual', 'auto'):
        env['decisions']['mode'] = 'supervisor'
    env['blockers'] = {**(env.get('blockers') or {}), 'auto_unblock': True, 'auto_continue': True}
    env['review_quorum'] = {'low': 0, 'normal': 1, 'high': 2, 'critical': 3}
    env.setdefault('testing', {}).setdefault('test_risks', ['normal', 'high', 'critical'])
    return env


def bypass(env):
    return bool((env.get('runner') or {}).get('bypass_permissions'))


def is_autonomous(env):
    return env.get('mode') == 'autonomous'


def permissions(env):
    g = granted(env)
    allow = [r for name in GRANTS if name in g for r in GRANTS[name][1]]
    allow += ['Bash(python .axonloop/axonloop.py *)', 'Bash(python .axonloop/fl.py *)', 'Bash(git status*)', 'Bash(git diff*)', 'Bash(git log*)', 'Bash(git add *)']
    deny = list(DENY) + [r for name, rules in DENY_UNLESS.items() if name not in g for r in rules]
    return {'defaultMode': 'bypassPermissions' if bypass(env) else 'acceptEdits', 'allow': list(dict.fromkeys(allow)), 'ask': [], 'deny': deny}


def request_text(env, tags):
    lines = ['# Autonomous mode: permissions the owner grants', '',
             'Grant these once. After that the agents never ask questions: anything not granted is refused, the agent',
             'records it as an owner-decision blocker, and continues with other work until the plan is complete.', '']
    need = list(REQUIRED) + ['web', 'git-commit']
    if tags & {'rust', 'node', 'python', 'php', 'go', 'dotnet', 'java'}:
        need.append('install')
    if tags & {'deploy'}:
        need.append('containers')
    g = granted(env)
    for name in GRANTS:
        mark = 'granted' if name in g else ('needed' if name in need else 'optional')
        lines.append(f'- [{"x" if name in g else " "}] `{name}` ({mark}): {GRANTS[name][0]}')
    lines += ['', 'Never granted, always refused: force push, push to main, merge, tag, release or publish, hard reset,',
              'sudo, deleting outside the project, reading .env or key files, production changes.', '',
              'Grant: `python .axonloop/axonloop.py autonomy grant edit shell agents web git-commit ...` or `grant --all`.',
              'Then: `python .axonloop/axonloop.py configure --mode autonomous --apply` and start a new session.',
              'For unattended runs with Claude Code: open a terminal in the project once, run `claude` and accept the trust dialog;',
              'until then Claude Code ignores the project permissions and the runner refuses to start.']
    return '\n'.join(lines) + '\n', need


def stop_decision(s, env):
    """Return a reason to keep working, or None to let the main session stop."""
    if not is_autonomous(env) or not s.get('project', {}).get('onboarded'):
        return None
    ts = s.get('tasks', {})
    ready = sorted((t for t in ts.values() if t['status'] == 'planned' and all(ts[d]['status'] in ('done', 'review') for d in t['deps'])),
                   key=lambda t: (-t['priority'], t['id']))
    review = [t['id'] for t in ts.values() if t['status'] == 'review']
    if not ready and not review:
        _save({'revision': s.get('revision'), 'idle': 0})
        return None
    last = _load()
    idle = last.get('idle', 0) + 1 if last.get('revision') == s.get('revision') else 0
    _save({'revision': s.get('revision'), 'idle': idle})
    if idle >= MAX_IDLE_STOPS:
        return None  # no progress after several pushes: let the session end instead of looping
    nxt = ', '.join(t['id'] for t in ready[:5])
    return (f'AxonLoop autonomous mode: work remains ({len(ready)} ready, {len(review)} in review). Do not stop and do not ask '
            f'the owner. Continue with project-run: {"next ready " + nxt if nxt else "review the tasks waiting for review"}. '
            'Anything needing the owner becomes `python .axonloop/axonloop.py project block ID LEASE "reason" --kind owner-decision` and you move on.')


def _load():
    try:
        return json.loads(STOP_STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _save(d):
    try:
        STOP_STATE.parent.mkdir(parents=True, exist_ok=True)
        STOP_STATE.write_text(json.dumps(d), encoding='utf-8')
    except OSError:
        pass
