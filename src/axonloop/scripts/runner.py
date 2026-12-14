"""Run the project's AI work unattended: a supervisor starts headless agent sessions until the plan is finished.

  axonloop.py runner start [--runtime claude|codex]   start the supervisor in the background (autonomous mode required)
  axonloop.py runner stop                             stop the supervisor and its agent session
  axonloop.py runner status                           running?, cycles, last exit, log tail

Each cycle runs one headless session (`claude -p` or `codex exec`) that follows AGENTS.md and project-run. The supervisor
starts another cycle while ready or review work remains, and stops after two cycles without plan progress, when only
owner-blocked work is left, or when asked to stop. Logs: .axonloop/runtime/runner/.
"""
import argparse, json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
from axonloop.core.task_manager import ROOT, ENV, load, read
from axonloop.core import runnerchat
from axonloop.paths import cli_argv, cli_env

DIR = ROOT / '.axonloop/runtime/runner'
STATE = DIR / 'runner.json'
STOP = DIR / 'stop'
MAX_IDLE_CYCLES = 2
PROMPT = ('You are the AxonLoop coordinator for this project. Read AGENTS.md and follow the project-run skill in autonomous mode. '
          'Start with `python .axonloop/axonloop.py answer summary` and `python .axonloop/axonloop.py answer health`. Work through ready tasks and the review '
          'backlog with sub-agents within the quotas, with real tests and evidence. Keep every slot full: launch sub-agents in parallel '
          '(several Agent calls in one message, run in the background), and each time one finishes run `python .axonloop/axonloop.py answer next` '
          'and launch its batch until free_slots is 0. Running tasks left by an earlier session: resume them with a new sub-agent. '
          'Name each sub-agent `<TASK-ID> <short title>`. Work comes first: build and verify tasks before anything else. '
          'Never ask questions (the AskUserQuestion tool is disabled and nobody answers): decide and record a decision, '
          'or block with --kind owner-decision and continue. A failed review sends the task back for rework (3 failures block it for the owner); '
          'review each task once with real evidence, never re-review a task that has not changed. Keep going until every task is done, cancelled or blocked on the owner, '
          'then end with a short report.')


def _read():
    try:
        return json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _write(d):
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp'); tmp.write_text(json.dumps(d, indent=2), encoding='utf-8'); tmp.replace(STATE)


def alive(pid):
    if not pid:
        return False
    if os.name == 'nt':
        r = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0); return True
    except OSError:
        return False


def kill_tree(pid):
    if not pid:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True)
    else:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass


def work_left(s):
    ts = s['tasks']
    ready = [t for t in ts.values() if t['status'] == 'planned' and all(ts[d]['status'] in ('done', 'review') for d in t['deps'])]
    review = [t for t in ts.values() if t['status'] == 'review']
    running = [t for t in ts.values() if t['status'] == 'running']
    return len(ready), len(review), len(running)


def command(runtime, focus='', extra=''):
    # Unattended runs load only the project's settings: personal user-level hooks (remote approval, session sharing)
    # can wait for a person forever and would stall a headless session before it starts.
    prompt = PROMPT + (f' Start with these tasks first: {focus}.' if focus else '') + extra
    bypass = bypass_enabled()
    if runtime == 'codex':
        exe = shutil.which('codex')
        return ([exe, 'exec', '--dangerously-bypass-approvals-and-sandbox', prompt] if bypass else [exe, 'exec', '--full-auto', prompt]) if exe else None
    exe = shutil.which('claude')
    extra = ['--permission-mode', 'bypassPermissions'] if bypass else []
    return [exe, '-p', prompt, '--output-format', 'stream-json', '--verbose', '--setting-sources', 'project,local'] + extra if exe else None


def bypass_enabled():
    """Owner opt-in (environment.json runner.bypass_permissions): unattended runs skip every permission check.
    The project's deny rules and hooks still apply; only the prompts are skipped."""
    try:
        return bool((load(ENV).get('runner') or {}).get('bypass_permissions'))
    except Exception:
        return False


