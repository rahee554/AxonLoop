"""Health check for the AxonLoop installation and the agent configuration around it.

Prints JSON. Exit code 1 when an error-level problem is found, 0 otherwise.
Checks are cheap and read-only: environment, plan validity, instruction size and drift,
portability of tracked config, hook names and cost, agent tool hygiene, root clutter.
"""
import json, platform, re, shutil, sys
from pathlib import Path
from axonloop.core.task_manager import ROOT, ENV, load, read, validate

KNOWN_HOOKS = {'SessionStart', 'SessionEnd', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PostToolUseFailure',
               'Notification', 'Stop', 'SubagentStart', 'SubagentStop', 'PreCompact', 'PermissionRequest'}
NO_MATCHER = {'SessionEnd', 'UserPromptSubmit', 'Stop', 'Notification'}
WRITE_TOOLS = {'Edit', 'Write', 'Bash', 'PowerShell', 'NotebookEdit'}
ROOT_ALLOWED = {'.git', '.github', '.gitignore', '.gitattributes', '.claude', '.axonloop', 'axonloop.cmd', 'AGENTS.md',
                'README.md', 'CHANGELOG.md', 'CONTRIBUTING.md', 'LICENSE', 'docs'}
PERSONAL = re.compile(r'(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s"]+|/home/[a-z_][\w-]*/|\.ssh[\\/][\w.-]+')
DATED_RULE = re.compile(r'(?i)(owner rule|directive|superseded|binding)[^\n]{0,40}\b20\d\d-\d\d-\d\d')

problems = []


AX = 'python .axonloop/axonloop.py'
FIXES = {  # the exact command (or step) that clears each kind of problem
    'plan': AX + ' project validate   (then correct the task it names with ' + AX + ' project ...; never edit plan.json)',
    'plan-size': 'read the plan only through ' + AX + ' answer ...',
    'instruction-size': 'shorten the file; move history to ' + AX + ' project decision "..."',
    'instruction-drift': 'rewrite the rule as current policy and log the history with ' + AX + ' project decision "..."',
    'portability': 'replace the personal path with a relative one',
    'contradiction': 'make the file match ' + AX + ' configure --total N --apply, or the other way round',
    'claude-settings': AX + ' configure --apply',
    'autonomy': AX + ' autonomy grant --all   then   ' + AX + ' configure --mode autonomous --apply',
    'permissions': AX + ' configure --apply',
    'hooks': AX + ' configure --apply',
    'hook-cost': AX + ' configure --apply',
    'agents': 'fix the agent file frontmatter (name, description, model)',
    'agent-tools': 'remove write tools from the reviewer agent file',
    'agent-duplicate': 'give each agent a distinct description',
    'skills': 'add a description to the SKILL.md frontmatter',
    'root-clutter': 'delete the stray file or folder (git status shows it); see .axonloop/docs/protocols/hygiene.md',
    'engine-pin': AX + ' update apply   (or run `axonloop setup` from the AxonLoop repo if the engine is missing)',
    'mcp': AX + ' update apply   (registers the axonloop server in .mcp.json)',
    'path': 'axonloop setup --path   (adds ~/.axonloop/bin to your user PATH; open a new terminal)',
    'trust': 'open this folder once with `claude` and accept the trust dialog',
}


def add(level, check, detail, path=None, fix=None):
    fix = fix or FIXES.get(check)
    problems.append({'level': level, 'check': check, 'detail': detail, **({'path': path} if path else {}), **({'fix': fix} if fix else {})})


def rel(p):
    return str(p.relative_to(ROOT)).replace('\\', '/')


def frontmatter(path):
    meta = {}
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    if lines[:1] != ['---']:
        return None
    for line in lines[1:40]:
        if line.strip() == '---':
            return meta
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip().strip('"')
    return None


def check_plan(cfg):
    try:
        validate(read())
    except (ValueError, KeyError) as exc:
        add('error', 'plan', 'Plan invalid: ' + str(exc))
    from axonloop.core import planstore
    size = planstore.size_bytes(ROOT / '.axonloop/project')
    if size > 200 * 2**20:
        add('warn', 'plan-size', f'plan.db is {size // 2**20} MB; export what you need to keep and archive old events (`axonloop.py project export`)')
    if (ROOT / '.axonloop/project/plan.json').is_file():
        add('info', 'plan-json', 'A plan.json is still in the project folder: the next plan command imports it into plan.db')


