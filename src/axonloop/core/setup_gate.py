"""Project setup gate: the ordered steps every project finishes before any task is claimed or the runner starts.

State: .axonloop/config/setup.json (project-owned)
  {"required": true, "started_at": ..., "records": {step: {"evidence", "at", "by"}}, "completed_at": ... | null}

Each step has an automatic check (files, registry, plan, environment report) and, where a machine cannot judge the
work (requirements analysis, online research, tailoring agents and skills), a recorded piece of evidence with rules.
Steps are strictly ordered: a step cannot be recorded or pass while an earlier one is open, so none can be skipped.
"""
import hashlib, json, os, re, time
from pathlib import Path
from axonloop.paths import ROOT, P, ENGINE, VERSION

FILE = P / 'config/setup.json'
MARKER = P / 'installed.json'  # carries "setup_gate": true once a gate exists, so deleting setup.json does not open it


def _fl():
    try:
        from axonloop.paths import python_cmd
        return python_cmd() + ' .axonloop/axonloop.py'
    except Exception:
        return 'python .axonloop/axonloop.py'


AX = _fl()  # the exact command that runs here (never the Windows Store stub)
URL = re.compile(r'https?://[^\s)\]>"]+')
FAKE_HOSTS = ('example.', 'localhost', '127.0.0.1', 'test.', 'invalid')
MARK = '<!-- axonloop:setup -->'


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def state():
    s = _read(FILE, None)
    return s if isinstance(s, dict) else None


def save(s):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix('.tmp'); tmp.write_text(json.dumps(s, indent=2) + '\n', encoding='utf-8'); tmp.replace(FILE)


def _lesson_hits():
    d = _read(P / 'project/lessons.json', {}) or {}
    return sum(int(x.get('hits', 1)) for x in (d.get('lessons') or {}).values())


def _mark():
    m = _read(MARKER, {}) or {}
    if not m.get('setup_gate'):
        m['setup_gate'] = True
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(json.dumps(m, indent=2) + '\n', encoding='utf-8')


def _seal(s):
    """Hash of the records and completion time: a hand-edited completed_at does not match it."""
    body = json.dumps({'records': s.get('records', {}), 'skipped': sorted((s.get('skipped') or {}).keys()), 'completed_at': s.get('completed_at'), 'grandfathered': s.get('grandfathered')}, sort_keys=True)
    return hashlib.sha256(('axonloop-setup:' + str(ROOT.resolve()).casefold() + body).encode()).hexdigest()


def in_progress():
    """A project that already works (onboarded, or has tasks) from before the gate existed."""
    try:
        from axonloop.core.task_manager import read
        s = read()
        return bool(s['project'].get('onboarded') or s['tasks'])
    except Exception:
        return False


def init(force=False):
    """Create the gate for this project (install, update). Never resets a gate that exists.
    A project already in progress when the gate arrives is grandfathered (open, sealed): its running work is never
    blocked mid-flight; skill axonloop-audit brings its setup up to the same standard."""
    s = state()
    if s and not force:
        return s
    s = {'required': True, 'started_at': time.time(), 'records': {}, 'completed_at': None, 'lessons_baseline': _lesson_hits()}
    if not force and in_progress():
        s.update(completed_at=time.time(), grandfathered=True)
        s['seal'] = _seal(s)
    save(s); _mark()
    return s


def bypassed():
    """Test suites only: AXONLOOP_SETUP_GATE=off is honoured only under a test AXONLOOP_HOME (axonloop-tests-*)."""
    off = os.environ.get('AXONLOOP_SETUP_GATE', '').strip().lower() in ('off', '0', 'false')
    return off and 'axonloop-tests-' in os.environ.get('AXONLOOP_HOME', '')


def _work_started():
    """True when the plan already has tasks that ran (done, running or in review): setup never stops such a project."""
    try:
        from axonloop.core.task_manager import read
        return any(x['status'] in ('done', 'running', 'review') for x in read()['tasks'].values())
    except Exception:
        return False