def trusted(runtime='claude'):
    """Claude Code ignores project allow rules in a folder nobody has trusted yet, so a headless run would stall."""
    if runtime != 'claude':
        return True, ''
    cfg = Path.home() / '.claude.json'
    try:
        projects = json.loads(cfg.read_text(encoding='utf-8')).get('projects', {})
    except (OSError, ValueError):
        return False, 'Cannot read ~/.claude.json'
    # Claude Code looks the folder up by its exact path (drive letter upper-case on Windows); a differently-cased key does not count.
    posix = ROOT.as_posix()
    key = posix[0].upper() + posix[1:] if len(posix) > 1 and posix[1] == ':' else posix
    ok = bool(projects.get(key, {}).get('hasTrustDialogAccepted'))
    return ok, '' if ok else ('Claude Code has not trusted this folder yet, so it would ignore the granted permissions. Owner, once: open a terminal in '
                              f'{ROOT}, run `claude`, accept the trust dialog, then exit and press Start again.')


def status():
    st = _read()
    st['running'] = alive(st.get('supervisor_pid'))
    log = Path(st['log']) if st.get('log') else None
    if log and log.is_file():
        lines = log.read_text(encoding='utf-8', errors='replace').splitlines()[-60:]
        st['log_tail'] = [_short(l) for l in lines if l.strip()][-25:]
    s = read(); r, v, n = work_left(s)
    st['work'] = {'ready': r, 'review': v, 'running': n}
    st['mode'] = load(ENV).get('mode')
    try:
        from axonloop.core import runnersession
        st['session'] = runnersession.info(DIR, alive, ROOT / '.axonloop')
    except Exception:
        st['session'] = {'alive': False, 'session_id': None, 'model': 'haiku'}
    st['trusted'], st['trust_note'] = trusted(st.get('runtime') or 'claude')
    return st


def _short(line):
    """Readable one-liner from a stream-json event or a plain log line."""
    try:
        e = json.loads(line)
    except ValueError:
        return line[:300]
    if e.get('type') == 'assistant':
        parts = []
        for c in e.get('message', {}).get('content', []):
            if c.get('type') == 'text':
                parts.append(c['text'].strip().replace('\n', ' ')[:240])
            elif c.get('type') == 'tool_use':
                inp = c.get('input', {})
                parts.append(f"[{c.get('name')}] " + str(inp.get('command') or inp.get('description') or inp.get('file_path') or '')[:160])
        return ' | '.join(p for p in parts if p) or 'assistant'
    if e.get('type') == 'result':
        return f"[result] {e.get('subtype')} turns={e.get('num_turns')} cost=${e.get('total_cost_usd', 0):.2f}"
    if e.get('type') == 'system':
        return f"[system] {e.get('subtype', '')}"
    return f"[{e.get('type')}]"


def start(runtime, focus=''):
    env = load(ENV)
    if env.get('mode') != 'autonomous':
        sys.exit('Unattended runs need autonomous mode, or every permission prompt would stall them: '
                 'python .axonloop/axonloop.py autonomy request, grant, then axonloop.py configure --mode autonomous --apply')
    if not read()['project'].get('onboarded'):
        sys.exit('Set up the project first (skill project-setup).')
    from axonloop.core import setup_gate
    if setup_gate.blocking():
        sys.exit(setup_gate.blocking())
    if alive(_read().get('supervisor_pid')):
        sys.exit('Runner already running.')
    if not command(runtime):
        sys.exit(f'{runtime} CLI not found on PATH')
    ok, note = trusted(runtime)
    if not ok:
        sys.exit(note)
    DIR.mkdir(parents=True, exist_ok=True); STOP.unlink(missing_ok=True)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    p = subprocess.Popen(cli_argv('runner', 'supervise', '--runtime', runtime, *(['--focus', focus] if focus else [])), cwd=ROOT, env=cli_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, start_new_session=os.name != 'nt')
    _write({'supervisor_pid': p.pid, 'runtime': runtime, 'focus': focus, 'started': time.time(), 'cycles': 0, 'state': 'starting'})
    return status()


