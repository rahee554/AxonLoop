"""Autopilot: automatic decisions, automatic unblocking and automatic continuation. Opt-in, set in environment.json:

  "decisions": {"mode": "manual" | "auto" | "supervisor", "auto_after_minutes": 0, "supervisor_timeout_minutes": 30}
     manual      the owner answers every question (dashboard: Owner decisions)
     auto        an open question is answered with its recommended option once it is auto_after_minutes old (by: auto)
     supervisor  the decision-supervisor agent (Opus) weighs each question and answers it (by: supervisor); a question
                 still open after supervisor_timeout_minutes falls back to its recommended option (by: auto)
  "blockers": {"auto_unblock": false, "auto_continue": false}
     auto_unblock   a blocked task whose every open blocker is cleared (its fix task is done, its dependencies are done,
                    or the question it waited on is answered) is unblocked. Credentials and external blockers never are.
     auto_continue  after autopilot frees work, in autonomous mode, the runner is started if it is not running.

run() is called by the session hooks, every runner cycle and the dashboard. It changes the plan only through
`fl.py project` (answer / unblock), so every change is validated, logged as an event and kept in History.
"""
import json, subprocess, time
from axonloop.paths import ROOT, P, cli_argv, cli_env

MODES = ('manual', 'auto', 'supervisor')
NEVER_AUTO = ('credentials', 'external')
STATE = P / 'runtime/autopilot.json'
DEFAULTS = {'decisions': {'mode': 'manual', 'auto_after_minutes': 0, 'supervisor_timeout_minutes': 30},
            'blockers': {'auto_unblock': False, 'auto_continue': False}}


def settings(env=None):
    if env is None:
        try:
            env = json.loads((P / 'config/environment.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            env = {}
    return {k: {**v, **(env.get(k) or {})} for k, v in DEFAULTS.items()}


def validate(x):
    """Checked settings from a dashboard/CLI payload; raises ValueError."""
    d = x.get('decisions', {}); b = x.get('blockers', {})
    if 'mode' in d and d['mode'] not in MODES:
        raise ValueError('decisions.mode must be one of ' + ', '.join(MODES))
    for k in ('auto_after_minutes', 'supervisor_timeout_minutes'):
        if k in d and not (type(d[k]) is int and 0 <= d[k] <= 10080):
            raise ValueError(k + ' must be 0..10080 minutes')
    for k in ('auto_unblock', 'auto_continue'):
        if k in b and type(b[k]) is not bool:
            raise ValueError(k + ' must be true or false')
    return {'decisions': {k: d[k] for k in DEFAULTS['decisions'] if k in d}, 'blockers': {k: b[k] for k in DEFAULTS['blockers'] if k in b}}


def save(x):
    """Merge validated settings into environment.json (atomic)."""
    from project import ENV, load, atomic
    v = validate(x); e = load(ENV)
    for k in ('decisions', 'blockers'):
        e[k] = {**DEFAULTS[k], **(e.get(k) or {}), **v[k]}
    atomic(ENV, e)
    return settings(e)


def _age_min(iso):
    try:
        import datetime
        t = datetime.datetime.fromisoformat(str(iso)).timestamp()
        return (time.time() - t) / 60
    except (TypeError, ValueError):
        return 0.0


def _cli(*args):
    r = subprocess.run(cli_argv(*args), cwd=ROOT, env={**cli_env(), 'AXONLOOP_AUTOPILOT': '1'}, capture_output=True, text=True, timeout=60)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout)).strip()[-300:]


def pending_for_supervisor(s=None, cfg=None):
    """Open questions the decision-supervisor should decide now (supervisor mode only)."""
    cfg = cfg or settings()
    if cfg['decisions']['mode'] != 'supervisor':
        return []
    if s is None:
        from project import read
        s = read()
    return [q for q in s.get('questions', {}).values() if q.get('status') == 'open']