def check_instructions(cfg):
    limit = cfg.get('health', {}).get('max_instruction_kb', 12) * 1024
    for name in ('AGENTS.md', '.claude/CLAUDE.md', 'CLAUDE.md', 'GEMINI.md'):
        f = ROOT / name
        if not f.is_file():
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        if len(text.encode()) > limit:
            add('warn', 'instruction-size', f'{len(text.encode()) // 1024} KB exceeds {limit // 1024} KB; every session pays for it. Move history to decisions.', name)
        dated = DATED_RULE.findall(text)
        if dated:
            add('warn', 'instruction-drift', f'{len(dated)} dated rule(s); rewrite current rules and log history with `axonloop.py project decision`', name)
        if PERSONAL.search(text):
            add('warn', 'portability', 'Personal path or key reference in a tracked instruction file', name)
        for m in re.finditer(r'(?i)\b(?:max|limit|ceiling)\D{0,20}(\d+)\s*(?:agents|subagents)', text):
            if int(m.group(1)) != cfg['limits']['total']:
                add('warn', 'contradiction', f'Mentions {m.group(1)} agents but environment.json limits.total is {cfg["limits"]["total"]}', name)


def check_settings():
    f = ROOT / '.claude/settings.json'
    if not f.exists():
        add('info', 'claude-settings', 'No .claude/settings.json (fine for non-Claude runtimes)')
        return
    try:
        st = json.loads(f.read_text(encoding='utf-8'))
    except ValueError as exc:
        add('error', 'claude-settings', 'Invalid JSON: ' + str(exc), rel(f))
        return
    allow = st.get('permissions', {}).get('allow', [])
    env = load(ENV)
    auto = env.get('mode') == 'autonomous'
    if auto:
        from axonloop.core import autonomy
        miss = [n for n in autonomy.REQUIRED if n not in autonomy.granted(env)]
        if miss:
            add('error', 'autonomy', 'Autonomous mode without the owner grants: ' + ', '.join(miss), 'axonloop.py autonomy request')
        if st.get('permissions', {}).get('ask'):
            add('warn', 'autonomy', 'Autonomous mode has ask rules: a prompt would stop the run; rerun axonloop.py configure --mode autonomous --apply', rel(f))
        if st.get('env', {}).get('AXONLOOP_MODE') != 'autonomous':
            add('warn', 'autonomy', 'settings env lacks AXONLOOP_MODE=autonomous; rerun axonloop.py configure --apply', rel(f))
        for d in ('Bash(git push --force*)', 'Bash(git reset --hard*)', 'Read(**/.env)'):
            if d not in st.get('permissions', {}).get('deny', []):
                add('error', 'autonomy', f'Autonomous mode must deny {d}', rel(f))
    for broad in ('Bash(*)', 'Bash', 'Edit(./**)', 'Write(./**)', 'Edit', 'Write'):
        if broad in allow and not auto:
            add('warn', 'permissions', f'Broad allow rule "{broad}" removes every prompt; use dev mode explicitly instead', rel(f))
    if st.get('permissions', {}).get('defaultMode') == 'bypassPermissions' and not auto:  # autonomous projects choose it on purpose (mode autonomous)
        add('warn', 'permissions', 'defaultMode bypassPermissions is committed; keep bypass opt-in per session', rel(f))
    if PERSONAL.search(json.dumps(st.get('env', {}))) or re.search(r'"[A-Z]:\\\\', json.dumps(st.get('env', {}))):
        add('warn', 'portability', 'Machine-specific path in settings env', rel(f))
    for event, entries in (st.get('hooks') or {}).items():
        if event not in KNOWN_HOOKS:
            add('warn', 'hooks', f'Unknown hook event "{event}"', rel(f))
        for e in entries:
            if event in NO_MATCHER and 'matcher' in e:
                add('info', 'hooks', f'"{event}" ignores matcher', rel(f))
            for h in e.get('hooks', []):
                extra = set(h) - {'type', 'command', 'timeout', 'statusMessage', 'async'}
                if extra:
                    add('warn', 'hooks', f'{event}: unknown hook keys {sorted(extra)}', rel(f))
                if event == 'PreToolUse' and e.get('matcher', '*') in ('*', '') and h.get('timeout', 60) > 15:
                    add('warn', 'hook-cost', f'PreToolUse on every tool with timeout {h.get("timeout")}s can stall all calls', rel(f))