def stop():
    st = _read(); DIR.mkdir(parents=True, exist_ok=True); STOP.write_text('stop')
    if st.get('runtime', 'claude') == 'claude':  # graceful: the supervisor closes the session's stdin, then kills after its timeout
        for _ in range(60):
            if not alive(st.get('supervisor_pid')):
                break
            time.sleep(0.5)
    kill_tree(st.get('agent_pid')); kill_tree(st.get('supervisor_pid'))
    st.update(state='stopped', stopped=time.time(), supervisor_pid=None, agent_pid=None); _write(st)
    return status()


CONTINUE = ('Continue: run `python .axonloop/axonloop.py answer next`, launch the next batch of sub-agents and keep every slot full. '
            'End with a short report when nothing is left.')


def _autopilot():
    """Auto decisions and auto-unblock before each cycle, so freed work is picked up (never raises)."""
    try:
        subprocess.run(cli_argv('project', 'heal'), cwd=ROOT, env=cli_env(), capture_output=True, timeout=60)  # failed reviews go back to rework, never loop in review
    except Exception:
        pass
    try:
        subprocess.run(cli_argv('recommend', '--apply'), cwd=ROOT, env=cli_env(), capture_output=True, timeout=120)  # clear dependencies and blockers first
    except Exception:
        pass
    try:
        from axonloop.core import autopilot
        return autopilot.run('runner', in_runner=True)
    except Exception:
        return None


def _supervisor_pending():
    try:
        from axonloop.core import autopilot
        return [q['id'] for q in autopilot.pending_for_supervisor()]
    except Exception:
        return []


def _budget():
    """Optional spend cap for one runner start, in USD: environment.json runner.max_cost_usd (0 or missing = no cap)."""
    try:
        return float((load(ENV).get('runner') or {}).get('max_cost_usd') or 0)
    except (OSError, ValueError, TypeError):
        return 0.0


def supervise_session(focus=''):
    """Claude: one persistent session. Owner messages from the inbox are written to its stdin; stop closes stdin gracefully."""
    from axonloop.core import runnersession as rs
    st = _read(); forge = ROOT / '.axonloop'
    resume = rs.read_session(DIR).get('session_id')
    msgs = runnerchat.pending(DIR)
    text = PROMPT + (f' Start with these tasks first: {focus}.' if focus else '') + runnerchat.prompt_block(msgs)
    log = DIR / f"run-{time.strftime('%Y%m%d-%H%M%S')}.log"
    env = {**os.environ, 'AXONLOOP_MODE': 'autonomous', 'AXONLOOP_RUNNER': '1'}
    s = rs.Session(DIR, rs.build_command(shutil.which('claude'), rs.read_model(forge), resume, bypass_enabled(), rs.read_effort(forge)), ROOT, env, log)
    s.start(text)
    if msgs:
        runnerchat.mark_delivered(DIR, [m['id'] for m in msgs])
    st.update(state='running', log=str(log), cycles=1, agent_pid=s.p.pid, cycle_started=time.time()); _write(st)
    before = read().get('revision'); idle = 0; seen = 0
    budget = _budget(); base = float(st.get('cost_usd') or 0) if resume else 0.0  # session cost is cumulative across resumes
    while not STOP.exists() and s.alive():
        time.sleep(0.5)
        try:
            for m in runnerchat.pending(DIR):
                if s.send(m['text']):
                    runnerchat.mark_delivered(DIR, [m['id']])
        except Exception:
            pass
        if s.turns_done > seen:
            seen = s.turns_done
            spent = float((s.last_result or {}).get('total_cost_usd') or 0)
            st['cost_usd'] = round(spent, 2); st['cost_this_run_usd'] = round(max(0.0, spent - base), 2); _write(st)
            if budget and spent - base >= budget:
                st.update(state='paused', reason=f'cost budget reached: ${spent - base:.2f} of ${budget:.2f} (runner.max_cost_usd); raise it or run `axonloop.py runner start` again'); break
            _autopilot()
            r, v, _ = work_left(read())
            sup = _supervisor_pending()
            if sup and not runnerchat.pending(DIR):
                # supervisor mode: the coordinator launches the decision-supervisor for the open questions first
                st['cycles'] = st.get('cycles', 1) + 1; _write(st)
                s.send(f"Supervisor decisions pending: {', '.join(sup[:10])}. Launch the decision-supervisor agent to decide them "
                       "(skill project-decide), then continue the plan."); before = read().get('revision'); continue
            if not r and not v:
                st.update(state='finished', reason='no ready or review work left (the rest is done, cancelled or blocked on the owner)'); break
            idle = idle + 1 if read().get('revision') == before else 0
            before = read().get('revision')
            if idle >= MAX_IDLE_CYCLES:
                st.update(state='paused', reason=f'{idle} turns without plan progress; check the log and blockers'); break
            if not runnerchat.pending(DIR):
                st['cycles'] = st.get('cycles', 1) + 1; s.send(CONTINUE)
    stopped = STOP.exists()
    s.close()
    st.update(agent_pid=None, last_exit=s.p.returncode, last_cycle_seconds=round(time.time() - st['cycle_started']))
    if stopped:
        st.update(state='stopped', reason='stopped by request')
    elif st.get('state') == 'running':
        st.update(state='stopped', reason='the session ended')
    st.update(supervisor_pid=None, ended=time.time()); _write(st)