def blocking():
    """Reason the gate refuses work, or None. A project with no gate marker predates the gate: not blocked."""
    if bypassed():
        return None
    s = state()
    if s is None:
        if not (_read(MARKER, {}) or {}).get('setup_gate'):
            return None
        return (f'.axonloop/config/setup.json is missing although this project has a setup gate. Restore it from git, or run '
                f'`{AX} project-setup init --restart` and redo every step (skill project-setup).')
    if not s.get('required'):
        return None
    if s.get('completed_at') and s.get('seal') == _seal(s):
        return None
    if _work_started():
        return None  # work comes first: a plan with finished, running or reviewed tasks keeps going while setup is completed alongside
    if s.get('completed_at'):
        return f'setup.json was edited by hand (its seal does not match). Run `{AX} project-setup complete` to re-verify every step.'
    return (f'Project setup is not complete. Finish every step first: `{AX} project-setup status` shows the next step '
            'and exactly what to run (skill: project-setup). No task is claimed and the runner does not start until then.')


# --- automatic checks: each returns a list of missing things ([] = ok) -------------------------------------------

def _toolchain():
    from axonloop.paths import python_cmd
    miss = []
    pin = (P / 'VERSION').read_text(encoding='utf-8').strip() if (P / 'VERSION').is_file() else ''
    if not pin:
        miss.append('.axonloop/VERSION is missing: rerun `axonloop install . --apply`')
    st = _read(ROOT / '.claude/settings.json', {}) or {}
    cmds = [x.get('command', '') for v in (st.get('hooks') or {}).values() for h in v for x in h.get('hooks', [])]
    ours = [c for c in cmds if '.axonloop/axonloop.py' in c]
    if not ours:
        miss.append(f'.claude/settings.json has no AxonLoop hooks: run `{AX} configure --apply`')
    elif python_cmd() != 'python' and any(c.startswith('python ') for c in ours):
        miss.append(f'hooks call `python`, which is the Windows Store stub here: run `{AX} configure --apply` (it writes the real interpreter path)')
    else:
        # an absolute interpreter written on another machine (or a deleted venv) no longer exists here
        exes = {(c[1:].split('"', 1)[0] if c.startswith('"') else c.split(' ', 1)[0]) for c in ours}
        gone = [e for e in exes if ('/' in e or '\\' in e) and not Path(e).is_file()]
        if gone:
            miss.append(f'hooks point to a missing interpreter ({gone[0]}): run `{AX} configure --apply`')
    mcp = ((_read(ROOT / '.mcp.json', {}) or {}).get('mcpServers') or {}).get('axonloop') or {}
    cmd = str(mcp.get('command', ''))
    if ('/' in cmd or '\\' in cmd) and not Path(cmd).is_file():
        miss.append(f'.mcp.json starts the axonloop server with a missing interpreter ({cmd}): run `{AX} project-setup fix`')
    return miss


def _register():
    from axonloop.core import registry
    return [] if registry.known(ROOT) else [f'not in the machine registry, so the dashboard hub cannot list it: run `{AX} projects register`']


def _instructions():
    miss = []
    if not (ROOT / 'AGENTS.md').is_file():
        miss.append('AGENTS.md is missing at the project root')
    c = ROOT / 'CLAUDE.md'
    if not c.is_file():
        miss.append(f'root CLAUDE.md is missing: run `{AX} project-setup fix`')
    elif MARK not in c.read_text(encoding='utf-8', errors='replace'):
        miss.append(f'root CLAUDE.md has no AxonLoop setup section: run `{AX} project-setup fix`')
    mcp = _read(ROOT / '.mcp.json', {}) or {}
    if 'axonloop' not in (mcp.get('mcpServers') or {}):
        miss.append(f'.mcp.json has no axonloop server: run `{AX} project-setup fix`')
    return miss


def _requirements():
    from axonloop.core.task_manager import read
    p = read()['project']
    miss = []
    if not p.get('onboarded'):
        miss.append(f'no project profile: fill .axonloop/docs/templates/profile.json from the owner\'s request and run `{AX} project onboard profile.json`')
    else:
        if len(str(p.get('scope', ''))) < 40: miss.append('profile scope is too thin (under 40 characters): restate the full requirement')
        if not p.get('acceptance'): miss.append('profile has no acceptance criteria')
        if not p.get('test_strategy'): miss.append('profile has no test_strategy')
    return miss


