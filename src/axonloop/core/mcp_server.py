"""AxonLoop MCP server: JSON-RPC 2.0 over stdio (newline-delimited), standard library only.

Reads use the plan directly; every write runs the same `project`, `answer`, `findings`, `runner` and `learn` commands an agent would
run through axonloop.py, so validation, locking and events are identical. Nothing here edits plan.json.
"""
import json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path
from axonloop.paths import ROOT, P, VERSION, cli_argv, cli_env
from axonloop.core import analysis; from axonloop.core import lessons
from axonloop.core.task_manager import read, load, ENV, task_from, find_duplicate, stats, brief

PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
TOOLS = {}


class ToolError(Exception):
    pass


def tool(name, description, props=None, required=(), writes=False):
    def wrap(fn):
        TOOLS[name] = {'name': name, 'description': description, 'fn': fn,
                       'inputSchema': {'type': 'object', 'properties': props or {}, 'required': list(required), 'additionalProperties': False},
                       'annotations': {'readOnlyHint': not writes, 'destructiveHint': False, 'openWorldHint': False}}
        return fn
    return wrap


S = lambda d, **kw: {'type': 'string', 'description': d, **kw}
I = lambda d, **kw: {'type': 'integer', 'description': d, **kw}
B = lambda d: {'type': 'boolean', 'description': d}
A = lambda d, item=None: {'type': 'array', 'description': d, 'items': item or {'type': 'string'}}
TASK = {'type': 'object', 'description': 'Task: id, title, acceptance[], files[] required; deps[], phase, model, risk, priority, why optional.'}