def supervise(runtime, focus=''):
    if runtime == 'claude':
        return supervise_session(focus)
    st = _read(); idle = 0
    while not STOP.exists():
        _autopilot()
        s = read(); before = s.get('revision'); r, v, _ = work_left(s)
        if not r and not v:
            st.update(state='finished', reason='no ready or review work left (the rest is done, cancelled or blocked on the owner)'); break
        st['cycles'] = st.get('cycles', 0) + 1
        log = DIR / f"run-{time.strftime('%Y%m%d-%H%M%S')}.log"
        st.update(state='running', log=str(log), cycle_started=time.time()); _write(st)
        try:
            msgs = runnerchat.pending(DIR); extra = runnerchat.prompt_block(msgs)
        except Exception:
            msgs, extra = [], ''
        if msgs:
            try:
                runnerchat.mark_delivered(DIR, [m['id'] for m in msgs])
            except Exception:
                extra = ''
        with open(log, 'w', encoding='utf-8') as out:
            env = {**os.environ, 'AXONLOOP_MODE': 'autonomous', 'AXONLOOP_RUNNER': '1'}
            p = subprocess.Popen(command(runtime, focus if st['cycles'] == 1 else '', extra), cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            st['agent_pid'] = p.pid; _write(st)
            code = p.wait()
        st.update(agent_pid=None, last_exit=code, last_cycle_seconds=round(time.time() - st['cycle_started']))
        try:
            runnerchat.add_agent_reply(DIR, log, st['cycles'], code)
        except Exception:
            pass
        idle = idle + 1 if read().get('revision') == before else 0
        if idle >= MAX_IDLE_CYCLES:
            st.update(state='paused', reason=f'{idle} cycles without plan progress; check the log and blockers'); break
        _write(st)
    else:
        st.update(state='stopped', reason='stopped by request')
    st.update(supervisor_pid=None, ended=time.time()); _write(st)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['start', 'stop', 'status', 'supervise']); ap.add_argument('--runtime', choices=['claude', 'codex'], default='claude'); ap.add_argument('--focus', default='', help='comma-separated task IDs to start with')
    ap.add_argument('--bypass', choices=['on', 'off'], help='owner opt-in: unattended runs skip all permission prompts (saved in environment.json runner.bypass_permissions)')
    a = ap.parse_args()
    if a.bypass:
        from axonloop.core.task_manager import atomic
        env = load(ENV); env.setdefault('runner', {})['bypass_permissions'] = a.bypass == 'on'; atomic(ENV, env)
    if a.cmd == 'supervise':
        return supervise(a.runtime, a.focus)
    print(json.dumps({'start': lambda: start(a.runtime, a.focus), 'stop': stop, 'status': status}[a.cmd](), indent=2))


if __name__ == '__main__':
    main()