def _environment():
    r = _read(P / 'runtime/environment-report.json')
    if not r:
        return [f'no environment report: run `{AX} environment`, then `{AX} environment --apply --authorized` once the actions are approved']
    miss = []
    bad = [x for x in r.get('results', []) if x.get('exit_code')]
    if bad: miss.append('a dependency action failed: ' + ' '.join(bad[0].get('argv', [])) + f' (log .axonloop/logs/{bad[0].get("log")})')
    if r.get('actions') and not r.get('results'):
        miss.append(f'dependency actions were planned but not run: `{AX} environment --apply --authorized`')
    if r.get('unresolved'):
        # Owner-only installs (admin rights, paid licence) pass when the environment evidence names them as owner-provisioned.
        ev = (((state() or {}).get('records') or {}).get('environment') or {}).get('evidence', '').lower()
        if 'owner-provisioned:' not in ev:
            miss.append('unresolved tools: ' + '; '.join(r['unresolved'][:5]) + '. Install them yourself; one only the owner can install goes in the '
                        'environment evidence as "owner-provisioned: <tool> - <why>" and becomes a provisioning task in step 10')
    return miss


def _tailored(kind):
    """Project files beyond plain copies: a file the catalog does not ship, or a shipped one the project edited."""
    inst = (_read(P / 'installed.json', {}) or {}).get('files', {})
    if kind == 'agents':
        cat = {f.name for d in ('catalog/agents', 'catalog/library/agents') for f in (ENGINE / d).glob('*.md')}
        files = list((ROOT / '.claude/agents').glob('*.md'))
        own = [f for f in files if f.name not in cat]
        edited = [f for f in files if f.name in cat and inst.get('.claude/agents/' + f.name) not in (None, _sha(f))]
    else:
        cat = {d.name for d in (ENGINE / 'catalog/skills').iterdir() if d.is_dir()}
        files = [d for d in (ROOT / '.claude/skills').glob('*') if d.is_dir()]
        own = [d for d in files if d.name not in cat]
        edited = [d for d in files if d.name in cat and (d / 'SKILL.md').is_file()
                  and inst.get(f'.claude/skills/{d.name}/SKILL.md') not in (None, _sha(d / 'SKILL.md'))]
    return own, edited


def _agents():
    own, edited = _tailored('agents')
    if own or edited:
        return []
    return ['every agent is an unchanged catalog copy: write project-specific agents in .claude/agents/ for this project\'s '
            'domains and adjust the copied ones (scope, docs, commands, model tier) to the stack']


def _skills():
    own, edited = _tailored('skills')
    if own or edited:
        return []
    return ['every skill is an unchanged catalog copy: add a project skill (build, test, run, domain workflow) or adapt the '
            'stack workflow skill to this project\'s real commands']


TEMPLATE_LEFTOVERS = ('<Two or three sentences', '<Two sentences', '<One sentence', '<feature>', '<step>', '<Project name>', '<project>/')
DOCS = [  # (path or alternatives, min bytes, needs a mermaid diagram, what it is)
    (('docs/ARCHITECTURE.md',), 600, True, 'components, data flow and boundaries'),
    (('docs/FILESTRUCTURE.md', 'docs/STRUCTURE.md'), 300, False, 'every folder and key file with its purpose'),
    (('docs/LOGIC.md',), 400, True, 'core flows as steps and diagrams, rules, states, errors'),
    (('docs/GUIDE.md',), 300, False, 'easy user guide (first draft; planned features marked)'),
    (('README.md',), 200, False, 'what it is, install, quick start, links to every doc'),
]


def _architecture():
    miss = []
    for alts, size, mermaid, what in DOCS:
        f = next((ROOT / a for a in alts if (ROOT / a).is_file()), None)
        if f is None or f.stat().st_size < size:
            miss.append(f'{alts[0]} is missing or too short ({what}): skills project-architect and project-docs (templates in .claude/skills/project-docs/templates/)')
            continue
        text = f.read_text(encoding='utf-8', errors='replace')
        left = [t for t in TEMPLATE_LEFTOVERS if t in text]
        if left:
            miss.append(f'{f.relative_to(ROOT).as_posix()} still has template placeholders ({left[0]}): fill it with the real project')
        if mermaid and '```mermaid' not in text:
            miss.append(f'{f.relative_to(ROOT).as_posix()} needs at least one mermaid diagram')
    if 'GUIDE.md' not in ((ROOT / 'README.md').read_text(encoding='utf-8', errors='replace') if (ROOT / 'README.md').is_file() else ''):
        miss.append('README.md does not link docs/GUIDE.md and the other docs')
    return miss