def cli(*args, timeout=90):
    """Run an AxonLoop command for this project; returns parsed JSON (or {'output': text})."""
    r = subprocess.run(cli_argv(*args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise ToolError((r.stderr or r.stdout).strip()[-800:] or 'command failed')
    out = r.stdout.strip()
    try:
        return json.loads(out)
    except ValueError:
        return {'output': out}


def with_file(data, fn):
    """Write data as JSON to a scratch file for commands that take a file, run fn(path), clean up."""
    d = P / 'runtime/scratch'; d.mkdir(parents=True, exist_ok=True)
    f = d / ('mcp-' + uuid.uuid4().hex[:10] + '.json')
    f.write_text(json.dumps(data), encoding='utf-8')
    try:
        return fn(str(f))
    finally:
        f.unlink(missing_ok=True)


def need_id(s, i):
    if i not in s['tasks']:
        raise ToolError('Unknown task: ' + str(i))
    return s['tasks'][i]


def ins(s):
    from axonloop.core.insights import compute
    return compute(s, load(ENV))


# ---- Plan ------------------------------------------------------------------------------------------------------

@tool('plan_goal', 'Turn a goal into planned tasks. With tasks[]: validate and import them (dry_run to only check) and record the goal as a decision. Without tasks: return the plan context and the task template to fill.',
      {'goal': S('The goal in one or two sentences'), 'tasks': A('Task specs to import', TASK), 'dry_run': B('Validate only')}, ['goal'], writes=True)
def plan_goal(a):
    s = read(); goal = a['goal'].strip()
    if len(goal) < 5:
        raise ToolError('Describe the goal in at least 5 characters')
    if not a.get('tasks'):
        words = {w for w in re.findall(r'[a-z0-9]{4,}', goal.casefold())}
        near = [{'id': t['id'], 'title': t['title'], 'status': t['status']} for t in s['tasks'].values() if words & set(re.findall(r'[a-z0-9]{4,}', t['title'].casefold()))][:10]
        return {'goal': goal, 'counts': stats(s)['counts'], 'phases': sorted({t.get('phase') for t in s['tasks'].values()}), 'related_tasks': near,
                'template': {'id': 'FL-001', 'title': '...', 'acceptance': ['observable result'], 'files': ['src/area/'], 'deps': [], 'phase': 'implementation', 'model': 'sonnet', 'risk': 'normal'},
                'next': 'Call plan_goal again with tasks[]; keep tasks small, with disjoint files and real acceptance criteria.'}
    ids, dups = set(), []
    for x in a['tasks']:
        try:
            t = task_from(x)
        except (ValueError, KeyError) as exc:
            raise ToolError(f"Invalid task {x.get('id') if isinstance(x, dict) else '?'}: {exc}")
        if t['id'] in s['tasks'] or t['id'] in ids:
            raise ToolError('Duplicate task id: ' + t['id'])
        ids.add(t['id'])
        twin = find_duplicate(s['tasks'], t)
        if twin and x.get('allow_duplicate') is not True:
            dups.append([t['id'], twin])
    if dups:
        raise ToolError('Duplicates of existing tasks (merge, or set allow_duplicate with a reason in why): ' + json.dumps(dups))
    if a.get('dry_run'):
        return {'valid': True, 'count': len(a['tasks'])}
    res = with_file(a['tasks'], lambda f: cli('project', 'import', f))
    cli('project', 'decision', 'Goal: ' + goal[:1900], '--by', 'agent')
    return {'imported': res.get('count', len(a['tasks'])), 'ids': sorted(ids)}


@tool('split_task', 'Split one planned task into 2-10 parts; dependents move to the parts and the original is cancelled.',
      {'id': S('Task to split'), 'parts': A('Part specs (id, title, acceptance[], files[] required; deps default to the original\'s)', TASK)}, ['id', 'parts'], writes=True)
def split_task(a):
    return with_file(a['parts'], lambda f: cli('project', 'split', a['id'], f))


@tool('estimate', 'Effort estimate in agent-hours from task scope, calibrated by finished tasks. Omit ids for the whole plan.', {'ids': A('Task ids')})
def estimate(a):
    s = read()
    for i in a.get('ids') or []:
        need_id(s, i)
    return analysis.estimate(s, a.get('ids'))


@tool('critical_path', 'Longest chain of unfinished tasks, with effort.')
def critical_path(a):
    return analysis.critical_path(read())


@tool('forecast', 'Finish forecast from recent throughput and the critical path.', {'days': I('Look-back window in days (default 14)', minimum=1, maximum=90)})
def forecast(a):
    return analysis.forecast(read(), a.get('days', 14))


# ---- Organize --------------------------------------------------------------------------------------------------

@tool('prioritize', 'Suggest priorities (0-100) from what each task unblocks, the critical path and risk; apply=true writes them.', {'apply': B('Write the suggestions')}, writes=True)
def prioritize(a):
    sug = analysis.suggest_priorities(read())
    if a.get('apply') and sug:
        with_file({k: v['new'] for k, v in sug.items()}, lambda f: cli('project', 'priorities', f))
    return {'applied': bool(a.get('apply') and sug), 'changes': sug}


@tool('merge_duplicates', 'Find duplicate open tasks (same title or same words and files); apply=true merges each later duplicate into the earlier one.',
      {'apply': B('Merge them'), 'pairs': A('Explicit [keep, drop] pairs instead of detected ones', A('Two task ids'))}, writes=True)
def merge_duplicates(a):
    s = read(); pairs = a.get('pairs')
    if not pairs:
        pairs, seen = [], {}
        for t in sorted(s['tasks'].values(), key=lambda t: t.get('created', '')):
            if t['status'] == 'cancelled':
                continue
            twin = find_duplicate({k: v for k, v in seen.items()}, t)
            if twin:
                pairs.append([twin, t['id']])
            else:
                seen[t['id']] = t
    done, skipped = [], []
    for keep, drop in pairs:
        if not a.get('apply'):
            continue
        try:
            cli('project', 'merge', keep, drop); done.append([keep, drop])
        except ToolError as exc:
            skipped.append({'pair': [keep, drop], 'why': str(exc)[:200]})
    return {'duplicates': pairs, 'merged': done, 'skipped': skipped, 'applied': bool(a.get('apply'))}


@tool('rephase', 'Move tasks to another phase.', {'moves': A('Moves', {'type': 'object', 'properties': {'id': S('Task id'), 'phase': S('New phase')}, 'required': ['id', 'phase']})}, ['moves'], writes=True)
def rephase(a):
    for m in a['moves']:
        cli('project', 'rephase', m['id'], m['phase'])
    return {'moved': len(a['moves'])}


@tool('assign', 'Set the model tier (haiku, sonnet, opus) of planned or blocked tasks.', {'assignments': A('Assignments', {'type': 'object', 'properties': {'id': S('Task id'), 'model': S('Model tier', enum=['haiku', 'sonnet', 'opus'])}, 'required': ['id', 'model']})}, ['assignments'], writes=True)
def assign(a):
    for m in a['assignments']:
        cli('project', 'assign', m['id'], m['model'])
    return {'assigned': len(a['assignments'])}


@tool('review_backlog', 'Tasks waiting for review: age, passing and failing reviews, what each needs next.')
def review_backlog(a):
    return analysis.review_backlog(read(), load(ENV))


@tool('next_work', 'Prioritized queue to start without asking the owner: reviews (first when over the cap), stale recovery, self-fixable blockers, ready tasks; each with a reason, plus a parallel batch size.', {'limit': I('Max items')})
def next_work_tool(a):
    from axonloop.core.task_manager import next_work
    return next_work(read(), limit=int(a.get('limit', 10)))


# ---- Fix -------------------------------------------------------------------------------------------------------

@tool('triage_findings', 'List open findings; or triage (confirm/dismiss, optionally with a fix task) or verify one.',
      {'id': S('Finding id'), 'action': S('triage or verify', enum=['triage', 'verify']), 'reviewer': S('Reviewer (not the task owner)'), 'verdict': S('confirm or dismiss', enum=['confirm', 'dismiss']),
       'evidence': S('Evidence'), 'fix': TASK}, writes=True)
def triage_findings(a):
    if not a.get('id'):
        return [{k: f[k] for k in ('id', 'title', 'severity', 'status', 'tasks', 'source', 'fix_task')} for f in read()['findings'].values() if f['status'] not in ('verified', 'dismissed')]
    if a.get('action') == 'verify':
        return cli('findings', 'verify', a['id'], a.get('reviewer', ''), a.get('evidence', ''))
    if not (a.get('reviewer') and a.get('verdict') and a.get('evidence')):
        raise ToolError('triage needs reviewer, verdict and evidence')
    args = ['findings', 'triage', a['id'], a['reviewer'], a['verdict'], a['evidence']]
    if a.get('fix'):
        return with_file(a['fix'], lambda f: cli(*args, '--fix', f))
    return cli(*args)


@tool('resolve_blockers', 'List blocked tasks by kind with what each needs; or unblock one with a resolution. Owner-only kinds (owner-decision, credentials, external) need by=owner.',
      {'id': S('Task to unblock'), 'resolution': S('What changed'), 'by': S('Who resolves it (owner or agent)', enum=['owner', 'agent'])}, writes=True)
def resolve_blockers(a):
    s = read()
    if not a.get('id'):
        rows = []
        for t in s['tasks'].values():
            if t['status'] == 'blocked':
                b = next((x for x in reversed(t['blockers']) if not x.get('resolved')), None) or {}
                kind = b.get('kind', 'dependency')
                rows.append({'id': t['id'], 'title': t['title'], 'kind': kind, 'reason': b.get('reason'), 'fix': b.get('fix'),
                             'needs': 'the owner (ask/answer)' if kind in ('owner-decision', 'credentials', 'external') else 'its fix task to finish' if b.get('fix') and s['tasks'].get(b['fix'], {}).get('status') != 'done' else 'unblock now'})
        return rows
    t = need_id(s, a['id'])
    owner_only = any(not b.get('resolved') and b.get('kind') in ('owner-decision', 'credentials', 'external') for b in t['blockers'])
    if owner_only and a.get('by') != 'owner':
        raise ToolError('This blocker needs the owner: ask with the ask tool, or pass by=owner when the owner has decided')
    if not a.get('resolution'):
        raise ToolError('resolution is required')
    return cli('project', 'unblock', a['id'], a['resolution'])


@tool('recover_stale', 'Find tasks stuck running or in review; apply=true returns stale running tasks to planned (their lease is dropped).', {'apply': B('Recover stale running tasks'), 'ids': A('Only these tasks')}, writes=True)
def recover_stale(a):
    stale = ins(read())['stale']; done = []
    if a.get('apply'):
        for x in stale:
            if x['status'] == 'running' and (not a.get('ids') or x['id'] in a['ids']):
                cli('project', 'recover', x['id'], f"stale for {x['hours']}h"); done.append(x['id'])
    return {'stale': stale, 'recovered': done, 'note': 'Stale review tasks need a reviewer, not a recovery.'}


@tool('doctor_fix', 'Run the health check; apply=true makes the safe repairs (regenerate settings and hooks, register this MCP server).', {'apply': B('Apply safe repairs')}, writes=True)
def doctor_fix(a):
    def doctor():
        r = subprocess.run(cli_argv('doctor'), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=90)
        try:
            return json.loads(r.stdout)
        except ValueError:
            raise ToolError((r.stderr or r.stdout)[-500:])
    before = doctor(); fixed = []
    safe = [p for p in before['problems'] if p['check'] in ('autonomy', 'hooks', 'permissions') and p['level'] != 'info']
    if a.get('apply'):
        from axonloop.core import harness
        if not harness.is_source_repo(ROOT):
            r = harness.register_mcp(ROOT)
            if r in ('added', 'updated'):
                fixed.append('registered MCP server in .mcp.json')
        if safe:
            cli('configure', '--apply'); fixed.append('regenerated .claude/settings.json from policy')
    after = doctor() if fixed else before
    return {'fixed': fixed, 'remaining': [p for p in after['problems'] if p['level'] != 'info'], 'safe_fixable': len(safe), 'ok': after['ok']}


# ---- Analyze ---------------------------------------------------------------------------------------------------

@tool('health', 'Plan health: progress, warnings, stale work, review backlog, duplicates, critical path.')
def health(a):
    h = ins(read())
    return {k: h[k] for k in ('progress', 'warnings', 'stale', 'review_backlog', 'review_limit', 'duplicates', 'bottlenecks', 'ready')} | {'critical_path': h['critical_path'][:15]}


@tool('risks', 'Ranked risks: stale work, owner waits, review backlog, failing tests, open findings, bottlenecks.')
def risks(a):
    return analysis.risks(read(), load(ENV))


@tool('bottlenecks', 'Unfinished tasks that hold up the most other tasks.')
def bottlenecks(a):
    return analysis.bottlenecks(read())


@tool('velocity', 'Throughput, cycle and review time over a window.', {'days': I('Window in days (default 14)', minimum=1, maximum=90)})
def velocity(a):
    return analysis.velocity(read(), a.get('days', 14))


@tool('drift', 'Where the plan and reality disagree: done without commit, stale tests, changes outside any open task.')
def drift(a):
    return analysis.drift(read(), ROOT, load(ENV))


@tool('report', 'A short markdown status report: progress, forecast, risks, critical path, latest decisions.')
def report(a):
    return analysis.report(read(), ROOT, load(ENV))


# ---- Search and notes ------------------------------------------------------------------------------------------

SKIP_DIRS = {'.git', 'node_modules', 'target', 'dist', 'build', '.venv', 'venv', '__pycache__', '.next', 'coverage', 'vendor'}
GLOBS = ['!.git', '!.axonloop/runtime', '!.axonloop/logs', '!.axonloop/backups', '!.axonloop/archive', '!node_modules', '!target', '!*.lock', '!package-lock.json']


def grep(query, files, limit):
    """Matching lines as {file, line, text}. ripgrep when installed, otherwise a Python walk."""
    out = []
    rg = shutil.which('rg')
    if rg:
        cmd = [rg, '--line-number', '--no-heading', '--fixed-strings', '--smart-case', '--max-count', '5', '--max-columns', '200', '--max-filesize', '1M']
        for g in GLOBS:
            cmd += ['--glob', g]
        r = subprocess.run([*cmd, '--', query, *files], cwd=ROOT, capture_output=True, text=True, timeout=30, encoding='utf-8', errors='replace')
        for line in r.stdout.splitlines():
            m = re.match(r'^(.*?):(\d+):(.*)$', line)
            if m:
                out.append({'file': m.group(1).replace('\\', '/'), 'line': int(m.group(2)), 'text': m.group(3).strip()[:200]})
                if len(out) >= limit:
                    break
        return out
    q = query.casefold()
    for start in files:
        base = ROOT / start
        walk = [(base.parent, [], [base.name])] if base.is_file() else os.walk(base)
        for dirpath, dirs, names in walk:
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (Path(dirpath) / d).is_symlink() and not (Path(dirpath).name == '.axonloop' and d in ('runtime', 'logs', 'backups', 'archive'))]
            for n in names:
                f = Path(dirpath) / n
                try:
                    if f.is_symlink() or f.stat().st_size > 1_000_000 or n.endswith(('.lock', '.png', '.jpg', '.zip', '.pyc', '.db', '.woff2', '.exe')):
                        continue
                    hits = 0
                    for i, line in enumerate(f.read_text(encoding='utf-8', errors='ignore').splitlines(), 1):
                        if q in line.casefold():
                            out.append({'file': f.relative_to(ROOT).as_posix(), 'line': i, 'text': line.strip()[:200]}); hits += 1
                            if hits >= 5 or len(out) >= limit:
                                break
                except OSError:
                    continue
                if len(out) >= limit:
                    return out
    return out


NOTES = P / 'project/research.jsonl'


@tool('search', 'Search the plan (tasks, decisions, findings, notes), the docs, and the code. scope: any of plan, docs, code.',
      {'query': S('Text to find (literal, case-insensitive)'), 'scope': A('plan, docs, code (default: all)', {'type': 'string', 'enum': ['plan', 'docs', 'code']}), 'limit': I('Max results per scope (default 20)', minimum=1, maximum=100)}, ['query'])
def search(a):
    q = a['query'].strip(); scope = a.get('scope') or ['plan', 'docs', 'code']; limit = a.get('limit', 20)
    if len(q) < 2:
        raise ToolError('Query too short')
    out, cq = {}, q.casefold()
    if 'plan' in scope:
        s = read(); hits = []
        for t in s['tasks'].values():
            blob = ' '.join([t['id'], t['title'], t.get('description', ''), t.get('why', ''), ' '.join(t['files']), ' '.join(t['acceptance'])]).casefold()
            if cq in blob:
                hits.append({'kind': 'task', 'id': t['id'], 'title': t['title'], 'status': t['status']})
        hits += [{'kind': 'decision', 'text': d['text'][:200], 'at': d['at']} for d in s['decisions'] if cq in d['text'].casefold()]
        hits += [{'kind': 'finding', 'id': f['id'], 'title': f['title'], 'status': f['status']} for f in s['findings'].values() if cq in (f['title'] + f['evidence']).casefold()]
        hits += [{'kind': 'note', **n} for n in _notes() if cq in (n['topic'] + n['text']).casefold()]
        out['plan'] = hits[:limit]
    if 'docs' in scope:
        files = [f for f in ('.axonloop/docs', 'docs', 'README.md', 'AGENTS.md', 'CLAUDE.md', '.claude/CLAUDE.md', '.claude/agents', '.claude/skills') if (ROOT / f).exists()]
        out['docs'] = [h for h in grep(q, files, limit * 3) if h['file'].endswith(('.md', '.txt', '.rst'))][:limit] if files else []
    if 'code' in scope:
        out['code'] = [h for h in grep(q, ['.'], limit * 3) if not h['file'].endswith('.md')][:limit]
        out['engine'] = 'rg' if shutil.which('rg') else 'python'
    return out


def _notes():
    try:
        return [json.loads(l) for l in NOTES.read_text(encoding='utf-8').splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


@tool('research_note', 'Keep research findings: action=add stores a note (topic, text, sources, tasks); action=list returns notes, optionally filtered.',
      {'action': S('add or list', enum=['add', 'list']), 'topic': S('Short topic'), 'text': S('The finding'), 'sources': A('URLs or file paths'), 'tasks': A('Related task ids'), 'q': S('Filter text for list'), 'limit': I('Max notes for list', minimum=1, maximum=100)}, ['action'], writes=True)
def research_note(a):
    if a['action'] == 'list':
        q = (a.get('q') or '').casefold(); notes = [n for n in _notes() if not q or q in (n['topic'] + n['text']).casefold() or q in ' '.join(n.get('tasks', [])).casefold()]
        return notes[-a.get('limit', 30):][::-1]
    if not (a.get('topic') and a.get('text')):
        raise ToolError('add needs topic and text')
    s = read()
    for i in a.get('tasks') or []:
        need_id(s, i)
    n = {'id': 'N-' + uuid.uuid4().hex[:8], 'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'topic': a['topic'][:200], 'text': a['text'][:4000], 'sources': (a.get('sources') or [])[:10], 'tasks': a.get('tasks') or []}
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    with open(NOTES, 'a', encoding='utf-8') as f:
        f.write(json.dumps(n, ensure_ascii=False) + '\n')
    return {'added': n['id']}


# ---- Lessons ---------------------------------------------------------------------------------------------------

CAT = S('Lesson category', enum=list(lessons.CATEGORIES))


@tool('learn_add', 'Record a short lesson with a required category (workflow, owner-style, project, structure, errors, testing, performance, tooling). The same lesson again raises its confidence.',
      {'text': S('The lesson, at most 300 characters'), 'category': CAT, 'tags': S('Comma-separated tags'), 'kind': S('worked, failed or convention', enum=list(lessons.KINDS)), 'task': S('Related task id'), 'confidence': {'type': 'number', 'minimum': 0, 'maximum': 1}}, ['text', 'category'], writes=True)
def learn_add(a):
    try:
        return lessons.add(a['text'], a['category'], a.get('tags', ''), a.get('kind', 'convention'), a.get('task'), a.get('confidence', 0.6))
    except ValueError as exc:
        raise ToolError(str(exc))


@tool('learn_list', 'Most relevant lessons, by category and tags, highest confidence first (cheap: load at claim time).', {'category': CAT, 'tags': S('Comma-separated tags'), 'limit': I('Max lessons (default 5)', minimum=1, maximum=50)})
def learn_list(a):
    try:
        return lessons.listing(a.get('tags', ''), a.get('category'), a.get('limit', 5))
    except ValueError as exc:
        raise ToolError(str(exc))


@tool('learn_summary', 'Per-category lesson counts, 1-3 summary lines and trend (cached).', {'refresh': B('Recompute now')})
def learn_summary(a):
    return lessons.summary(bool(a.get('refresh')))


@tool('learn_distill', 'Repeated or confident lessons per category: candidates to fold into skills, agents or AGENTS.md.', {'category': CAT, 'min': I('Minimum confirmations (default 2)', minimum=1, maximum=20)})
def learn_distill(a):
    return lessons.distill(a.get('min', 2), a.get('category'))


# ---- Runner, owner, lifecycle ----------------------------------------------------------------------------------

@tool('runner', 'Control unattended runs: start (optionally on focus tasks), stop, or status.',
      {'action': S('start, stop or status', enum=['start', 'stop', 'status']), 'runtime': S('claude or codex', enum=['claude', 'codex']), 'focus': A('Task ids to start with')}, ['action'], writes=True)
def runner(a):
    args = ['runner', a['action']]
    if a['action'] == 'start':
        args += ['--runtime', a.get('runtime', 'claude')]
        s = read()
        for i in a.get('focus') or []:
            need_id(s, i)
        if a.get('focus'):
            args += ['--focus', ','.join(a['focus'])]
    return cli(*args)


@tool('ask', 'Ask the owner a structured question (2-4 options and a recommendation); linked tasks should be blocked with kind owner-decision.',
      {'question': S('The question'), 'options': A('2 to 4 options'), 'recommend': I('Index of the recommended option', minimum=0), 'tasks': A('Task ids waiting on the answer'), 'context': S('Why it matters')}, ['question', 'options', 'recommend'], writes=True)
def ask(a):
    args = ['project', 'ask', a['question']]
    for o in a['options']:
        args += ['--option', o]
    args += ['--recommend', str(a['recommend'])]
    if a.get('tasks'):
        args += ['--task', ','.join(a['tasks'])]
    if a.get('context'):
        args += ['--context', a['context']]
    return cli(*args, '--by', 'agent')


@tool('answer', 'Answer an open question by choice index and/or text. Records a decision and unblocks the linked tasks.',
      {'id': S('Question id'), 'choice': I('Option index', minimum=0), 'text': S('Free-text answer'), 'by': S('owner or agent (default agent)', enum=['owner', 'agent'])}, ['id'], writes=True)
def answer(a):
    args = ['project', 'answer', a['id'], '--by', a.get('by', 'agent')]
    if a.get('choice') is not None:
        args += ['--choice', str(a['choice'])]
    if a.get('text'):
        args += ['--text', a['text']]
    return cli(*args)


@tool('task_start', 'Claim a ready task. Returns the lease needed by task_finish, the task and its lessons.', {'id': S('Task id'), 'owner': S('Agent name')}, ['id', 'owner'], writes=True)
def task_start(a):
    r = cli('project', 'claim', a['id'], a['owner']); s = read(); t = need_id(s, a['id'])
    tags = [t.get('phase') or '', *re.findall(r'[a-z0-9]{3,}', t['title'].casefold())[:6]]
    return {'lease': r['lease'], 'task': brief(s, t), 'lessons': lessons.listing(','.join(tags), None, 5)}


@tool('task_finish', 'Finish work under a lease: outcome submit (evidence required, goes to review), release, or block (reason, kind, and fix task for dependency blocks).',
      {'id': S('Task id'), 'lease': S('Lease from task_start'), 'outcome': S('submit, release or block', enum=['submit', 'release', 'block']), 'evidence': S('What was done and how it was verified'),
       'reason': S('Why released or blocked'), 'kind': S('Blocker kind', enum=['dependency', 'owner-decision', 'credentials', 'capacity', 'external']), 'fix': S('Task that resolves a dependency block')}, ['id', 'lease'], writes=True)
def task_finish(a):
    o = a.get('outcome', 'submit')
    if o == 'submit':
        return cli('project', 'submit', a['id'], a['lease'], a.get('evidence', ''))
    if o == 'release':
        return cli('project', 'release', a['id'], a['lease'], a.get('reason', 'released'))
    args = ['project', 'block', a['id'], a['lease'], a.get('reason', ''), '--kind', a.get('kind', 'dependency')]
    if a.get('fix'):
        args += ['--fix', a['fix']]
    return cli(*args)


# ---- Protocol --------------------------------------------------------------------------------------------------

def result_text(obj):
    text = json.dumps(obj, ensure_ascii=False, separators=(',', ':'), default=str)
    return text if len(text) <= 60000 else text[:60000] + '... [truncated; narrow the request]'


def call_tool(name, args):
    t = TOOLS.get(name)
    if not t:
        raise KeyError(name)
    try:
        return {'content': [{'type': 'text', 'text': result_text(t['fn'](args or {}))}], 'isError': False}
    except ToolError as exc:
        return {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        return {'content': [{'type': 'text', 'text': f'{type(exc).__name__}: {exc}'[:800]}], 'isError': True}


def check_args(t, args):
    sch = t['inputSchema']
    if not isinstance(args, dict):
        return 'arguments must be an object'
    missing = [k for k in sch['required'] if k not in args]
    unknown = [k for k in args if k not in sch['properties']]
    return ('missing: ' + ', '.join(missing)) if missing else ('unknown: ' + ', '.join(unknown)) if unknown else None


def handle(msg):
    """One JSON-RPC request or notification -> response dict, or None for notifications."""
    mid, method, params = msg.get('id'), msg.get('method'), msg.get('params') or {}
    ok = lambda r: {'jsonrpc': '2.0', 'id': mid, 'result': r}
    err = lambda c, m: {'jsonrpc': '2.0', 'id': mid, 'error': {'code': c, 'message': m}}
    if mid is None and method:
        return None
    if method == 'initialize':
        want = params.get('protocolVersion')
        return ok({'protocolVersion': want if want in PROTOCOLS else PROTOCOLS[0], 'capabilities': {'tools': {'listChanged': False}},
                   'serverInfo': {'name': 'axonloop', 'version': VERSION},
                   'instructions': 'AxonLoop plan, organize, fix and analyze tools for this project. Writes go through the same validated commands as axonloop.py; never edit plan.json.'})
    if method == 'ping':
        return ok({})
    if method == 'tools/list':
        return ok({'tools': [{k: v for k, v in t.items() if k != 'fn'} for t in TOOLS.values()]})
    if method == 'tools/call':
        t = TOOLS.get(params.get('name'))
        if not t:
            return err(-32602, 'Unknown tool: ' + str(params.get('name')))
        bad = check_args(t, params.get('arguments') or {})
        if bad:
            return err(-32602, 'Invalid arguments: ' + bad)
        return ok(call_tool(params['name'], params.get('arguments') or {}))
    return err(-32601, 'Method not found: ' + str(method))


def serve(stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for stream in (stdin, stdout):
        try:
            stream.reconfigure(encoding='utf-8', **({'newline': '\n'} if stream is stdout else {}))
        except (AttributeError, ValueError):
            pass
    for line in stdin:
        line = line.strip().lstrip('﻿')
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            if isinstance(msg, list):
                rs = [r for r in (handle(m) for m in msg if isinstance(m, dict)) if r]
                reply = rs or None
            elif isinstance(msg, dict):
                try:
                    reply = handle(msg)
                except Exception as exc:  # a tool bug must not kill the server
                    reply = {'jsonrpc': '2.0', 'id': msg.get('id'), 'error': {'code': -32603, 'message': type(exc).__name__ + ': ' + str(exc)[:300]}}
            else:
                reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + '\n'); stdout.flush()
