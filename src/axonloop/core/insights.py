"""Plan health computed from the task store: stale work, review backlog, critical path, duplicates.

Pure functions over the loaded plan, so the dashboard, answer.py and doctor share one view.
Thresholds come from environment.json `health` (defaults below).
"""
import datetime

DEFAULTS = {'stale_running_hours': 8, 'stale_review_hours': 48, 'max_review_backlog': 10}


def _ts(v):
    try:
        return datetime.datetime.fromisoformat(v).timestamp()
    except (TypeError, ValueError):
        return None


def _age_hours(t, field, now):
    ts = _ts(t.get(field)) or _ts(t.get('updated'))
    return None if ts is None else round((now - ts) / 3600, 1)


def critical_path(tasks):
    """Longest chain of unfinished tasks through dependencies (by task count)."""
    open_ = {k: t for k, t in tasks.items() if t['status'] not in ('done', 'cancelled')}
    memo = {}

    def longest(k, seen=()):
        if k in memo:
            return memo[k]
        if k in seen:
            return []
        best = []
        for d in open_[k]['deps']:
            if d in open_:
                chain = longest(d, seen + (k,))
                if len(chain) > len(best):
                    best = chain
        memo[k] = best + [k]
        return memo[k]

    path = []
    for k in open_:
        c = longest(k)
        if len(c) > len(path):
            path = c
    return path


def compute(s, policy=None, now=None):
    from axonloop.core.task_manager import norm_title, ready
    cfg = {**DEFAULTS, **((policy or {}).get('health') or {})}
    now = now or datetime.datetime.now(datetime.timezone.utc).timestamp()
    tasks = s['tasks']
    stale, warnings = [], []
    for t in tasks.values():
        if t['status'] == 'running':
            age = _age_hours(t, 'started_at', now)
            if age is not None and age > cfg['stale_running_hours']:
                stale.append({'id': t['id'], 'status': 'running', 'hours': age, 'owner': t.get('owner')})
        elif t['status'] == 'review':
            age = _age_hours(t, 'submitted_at', now)
            if age is not None and age > cfg['stale_review_hours']:
                stale.append({'id': t['id'], 'status': 'review', 'hours': age, 'owner': t.get('owner')})
    review = [t['id'] for t in tasks.values() if t['status'] == 'review']
    if len(review) > cfg['max_review_backlog']:
        warnings.append(f"Review backlog is {len(review)} (limit {cfg['max_review_backlog']}): review before claiming new work.")
    if stale:
        warnings.append(f"{len(stale)} task(s) look stale: recover, re-review or re-assign them.")
    titles, dups = {}, []
    for t in tasks.values():
        if t['status'] == 'cancelled':
            continue
        n = norm_title(t['title'])
        if n in titles:
            dups.append([titles[n], t['id']])
        else:
            titles[n] = t['id']
    if dups:
        warnings.append(f"{len(dups)} possible duplicate task pair(s).")
    blocked_by = {}
    for t in tasks.values():
        if t['status'] in ('planned', 'blocked'):
            for d in t['deps']:
                if d in tasks and tasks[d]['status'] != 'done':
                    blocked_by.setdefault(d, []).append(t['id'])
    bottlenecks = sorted(({'id': k, 'unblocks': len(v)} for k, v in blocked_by.items()), key=lambda x: -x['unblocks'])[:5]
    done = sum(t['status'] == 'done' for t in tasks.values())
    total = sum(t['status'] != 'cancelled' for t in tasks.values())
    timeline = [{'id': t['id'], 'title': t['title'], 'status': t['status'], 'phase': t.get('phase'),
                 'created': t.get('created'), 'started': t.get('started_at'), 'submitted': t.get('submitted_at'),
                 'finished': t.get('finished_at'), 'updated': t.get('updated'), 'deps': t['deps']}
                for t in tasks.values() if t['status'] != 'cancelled']
    return {'progress': {'done': done, 'total': total, 'percent': round(100 * done / total) if total else 0},
            'stale': sorted(stale, key=lambda x: -x['hours']), 'review_backlog': len(review),
            'review_limit': cfg['max_review_backlog'], 'duplicates': dups, 'bottlenecks': bottlenecks,
            'critical_path': critical_path(tasks), 'ready': sum(ready(s, t) for t in tasks.values()),
            'warnings': warnings, 'timeline': timeline, 'thresholds': cfg}