def _plan():
    from axonloop.core.task_manager import read
    s = read()
    live = [t for t in s['tasks'].values() if t['status'] != 'cancelled']
    if not live:
        return [f'the plan has no tasks: draft the DAG and run `{AX} project import tasks.json`']
    try:
        from axonloop.core.task_manager import validate
        validate(s)
    except Exception as exc:  # validate raises on an invalid plan
        return ['plan does not validate: ' + str(exc)[:200]]
    no_acc = [t['id'] for t in live if not t.get('acceptance')]
    return [f'tasks without acceptance criteria: {", ".join(no_acc[:5])}'] if no_acc else []


def _lessons():
    s = state() or {}
    # hits grow when a lesson is added again (deduplicated), so count hits, not new entries
    return [] if _lesson_hits() > int(s.get('lessons_baseline') or 0) else [f'no lesson recorded during setup: `{AX} learn add "what you learned" --category tooling|project|structure|workflow`']


# --- the steps ---------------------------------------------------------------------------------------------------
# record: None = automatic only; otherwise the evidence rule for `project-setup record STEP "evidence"`.

STEPS = [
    {'id': 'toolchain', 'title': 'Working engine, Python and hooks', 'check': _toolchain, 'record': None,
     'do': [f'{AX} doctor', f'{AX} configure --apply']},
    {'id': 'register', 'title': 'Registered on this machine (dashboard hub lists it)', 'check': _register, 'record': None,
     'do': [f'{AX} projects register']},
    {'id': 'instructions', 'title': 'Root CLAUDE.md, AGENTS.md and MCP server in place', 'check': _instructions, 'record': None,
     'do': [f'{AX} project-setup fix']},
    {'id': 'requirements', 'title': 'Owner requirements analysed and recorded in the profile', 'check': _requirements,
     'record': {'min': 200, 'rule': 'list every requirement you extracted from the owner\'s request, one by one, and the assumptions you made'},
     'do': ['Read the owner\'s request in full. List every explicit and implied requirement, constraint, non-goal and acceptance test (skill project-analyze).',
            'Fill a copy of .axonloop/docs/templates/profile.json (scope, stack, constraints, acceptance, test_strategy).',
            f'{AX} project onboard profile.json',
            f'{AX} project-setup record requirements "R1 ...; R2 ...; assumptions ..."']},
    {'id': 'research', 'title': 'Online research of the stack, versions and anything AxonLoop does not cover', 'check': lambda: [],
     'record': {'min': 120, 'urls': 2, 'rule': 'name what you verified online (framework, crate/package versions, APIs) with the source URLs'},
     'do': ['Search the web for the official docs and current versions of every framework, library and tool in the profile. Never assume an API exists.',
            'Anything AxonLoop has no skill or agent for: search online for the current best practice and record it as a lesson.',
            f'{AX} project-setup record research "Verified X 1.2 API ... https://..."']},
    {'id': 'environment', 'title': 'Toolchains and dependencies installed', 'check': _environment,
     'record': {'min': 60, 'rule': 'list the tools and versions now installed (e.g. `cargo 1.99`, `node 22`) and how you checked them'},
     'do': [f'{AX} environment (nothing to install, e.g. a static site? `{AX} project-setup skip environment "why"`)', 'Install every missing tool yourself (skill environment-setup); one the owner must install becomes a provisioning task.',
            f'{AX} environment --apply --authorized', f'{AX} project-setup record environment "cargo 1.99.0 (cargo --version) ..."']},
    {'id': 'agents', 'title': 'Agents tailored to this project (not just copied)', 'check': _agents,
     'record': {'min': 80, 'rule': 'name each agent you wrote or adjusted and what you changed'},
     'do': ['Remove copied agents the scope does not use. Adjust the kept ones to this stack (commands, docs, model tier).',
            'Write a .claude/agents/<name>.md for each recurring domain area no copied agent covers.',
            f'{AX} project-setup record agents "wrote pool-engineer.md ...; adjusted backend-engineer.md ..."']},
    {'id': 'skills', 'title': 'Skills tailored: stack workflow and project procedures', 'check': _skills,
     'record': {'min': 60, 'rule': 'name each skill you added or adapted and why'},
     'do': ['Run the project-skill-scout skill. Adapt the stack workflow skill to the real build/test/run commands; write a project skill where nothing fits.',
            f'{AX} project-setup record skills "adapted rust-workflow: cargo test --features mysql ..."']},
    {'id': 'architecture', 'title': 'Project docs: architecture, file structure, logic, user guide, README', 'check': _architecture, 'record': None,
     'do': ['Run the project-architect skill (architect agent, Opus): docs/ARCHITECTURE.md, docs/FILESTRUCTURE.md, docs/LOGIC.md, docs/DECISIONS/ADR-*.md, docs/BEST-PRACTICES.md.',
            'Run the project-docs skill: draft docs/GUIDE.md (easy user guide) and README.md from .claude/skills/project-docs/templates/, linking every doc.']},
    {'id': 'plan', 'title': 'Full task DAG imported and valid', 'check': _plan, 'record': None,
     'do': ['Draft every task (implementation, tests, security, docs, release); run project-ponytail on the draft.',
            f'{AX} project import tasks.json', f'{AX} project validate']},
    {'id': 'lessons', 'title': 'Setup lessons recorded for future projects', 'check': _lessons, 'record': None,
     'do': [f'{AX} learn add "what was missing or surprising in this setup" --category tooling']},
]
IDS = [s['id'] for s in STEPS]


