"""Recommender: looks at the plan and says what to do next on the owner's behalf, with the exact command.

It focuses on dependency clearance and unblockers, not on reviews (reviews are due last: work built on a task in review
goes ahead). `recommend()` only reads. `apply()` runs the safe ones through `axonloop.py project` so each is validated and logged.

Kinds: answer (open question that has a recommended option), unblock (every blocker cleared), recover (running task with no
live session), heal (failed review parked in review), clear-first (the open task that unblocks the most work),
owner (needs credentials or something external: only the owner can do it), review-last (tasks waiting for review).
"""
import datetime, time

STALE_HOURS = 6


def _age_h(iso):
    try:
        return (time.time() - datetime.datetime.fromisoformat(str(iso)).timestamp()) / 3600
    except (TypeError, ValueError):
        return 0.0


def _dependents(ts):
    """task id -> set of all tasks that (transitively) wait on it."""
    direct = {k: set() for k in ts}
    for k, t in ts.items():
        for d in t['deps']:
            if d in direct:
                direct[d].add(k)
    out = {}

    def walk(k, seen):
        for c in direct.get(k, ()):
            if c not in seen:
                seen.add(c); walk(c, seen)
        return seen
    for k in ts:
        out[k] = walk(k, set())
    return out


def _meets_bar(s, t):
    """True when `project complete` would accept this task now."""
    from axonloop.core.task_manager import quorum, load, ENV
    from axonloop.core.quality_gate import assert_test_gate
    ts = s['tasks']
    latest = {r['reviewer']: r for r in t.get('reviews', [])}
    if len(latest) < quorum(load(ENV), t.get('risk', 'normal')) or any(r['verdict'] != 'pass' for r in latest.values()):
        return False
    if any(ts.get(d, {}).get('status') != 'done' for d in t.get('deps', [])):
        return False
    try:
        assert_test_gate(s, t)
    except ValueError:
        return False
    return True


def recommend(s, runner_alive=False):
    from axonloop.core.autopilot import _clearable
    ts = s['tasks']; recs = []
    for q in sorted((q for q in s.get('questions', {}).values() if q.get('status') == 'open'), key=lambda q: q['id']):
        if q.get('recommended') is not None:
            recs.append({'kind': 'answer', 'id': q['id'], 'safe': True, 'tasks': q.get('tasks') or [],
                         'why': f"Open question with a recommended option, waiting on {', '.join(q.get('tasks') or []) or 'nothing yet'}: {str(q.get('question'))[:140]}",
                         'argv': ['project', 'answer', q['id'], '--recommended', '--by', 'recommender', '--text', 'recommender: recommended option (dependency clearance)']})
        else:
            recs.append({'kind': 'owner', 'id': q['id'], 'safe': False, 'why': f"Question without a recommended option: {str(q.get('question'))[:140]}"})
    for t in ts.values():
        if t['status'] == 'blocked':
            if _clearable(s, t):
                recs.append({'kind': 'unblock', 'id': t['id'], 'safe': True, 'why': 'Every blocker is cleared (fix task done, dependencies done, question answered).',
                             'argv': ['project', 'unblock', t['id'], 'recommender: every blocker cleared']})
            else:
                ob = [b for b in t.get('blockers', []) if not b.get('resolved')]
                bk = ob[-1] if ob else {}
                if bk.get('kind') in ('credentials', 'external', 'owner-decision'):
                    recs.append({'kind': 'owner', 'id': t['id'], 'safe': False, 'why': f"{bk.get('kind')}: {str(bk.get('reason'))[:160]}"})
                elif bk.get('fix') and ts.get(bk['fix'], {}).get('status') in ('planned', 'blocked'):
                    recs.append({'kind': 'clear-first', 'id': bk['fix'], 'safe': False, 'why': f"{t['id']} waits for {bk['fix']}: build it first."})
        elif t['status'] == 'running' and not runner_alive and _age_h(t.get('started_at')) > STALE_HOURS:
            recs.append({'kind': 'recover', 'id': t['id'], 'safe': True, 'why': f"Running for {_age_h(t.get('started_at')):.0f} h with no live session.",
                         'argv': ['project', 'recover', t['id'], 'recommender: stale lease, no live session']})
    # finished work is completed, not left waiting: reviews done, dependencies done, tests passing (ROADMAP R-47)
    for t in ts.values():
        if t['status'] == 'review' and t.get('evidence') and _meets_bar(s, t):
            recs.append({'kind': 'complete', 'id': t['id'], 'safe': True, 'why': f"Evidence, review quorum, dependencies and tests are all satisfied ({t.get('risk', 'normal')} risk).",
                         'argv': ['project', 'complete', t['id']]})
    if any(t['status'] == 'review' and any(r['verdict'] == 'fail' for r in {r['reviewer']: r for r in t['reviews']}.values()) for t in ts.values()):
        recs.append({'kind': 'heal', 'safe': True, 'why': 'A failed review is parked in review: send it back for rework.', 'argv': ['project', 'heal']})
    # dependency clearance: the open task that frees the most waiting work, first
    dep = _dependents(ts)
    open_ready = [t for t in ts.values() if t['status'] == 'planned' and all(ts[d]['status'] in ('done', 'review') for d in t['deps'])]
    waiting = lambda k: len([x for x in dep[k] if ts[x]['status'] not in ('done', 'cancelled')])
    for t in sorted(open_ready, key=lambda t: (-waiting(t['id']), -t.get('priority', 50), t['id']))[:5]:
        if waiting(t['id']):
            recs.append({'kind': 'clear-first', 'id': t['id'], 'safe': False, 'why': f"Ready now and {waiting(t['id'])} task(s) wait on it (directly or through others)."})
    rv = [t['id'] for t in ts.values() if t['status'] == 'review']
    if rv:
        recs.append({'kind': 'review-last', 'safe': False, 'tasks': rv, 'why': f"{len(rv)} task(s) wait for review. Work that depends on them is already allowed; review them when nothing else is ready."})
    return recs


def apply(recs):
    from axonloop.core.autopilot import _cli
    done, errors = [], []
    for r in recs:
        if r.get('safe') and r.get('argv'):
            ok, msg = _cli(*r['argv'])
            (done if ok else errors).append(f"{r['kind']} {r.get('id', '')}".strip() + ('' if ok else ': ' + msg))
    return {'applied': done, 'errors': errors}