def _decisions(s, cfg, out):
    d = cfg['decisions']
    if d['mode'] == 'manual':
        return
    wait = d['auto_after_minutes'] if d['mode'] == 'auto' else d['supervisor_timeout_minutes']
    for q in list(s.get('questions', {}).values()):
        if q.get('status') != 'open' or q.get('recommended') is None or _age_min(q.get('asked_at')) < wait:
            continue
        why = 'auto decision: recommended option' if d['mode'] == 'auto' else f'supervisor did not decide within {wait} min: recommended option'
        ok, msg = _cli('project', 'answer', q['id'], '--recommended', '--by', 'auto', '--text', why)
        (out['answered'] if ok else out['errors']).append(q['id'] if ok else f"{q['id']}: {msg}")


def _clearable(s, t):
    """True when every open blocker of a blocked task is cleared now."""
    ts = s['tasks']
    open_b = [b for b in t.get('blockers', []) if not b.get('resolved')]
    if not open_b or any(b.get('kind') in NEVER_AUTO for b in open_b):
        return False
    if any(ts.get(dep, {}).get('status') != 'done' for dep in t['deps']):
        return False
    for b in open_b:
        kind = b.get('kind', 'dependency')
        if b.get('fix') and ts.get(b['fix'], {}).get('status') != 'done':
            return False
        if kind == 'owner-decision':
            asked = [q for q in s.get('questions', {}).values() if t['id'] in (q.get('tasks') or [])]
            if not asked or any(q.get('status') == 'open' for q in asked):
                return False
    return True


def _unblock(s, out):
    for t in list(s['tasks'].values()):
        if t['status'] == 'blocked' and _clearable(s, t):
            ok, msg = _cli('project', 'unblock', t['id'], 'auto-unblock: every blocker cleared (fix task, dependencies or answered question)')
            (out['unblocked'] if ok else out['errors']).append(t['id'] if ok else f"{t['id']}: {msg}")


def _continue(s, cfg, out):
    try:
        env = json.loads((P / 'config/environment.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return
    if env.get('mode') != 'autonomous':
        out['continue'] = 'skipped: not in autonomous mode'
        return
    ts = s['tasks']
    if not any(t['status'] == 'planned' and all(ts[d]['status'] in ('done', 'review') for d in t['deps']) for t in ts.values()):
        return
    try:
        import setup_gate
        if setup_gate.blocking():
            out['continue'] = 'skipped: project setup incomplete'; return
    except Exception:
        pass
    f = P / 'runtime/runner/runner.json'
    try:
        run = json.loads(f.read_text(encoding='utf-8')) if f.is_file() else {}
    except (OSError, ValueError):
        run = {}
    if run.get('supervisor_pid') and run.get('state') in ('running', 'starting'):
        return  # `runner start` also refuses a live supervisor, so a stale state only costs one refused call
    ok, msg = _cli('runner', 'start')
    out['continue'] = 'runner started' if ok else 'runner not started: ' + msg[-160:]


def run(trigger='manual', in_runner=False):
    """One autopilot pass. Never raises; returns what it did."""
    out = {'at': time.time(), 'trigger': trigger, 'answered': [], 'unblocked': [], 'continue': None, 'errors': []}
    try:
        from project import read
        cfg = settings()
        if cfg['decisions']['mode'] == 'manual' and not cfg['blockers']['auto_unblock'] and not cfg['blockers']['auto_continue']:
            return out
        _decisions(read(), cfg, out)
        if cfg['blockers']['auto_unblock']:
            _unblock(read(), out)
        if cfg['blockers']['auto_continue'] and not in_runner and (out['answered'] or out['unblocked'] or trigger in ('dashboard', 'manual')):
            _continue(read(), cfg, out)
        out['supervisor_pending'] = [q['id'] for q in pending_for_supervisor(read(), cfg)]
    except Exception as exc:
        out['errors'].append(type(exc).__name__ + ': ' + str(exc)[:200])
    try:
        if out['answered'] or out['unblocked'] or out['errors'] or out['continue']:
            from runlog import append
            append('autopilot.log', f"{trigger}: answered={out['answered']} unblocked={out['unblocked']} continue={out['continue']} errors={out['errors'][:2]}")
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(out, indent=2), encoding='utf-8')
    except Exception:
        pass
    return out


def last():
    try:
        return json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