SKIPPABLE = ('research', 'environment', 'agents', 'skills')  # steps a project may not need at all


def skip(step, reason, by='agent'):
    """Mark a step as not needed for this project (with the reason). Only steps that can be irrelevant may be skipped."""
    if step not in SKIPPABLE:
        raise ValueError(f'Step {step} cannot be skipped (skippable: ' + ', '.join(SKIPPABLE) + ')')
    text = (reason or '').strip()
    if len(text) < 30:
        raise ValueError('Say why the step is not needed (at least 30 characters), for example "static site, no toolchain or dependencies".')
    s = state() or init()
    s.setdefault('skipped', {})[step] = {'reason': text[:1000], 'at': time.time(), 'by': by}
    if s.get('completed_at'):
        s['seal'] = _seal(s)
    save(s)
    return {'skipped': step}


def evaluate():
    """Every step with ok/missing; the first open step is `next`, and later steps are reported but cannot pass."""
    s = state() or {}
    recs = s.get('records', {})
    out, blocked_by = [], None
    for st in STEPS:
        if st['id'] in (s.get('skipped') or {}) and st['id'] in SKIPPABLE:
            out.append({'step': st['id'], 'title': st['title'], 'ok': blocked_by is None, 'skipped': True,
                        'missing': [] if blocked_by is None else [f'waits for step {blocked_by}'], 'do': st['do']})
            continue
        try:
            miss = list(st['check']())
        except Exception as exc:
            miss = [f'check failed: {type(exc).__name__}: {exc}'[:300]]
        if st['record'] and st['id'] not in recs:
            miss.append(f'no evidence recorded: `{AX} project-setup record {st["id"]} "..."` ({st["record"]["rule"]})')
        item = {'step': st['id'], 'title': st['title'], 'ok': not miss and blocked_by is None, 'missing': miss, 'do': st['do']}
        if blocked_by and not miss:
            item['missing'] = [f'waits for step {blocked_by}']
        if not item['ok'] and blocked_by is None:
            blocked_by = st['id']
        out.append(item)
    return out


def status():
    s = state()
    steps = evaluate()
    nxt = next((x for x in steps if not x['ok']), None)
    return {'required': bool(s and s.get('required')), 'complete': bool(s and s.get('completed_at')) and blocking() is None,
            'grandfathered': bool(s and s.get('grandfathered')),
            'done': sum(x['ok'] for x in steps), 'total': len(steps), 'next': nxt, 'steps': steps,
            'rule': 'Do the steps in order, every one. Never claim a task or start the runner before `project-setup complete` succeeds.'}