def check_agents():
    seen = {}
    for f in sorted((ROOT / '.claude/agents').glob('*.md')):
        m = frontmatter(f)
        if m is None:
            add('error', 'agents', 'Missing or unterminated frontmatter', rel(f))
            continue
        name = m.get('name', f.stem)
        if name != f.stem:
            add('warn', 'agents', f'name "{name}" differs from file name', rel(f))
        tools = {t.strip() for t in m.get('tools', '').split(',') if t.strip()}
        if (name.startswith('critic-') or 'reviewer' in name or 'read-only' in m.get('description', '').lower()) and tools & WRITE_TOOLS:
            add('warn', 'agent-tools', f'Reviewer/read-only agent has write-capable tools {sorted(tools & WRITE_TOOLS)}', rel(f))
        if not m.get('model'):
            add('info', 'agents', 'No model tier set (inherits session model)', rel(f))
        d = ' '.join(m.get('description', '').lower().split())
        if d in seen:
            add('warn', 'agent-duplicate', f'Same description as {seen[d]}', rel(f))
        seen[d] = rel(f)
    for f in sorted((ROOT / '.claude/skills').glob('*/SKILL.md')):
        m = frontmatter(f)
        if m is None or not m.get('description'):
            add('error', 'skills', 'Missing frontmatter description (skill cannot trigger)', rel(f))


def check_root():
    for p in ROOT.iterdir():
        if p.name in ROOT_ALLOWED or p.name.startswith('.'):
            continue
        if p.is_file() and p.stat().st_size == 0:
            add('warn', 'root-clutter', 'Zero-byte file in project root (often an unquoted shell redirect)', p.name)
        elif p.is_dir() and re.fullmatch(r'[A-Za-z]:\w.*', p.name):
            add('warn', 'root-clutter', 'Folder looks like a mangled Windows path (unquoted backslashes in a shell)', p.name)
        elif p.suffix == '.log':
            add('info', 'root-clutter', 'Log file in project root; move it under .axonloop/logs', p.name)


def check_install():
    import os
    from axonloop.paths import VERSION, P
    from axonloop.core import harness
    pin = harness.version(ROOT) if (P / 'VERSION').is_file() else None
    if pin and pin != VERSION and not harness.is_source_repo(ROOT):
        add('warn', 'engine-pin', f'Project pins AxonLoop {pin} but engine {VERSION} is running')
    if not harness.is_source_repo(ROOT):
        try:
            ok = 'axonloop' in (json.loads((ROOT / '.mcp.json').read_text(encoding='utf-8')).get('mcpServers') or {})
        except (OSError, ValueError):
            ok = False
        if not ok:
            add('warn', 'mcp', 'The axonloop MCP server is not registered in .mcp.json (agents fall back to axonloop.py)')
    bin_dir = os.path.normcase(str(Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop') / 'bin'))
    if bin_dir not in [os.path.normcase(p.rstrip('\\/')) for p in os.environ.get('PATH', '').split(os.pathsep) if p]:
        add('info', 'path', f'{bin_dir} is not on PATH: `axonloop` alone will not run (python .axonloop/axonloop.py always works)')
    if shutil.which('claude'):
        try:
            from axonloop.scripts import runner
            ok, note = runner.trusted('claude')
            if not ok:
                add('info', 'trust', note)
        except Exception:
            pass


def main():
    if not ENV.is_file():  # run outside a project: say so instead of a traceback
        print(json.dumps({'ok': False, 'error': 'Not inside an AxonLoop project (no .axonloop/config/environment.json here).',
                          'hint': 'cd into the project folder and run axonloop doctor, or axonloop projects list to see the registered ones.',
                          'root': str(ROOT)}, indent=2))
        return 2
    cfg = load(ENV)
    check_install()
    check_plan(cfg); check_instructions(cfg); check_settings(); check_agents(); check_root()
    out = {'python': sys.version.split()[0], 'platform': platform.platform(), 'root': str(ROOT),
           'git': bool(shutil.which('git')), 'claude': bool(shutil.which('claude')), 'codex': bool(shutil.which('codex')),
           'mode': cfg['mode'], 'disk_free_gib': round(shutil.disk_usage(ROOT).free / 2**30, 2),
           'ok': not any(p['level'] == 'error' for p in problems), 'problems': problems}
    print(json.dumps(out, indent=2))
    return 0 if out['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
