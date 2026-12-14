"""Native hook adapter (`axonloop.py hook lifecycle`); only minimal lifecycle metadata is recorded. Never fails the session."""
import json, sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[3]
# Runs on every tool call, so these events take a fast path: telemetry only, no plan engine import, no pruning.
HOT = frozenset(('PreToolUse', 'PostToolUse', 'PostToolUseFailure', 'UserPromptSubmit', 'PreCompact'))
try:
    from axonloop.paths import ROOT, P, cli_argv, cli_env, is_project
    if not is_project(ROOT):
        sys.stdin.read(); raise SystemExit(0)  # not an AxonLoop project (yet): stay silent
    from axonloop.core.agent_manager import record
    x = json.load(sys.stdin)
    record(x, prune=x.get('hook_event_name') not in HOT)
    if x.get('hook_event_name') in HOT:
        raise SystemExit(0)
    from axonloop.core.task_manager import read, stats  # the plan engine is only needed by the slower events below
    if x.get('hook_event_name') in ('SessionStart', 'SessionEnd', 'SubagentStart', 'SubagentStop', 'Stop', 'PermissionRequest'):
        from axonloop.core.runlog import append
        append('hooks.log', f"{x.get('hook_event_name')} session={str(x.get('session_id', ''))[:12]} agent={str(x.get('agent_type') or x.get('agent_id') or '')[:40]}")
    if x.get('hook_event_name') in ('SessionStart', 'Stop', 'SubagentStop'):
        from axonloop.scripts.maintenance import run
        try: run()
        except Exception as exc: print('Maintenance: ' + type(exc).__name__, file=sys.stderr)
        try:
            import os; from axonloop.core import autopilot  # auto decisions, auto-unblock, auto-continue (opt-in; never raises)
            autopilot.run('hook', in_runner=bool(os.environ.get('AXONLOOP_RUNNER')))
        except Exception: pass
    if x.get('hook_event_name') == 'SessionStart':
        s = read(); st = stats(s)
        try:
            from axonloop.core.insights import compute
            from axonloop.core.task_manager import load, ENV, ready
            h = compute(s, load(ENV)); nxt = [t['id'] for t in sorted(s['tasks'].values(), key=lambda z: (-z['priority'], z['id'])) if ready(s, t)][:3]
            extra = {'progress': h['progress'], 'warnings': h['warnings'], 'next': nxt}
        except Exception: extra = {}
        try:
            import time, subprocess as sp
            uf = P / 'runtime/update.json'
            up = json.loads(uf.read_text(encoding='utf-8')) if uf.exists() else {}
            if time.time() - up.get('epoch', 0) > (3600 if up.get('offline') else 86400) or up.get('pending_repin'):
                # daily (hourly when offline), in the background: never slows the session. Installs new tagged releases side by side
                # and, in patch mode, re-pins to a newer patch (`update auto off` opts out); see docs/INSTALL.md.
                sp.Popen(cli_argv('update', 'auto-run'), cwd=ROOT, env=cli_env(), stdout=sp.DEVNULL, stderr=sp.DEVNULL, creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0))
            if up.get('available'): extra['update'] = f"AxonLoop {up['latest']} available (have {up['current']}): python .axonloop/axonloop.py update apply"
        except Exception: pass
        hint = 'Use `python .axonloop/axonloop.py answer next|health|task ID|search TEXT`; never read plan.json.' if st['project'].get('onboarded') else 'Not set up: run /project-setup.'
        try:
            from axonloop.core import registry
            if not registry.known(ROOT):
                registry.register(ROOT, ROOT.name)  # so the dashboard hub lists every project that is used
        except Exception: pass
        try:
            from axonloop.core import setup_gate
            if setup_gate.state() is None and not setup_gate.blocking():
                setup_gate.init()  # older installs get the gate; a project already in progress is grandfathered, never blocked
            if (setup_gate.state() or {}).get('grandfathered'):
                extra['setup'] = 'grandfathered: run /axonloop-audit to bring this project\'s setup up to the project-setup standard'
            if setup_gate.blocking():
                sg = setup_gate.status(); n = sg['next'] or {}
                extra['setup'] = f"{sg['done']}/{sg['total']} steps"
                hint = (f"PROJECT SETUP INCOMPLETE ({sg['done']}/{sg['total']}). Start it now without waiting for the owner: follow /project-setup step by step "
                        "(coordinator plus parallel sub-agents); do not skip any step and do not "
                        f"claim tasks or write feature code until `python .axonloop/axonloop.py project-setup complete` succeeds. Next step: {n.get('step')} "
                        f"({n.get('title')}). Missing: {'; '.join(n.get('missing', [])[:3])}. Do: {' | '.join(n.get('do', [])[:4])}")
        except Exception: pass
        try:
            from axonloop.core import autonomy as au
            from axonloop.core.task_manager import load as ld, ENV as env_path
            if au.is_autonomous(ld(env_path)):
                # Agents are denied Read/Edit on .env in autonomous mode, so the engine keeps it in step with .env.example and tells them the state
                # (key names only, never values), plus what the project's commands still need. See docs/AUTONOMY.md: envfile, commands.
                from axonloop.core import envtools, projcmds
                extra.update(envtools.brief(envtools.autosync(ROOT)) or {})
                extra.update(projcmds.brief(ROOT) or {})
        except (Exception, SystemExit): pass  # a refusal inside a helper (e.g. a UTF-16 .env) must not lose the rest of the context
        brief = {'project': st['project'].get('name'), 'onboarded': st['project'].get('onboarded'), 'counts': st['counts'], 'ready': st['ready'], **extra}
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': 'AxonLoop: ' + json.dumps(brief, separators=(',', ':')) + '. ' + hint}}))
    ev = x.get('hook_event_name')
    if ev in ('Stop', 'PermissionRequest'):
        from axonloop.core.task_manager import load, ENV
        from axonloop.core import autonomy
        env = load(ENV)
        if autonomy.is_autonomous(env):
            if ev == 'PermissionRequest':
                # Never wait for a person: refuse what was not granted, the agent records a blocker and moves on.
                print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PermissionRequest', 'decision': {'behavior': 'deny', 'message': 'AxonLoop autonomous mode: not granted by the owner. Do not ask. Record it with `python .axonloop/axonloop.py project block ID LEASE "reason" --kind owner-decision` and continue with other ready work.'}}}))
            elif not __import__('os').environ.get('AXONLOOP_UPDATER'):  # a hub updater agent ends when its update is done
                why = autonomy.stop_decision(read(), env)
                if why: print(json.dumps({'decision': 'block', 'reason': why}))
except SystemExit:
    pass
except Exception as exc:
    print('AxonLoop telemetry: ' + type(exc).__name__, file=sys.stderr)
    try:
        from axonloop.core.runlog import append
        append('hooks.log', 'ERROR ' + type(exc).__name__ + ': ' + str(exc)[:200])
    except Exception:
        pass