def record(step, evidence, by='agent'):
    if step not in IDS:
        raise ValueError('Unknown step: ' + step + ' (steps: ' + ', '.join(IDS) + ')')
    st = STEPS[IDS.index(step)]
    if not st['record']:
        raise ValueError(f'Step {step} is checked automatically; do: ' + ' | '.join(st['do']))
    s = state() or init()
    for x in evaluate():
        if x['step'] == step:
            break
        if not x['ok']:
            raise ValueError(f'Finish step {x["step"]} first (steps run in order): ' + '; '.join(x['missing'][:3]))
    text = (evidence or '').strip()
    rule = st['record']
    if len(text) < rule['min']:
        raise ValueError(f'Evidence for {step} is too short ({len(text)} < {rule["min"]} characters): {rule["rule"]}')
    urls = {u.rstrip('.,;') for u in URL.findall(text) if not any(h in u.lower() for h in FAKE_HOSTS)}
    if len(urls) < rule.get('urls', 0):
        raise ValueError(f'Evidence for {step} needs at least {rule["urls"]} distinct real source URLs from your online research')
    s.setdefault('records', {})[step] = {'evidence': text[:6000], 'at': time.time(), 'by': by}
    if s.get('completed_at'):
        s['seal'] = _seal(s)  # after completion a new record updates the evidence; it never re-blocks running work
    save(s)
    return {'recorded': step}


def complete():
    s = state() or init()
    out = status()
    if out['done'] != out['total']:
        return {'complete': False, 'next': out['next'], 'done': out['done'], 'total': out['total']}
    s['completed_at'] = time.time(); s.pop('grandfathered', None); s['seal'] = _seal(s); save(s); _mark()
    try:
        from axonloop.core import lessons
        lessons.capture('Project setup completed: all ' + str(out['total']) + ' steps verified (' + VERSION + ').', 'workflow', tags='setup', confidence=0.5)
    except Exception:
        pass
    return {'complete': True, 'done': out['done'], 'total': out['total'], 'next': f'Run the project-run skill: {AX} answer next'}


def claude_root_block(name):
    AX = 'python .axonloop/axonloop.py'  # committed text: portable command, never this machine's interpreter path
    return (f'{MARK}\n## AxonLoop (managed section)\n'
            f'This project is run through AxonLoop. The rules are in [AGENTS.md](AGENTS.md); Claude Code also loads `.claude/CLAUDE.md`.\n\n'
            f'1. Every session starts with `{AX} project-setup status`.\n'
            f'2. While setup is incomplete, follow the **project-setup** skill step by step. Never skip, merge or reorder a step, '
            'and never claim a task or start the runner before `project-setup complete` succeeds.\n'
            f'3. After setup: `{AX} answer next`, then the **project-run** skill. Change the plan only through `axonloop.py project`.\n'
            '4. Anything AxonLoop does not cover: search online, then record it with `axonloop.py learn add`.\n'
            '5. On Windows, if `python` prints "Python was not found", use `py -3` in place of `python`.\n'
            '<!-- /axonloop:setup -->\n')


def fix():
    """Create or repair what the `instructions` and `register` steps check. Never removes user content."""
    from axonloop.core import registry; from axonloop.core import harness
    done = []
    c = ROOT / 'CLAUDE.md'
    name = ROOT.name
    if not c.is_file():
        c.write_text(f'# {name}\n\nProject notes for Claude Code. Add project-specific rules below the AxonLoop section.\n\n' + claude_root_block(name), encoding='utf-8')
        done.append('created CLAUDE.md')
    elif MARK not in c.read_text(encoding='utf-8', errors='replace'):
        with c.open('a', encoding='utf-8') as f:
            f.write('\n' + claude_root_block(name))
        done.append('added the AxonLoop section to CLAUDE.md (existing content kept)')
    r = harness.register_mcp(ROOT)
    if r in ('added', 'updated'):
        done.append('.mcp.json: axonloop server ' + r)
    if not registry.known(ROOT):
        registry.register(ROOT, name)
        done.append('registered in the machine registry')
    init()
    return {'fixed': done, 'next': f'{AX} configure --apply (settings and hooks), then {AX} project-setup status'}
