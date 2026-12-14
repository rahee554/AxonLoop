"""Read-only plan analysis for the MCP tools: estimates, forecast, velocity, risks, drift, review backlog, report.

Pure functions over a loaded plan (`project.read()`), so they never write and are easy to test.
"""
import datetime, subprocess, time

OPEN = ('planned', 'running', 'review', 'blocked')
RISK_POINTS = {'normal': 0, 'high': 2, 'critical': 4}
DEFAULT_HOURS_PER_POINT = 0.5


def _t(v):
    try:
        return datetime.datetime.fromisoformat(v).timestamp()
    except (TypeError, ValueError):
        return None


def _hours(a, b):
    x, y = _t(a), _t(b)
    return None if x is None or y is None or y < x else (y - x) / 3600


def points(t):
    """Relative size of a task from its declared scope: files, acceptance criteria, risk and model."""
    return round(1 + 0.5 * min(len(t.get('files', [])), 8) + 0.5 * min(len(t.get('acceptance', [])), 8) + RISK_POINTS.get(t.get('risk', 'normal'), 0) + (1 if t.get('model') == 'opus' else 0), 1)


def hours_per_point(s):
    """Calibrated from finished tasks (claim to done); a default until three tasks have finished."""
    xs = []
    for t in s['tasks'].values():
        h = _hours(t.get('started_at'), t.get('finished_at'))
        if t['status'] == 'done' and h is not None and h > 0:
            xs.append(h / points(t))
    return (sorted(xs)[len(xs) // 2], len(xs)) if len(xs) >= 3 else (DEFAULT_HOURS_PER_POINT, len(xs))


def _remaining_share(t):
    return {'planned': 1.0, 'blocked': 1.0, 'running': 0.5, 'review': 0.2}.get(t['status'], 0.0)


def estimate(s, ids=None):
    hpp, basis = hours_per_point(s)
    tasks = [s['tasks'][i] for i in ids] if ids else [t for t in s['tasks'].values() if t['status'] != 'cancelled']
    rows, by_phase, remaining = [], {}, 0.0
    for t in tasks:
        p = points(t); share = _remaining_share(t); h = round(p * hpp, 1)
        rows.append({'id': t['id'], 'title': t['title'], 'status': t['status'], 'points': p, 'hours': h})
        if t['status'] in OPEN:
            rem = p * hpp * share; remaining += rem
            by_phase[t.get('phase') or 'implementation'] = round(by_phase.get(t.get('phase') or 'implementation', 0) + rem, 1)
    return {'hours_per_point': round(hpp, 2), 'calibrated_from': basis, 'remaining_hours': round(remaining, 1), 'remaining_by_phase': by_phase,
            'tasks': rows[:200], 'note': 'Effort in agent-hours from scope size; calibrated from finished tasks once three exist.'}


def critical_path(s):
    from axonloop.core.insights import critical_path as cp
    hpp, _ = hours_per_point(s)
    ids = cp(s['tasks'])
    rows = [{'id': i, 'title': s['tasks'][i]['title'], 'status': s['tasks'][i]['status'], 'points': points(s['tasks'][i])} for i in ids]
    return {'path': rows, 'length': len(rows), 'hours': round(sum(r['points'] * _remaining_share(s['tasks'][r['id']]) for r in rows) * hpp, 1)}


def velocity(s, days=14):
    now = time.time(); cut = now - days * 86400
    done = [t for t in s['tasks'].values() if t['status'] == 'done' and (_t(t.get('finished_at')) or 0) >= cut]
    buckets = {}
    for t in done:
        d = datetime.datetime.fromtimestamp(_t(t['finished_at'])).strftime('%Y-%m-%d')
        buckets[d] = buckets.get(d, 0) + 1
    cycle = [h for h in (_hours(t.get('started_at'), t.get('finished_at')) for t in done) if h is not None]
    review = [h for h in (_hours(t.get('submitted_at'), t.get('finished_at')) for t in done) if h is not None]
    by_model = {}
    for t in done:
        by_model[t['model']] = by_model.get(t['model'], 0) + 1
    first = min((_t(t.get('created')) or now for t in s['tasks'].values()), default=now)
    span = max(1.0, min(days, (now - first) / 86400))
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None
    return {'days': days, 'completed': len(done), 'per_day': round(len(done) / span, 2), 'daily': dict(sorted(buckets.items())),
            'avg_cycle_hours': avg(cycle), 'avg_review_hours': avg(review), 'by_model': by_model}


def forecast(s, days=14):
    v = velocity(s, days); e = estimate(s); cp = critical_path(s)
    open_n = sum(t['status'] in OPEN for t in s['tasks'].values())
    per_day = v['per_day']
    eta_days = round(open_n / per_day, 1) if per_day > 0 else None
    # The critical path is a floor: nothing finishes before its chain does, however many agents run in parallel.
    floor_days = round(cp['hours'] / 8, 1)
    when = (datetime.date.today() + datetime.timedelta(days=max(eta_days or 0, floor_days))).isoformat() if eta_days is not None else None
    return {'open_tasks': open_n, 'tasks_per_day': per_day, 'eta_days_by_throughput': eta_days, 'critical_path_floor_days': floor_days,
            'estimated_finish': when, 'remaining_hours': e['remaining_hours'], 'confidence': 'medium' if v['completed'] >= 5 else 'low',
            'note': 'Throughput over the last %d days; with fewer than 5 finished tasks treat it as a rough guide.' % days}


def bottlenecks(s):
    ts = s['tasks']; waits = {}
    for t in ts.values():
        if t['status'] in ('planned', 'blocked'):
            for d in t['deps']:
                if d in ts and ts[d]['status'] != 'done':
                    waits.setdefault(d, []).append(t['id'])
    rows = [{'id': k, 'title': ts[k]['title'], 'status': ts[k]['status'], 'owner': ts[k].get('owner'), 'unblocks': len(v), 'waiting': v[:10]} for k, v in waits.items()]
    return sorted(rows, key=lambda r: -r['unblocks'])[:10]


def risks(s, policy=None):
    from axonloop.core.insights import compute
    ins = compute(s, policy or {}); ts = s['tasks']; out = []
    add = lambda level, kind, detail, tasks=(): out.append({'level': level, 'kind': kind, 'detail': detail, 'tasks': list(tasks)[:10]})
    hi = [t['id'] for t in ts.values() if t['status'] in OPEN and t.get('risk') in ('high', 'critical')]
    if hi:
        add('medium', 'high-risk-work', f'{len(hi)} open task(s) are high or critical risk and need more reviewers.', hi)
    if ins['stale']:
        add('high', 'stale-work', f"{len(ins['stale'])} task(s) have not moved for a long time.", [x['id'] for x in ins['stale']])
    owner = [t['id'] for t in ts.values() if t['status'] == 'blocked' and any(not b.get('resolved') and b.get('kind') in ('owner-decision', 'credentials', 'external') for b in t['blockers'])]
    if owner:
        add('high', 'waiting-on-owner', f'{len(owner)} task(s) wait for a decision, credentials or an external step.', owner)
    if ins['review_backlog'] > ins['review_limit']:
        add('high', 'review-backlog', f"Review backlog {ins['review_backlog']} exceeds the limit {ins['review_limit']}; new claims are refused.")
    bad = [x['id'] for x in s['tests'].values() if x['runs'] and x['runs'][-1]['status'] != 'pass']
    if bad:
        add('high', 'failing-tests', f'{len(bad)} registered test(s) are failing or stale.', bad)
    openf = [f['id'] for f in s['findings'].values() if f['status'] not in ('verified', 'dismissed')]
    if openf:
        add('medium', 'open-findings', f'{len(openf)} finding(s) are not yet verified.', openf)
    for b in bottlenecks(s)[:3]:
        if b['unblocks'] >= 3:
            add('medium', 'bottleneck', f"{b['id']} holds up {b['unblocks']} tasks.", [b['id']])
    if ins['duplicates']:
        add('low', 'duplicates', f"{len(ins['duplicates'])} possible duplicate task pair(s).", [x for p in ins['duplicates'] for x in p])
    untested = [t['id'] for t in ts.values() if t['status'] in ('planned', 'running', 'review') and not any(t['id'] in x['tasks'] for x in s['tests'].values())]
    if untested and s['tests']:
        add('low', 'no-test', f'{len(untested)} open task(s) have no registered test.', untested)
    order = {'high': 0, 'medium': 1, 'low': 2}
    return sorted(out, key=lambda r: order[r['level']])


def review_backlog(s, policy=None):
    quorum = (policy or {}).get('review_quorum', {'low': 0, 'normal': 1, 'high': 2, 'critical': 3}); now = time.time(); rows = []
    for t in s['tasks'].values():
        if t['status'] != 'review':
            continue
        latest = {r['reviewer']: r for r in t['reviews']}
        need = quorum.get(t.get('risk', 'normal'), 1)
        passed = [k for k, r in latest.items() if r['verdict'] == 'pass']
        failed = [k for k, r in latest.items() if r['verdict'] == 'fail']
        sub = _t(t.get('submitted_at'))
        rows.append({'id': t['id'], 'title': t['title'], 'risk': t.get('risk'), 'owner': t.get('owner'), 'age_hours': round((now - sub) / 3600, 1) if sub else None,
                     'passed': passed, 'failed': failed, 'needed': need, 'missing': max(0, need - len(passed)),
                     'next': 'reopen (a review failed)' if failed else ('complete' if len(passed) >= need else f'{need - len(passed)} more passing review(s) from someone other than {t.get("owner")}')})
    return sorted(rows, key=lambda r: -(r['age_hours'] or 0))


def drift(s, root, policy=None):
    """Where the plan and reality disagree: finished work without a commit, stale tests, files changed outside any open task."""
    out = []
    committed = {i for c in s['commits'] for i in c['tasks']}
    nocommit = [t['id'] for t in s['tasks'].values() if t['status'] == 'done' and t['id'] not in committed]
    if nocommit:
        out.append({'kind': 'done-without-commit', 'detail': f'{len(nocommit)} done task(s) have no recorded commit.', 'tasks': nocommit[:20]})
    try:
        from axonloop.core.quality_gate import digest
        stale = []
        for x in s['tests'].values():
            if x['runs'] and x['runs'][-1].get('fingerprint') != digest(x['paths']):
                stale.append(x['id'])
        if stale:
            out.append({'kind': 'stale-tests', 'detail': 'Files changed after these tests last ran.', 'tests': stale[:20]})
    except Exception:
        pass
    owned = [f.replace('\\', '/').rstrip('/').casefold() for t in s['tasks'].values() if t['status'] in OPEN for f in t['files']]
    try:
        r = subprocess.run(['git', 'status', '--porcelain'], cwd=root, capture_output=True, text=True, timeout=15)
        changed = [l[3:].strip().strip('"').replace('\\', '/') for l in r.stdout.splitlines() if l.strip()]
    except (OSError, subprocess.SubprocessError):
        changed = []
    stray = [p for p in changed if not p.startswith(('.axonloop/', '.claude/')) and p not in ('AGENTS.md', 'CLAUDE.md', '.mcp.json')
             and not any(o in ('.', '*') or p.casefold() == o or p.casefold().startswith(o + '/') or o.startswith(p.casefold().rstrip('/') + '/') for o in owned)]
    if stray:
        out.append({'kind': 'changes-outside-plan', 'detail': f'{len(stray)} changed file(s) belong to no open task.', 'files': stray[:30]})
    from axonloop.core.insights import compute
    for x in compute(s, policy or {})['stale']:
        out.append({'kind': 'stale-' + x['status'], 'detail': f"{x['id']} has been {x['status']} for {x['hours']}h.", 'tasks': [x['id']]})
    return out


def suggest_priorities(s):
    """Priority 0..100 per open task from what it unblocks, the critical path and risk. Returns {id: {old, new, why}} for changes only."""
    from axonloop.core.insights import critical_path as cp
    ts = s['tasks']; crit = set(cp(ts)); unblocks = {}
    for t in ts.values():
        if t['status'] in OPEN:
            for d in t['deps']:
                unblocks[d] = unblocks.get(d, 0) + 1
    out = {}
    for t in ts.values():
        if t['status'] not in OPEN:
            continue
        p, why = 50, []
        if unblocks.get(t['id']):
            p += min(20, 5 * unblocks[t['id']]); why.append(f"unblocks {unblocks[t['id']]}")
        if t['id'] in crit:
            p += 15; why.append('critical path')
        if t.get('risk') in ('high', 'critical'):
            p += 5; why.append('risk')
        if t['status'] == 'review':
            p += 5; why.append('finish what is in review')
        if t['status'] == 'blocked':
            p -= 15; why.append('blocked')
        p = max(0, min(100, p))
        if p != t.get('priority', 50):
            out[t['id']] = {'old': t.get('priority', 50), 'new': p, 'why': ', '.join(why) or 'baseline'}
    return out


def report(s, root, policy=None):
    from axonloop.core.insights import compute
    ins = compute(s, policy or {}); c = {k: sum(t['status'] == k for t in s['tasks'].values()) for k in ('planned', 'running', 'review', 'blocked', 'done', 'cancelled')}
    f = forecast(s); rk = risks(s, policy)[:5]; v = velocity(s)
    lines = [f"# {s['project'].get('name', 'Project')} status", '',
             f"Progress: {ins['progress']['done']}/{ins['progress']['total']} tasks ({ins['progress']['percent']}%). Ready now: {ins['ready']}. In review: {c['review']}. Running: {c['running']}. Blocked: {c['blocked']}.", '',
             f"Forecast: {f['open_tasks']} open; about {v['per_day']} tasks/day; estimated finish {f['estimated_finish'] or 'unknown (nothing finished yet)'} ({f['confidence']} confidence).", '']
    if rk:
        lines += ['## Risks'] + [f"- [{r['level']}] {r['detail']}" for r in rk] + ['']
    if ins['warnings']:
        lines += ['## Plan health'] + [f'- {w}' for w in ins['warnings']] + ['']
    cp = critical_path(s)
    if cp['path']:
        lines += ['## Critical path (' + str(cp['length']) + ' tasks, about ' + str(cp['hours']) + 'h)'] + [f"- {r['id']} ({r['status']}): {r['title']}" for r in cp['path'][:8]] + ['']
    d = s['decisions'][-5:]
    if d:
        lines += ['## Latest decisions'] + [f"- {x['text'][:160]}" for x in d]
    return {'markdown': '\n'.join(lines), 'counts': c, 'progress': ins['progress']}
