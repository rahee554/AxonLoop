"""Hub home (http://127.0.0.1:8765/): every registered project, its pinned AxonLoop version against the global
engine, its runner and agents, actions, and UI-driven updates.

An update is a job made of named steps that runs in the background, one job per project, so several projects can
update at the same time. Each step's output goes to a log that the page shows live:
  1. apply    `update apply [--full]` (re-pin, refresh managed files, regenerate settings, restart the project server)
  2. setup    `project-setup fix` (root CLAUDE.md section, registration, setup gate)
  3. doctor   `doctor`
  4. agent    a separate headless Claude Code agent in that project runs skill /project-update: it adapts CLAUDE.md,
              agents, skills and docs to the changelog, re-verifies setup and adds missing work to the plan
  5. verify   `project-setup status` and the new pin
Jobs and logs are kept in <project>/.axonloop/runtime/update/hub-jobs/ (job JSON and a plain-text log).
"""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

from axonloop.core import registry

_jobs = {}   # key -> job dict (the latest job per project)
_procs = {}  # key -> running subprocess, so a job can be stopped
_lock = threading.Lock()
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

AGENT_PROMPT = ('You are the AxonLoop updater for this project and you work unattended: never ask questions, decide and continue. '
                'AxonLoop was just updated from {old} to {new} (the update apply step already ran). Follow skill /project-update from step 5: '
                'run python .axonloop/axonloop.py update adapt and do what it says; read the changelog sections in .axonloop/runtime/update.json; '
                'merge every staged file under .axonloop/runtime/update/ into the project version; update CLAUDE.md, AGENTS.md, .claude/agents, '
                '.claude/skills and docs for each changelog item that applies; run python .axonloop/axonloop.py project-setup status and fix open steps; '
                'run python .axonloop/axonloop.py doctor; add missing work to the plan only through python .axonloop/axonloop.py project import, never edit plan.json. '
                'Do not claim or work on plan tasks: add them to the plan instead; the runner does them. Before each step print one line that starts with STEP: and says what you are doing. Finish with a short report: files changed, tasks added, anything left for the owner.')


def engines():
    h = registry.HOME
    cur = ''
    for f in (h / 'current.txt', h / 'engines/current.txt'):
        if f.is_file():
            cur = f.read_text(encoding='utf-8').strip(); break
    try:
        inst = sorted((d.name for d in (h / 'engines').iterdir() if (d / 'axonloop').is_dir() or (d / 'VERSION').is_file()),
                      key=lambda v: tuple(int(x) if x.isdigit() else 0 for x in v.split('.')))
    except OSError:
        inst = []
    return {'current': cur, 'installed': inst, 'home': str(h), 'claude': bool(shutil.which('claude'))}


def _jobdir(root):
    return Path(root, '.axonloop/runtime/update/hub-jobs')


def _last_job(key, root):
    """In-memory job, or the newest one saved in the project (survives a hub restart)."""
    if key in _jobs:
        return _jobs[key]
    try:
        f = max(_jobdir(root).glob('*.json'), key=lambda x: x.stat().st_mtime)
        j = json.loads(f.read_text(encoding='utf-8'))
        if j.get('state') == 'running':
            j['state'] = 'interrupted'  # the hub that ran it is gone
        return j
    except (ValueError, OSError):
        return None


def _public(j):
    return {k: v for k, v in j.items() if k not in ('log',)} if j else None


def overview(current_root, key_of):
    eng = engines()
    items = []
    for p in registry.projects(current_root):
        k = key_of(p['root'])
        setup = None
        try:
            s = json.loads(Path(p['root'], '.axonloop/config/setup.json').read_text(encoding='utf-8'))
            setup = ('grandfathered' if s.get('grandfathered') else 'complete') if s.get('completed_at') else f"in progress ({len(s.get('records', {}))} steps recorded)"
        except (OSError, ValueError):
            pass
        items.append({'key': k, 'name': p['name'], 'root': p['root'], 'pinned': p.get('pinned'), 'engine': p.get('engine'),
                      'online': p['online'], 'mode': p.get('mode'), 'summary': p.get('summary'), 'setup': setup,
                      'outdated': bool(eng['current'] and p.get('pinned') and p['pinned'] != eng['current']),
                      'job': _public(_last_job(k, p['root'])), 'hub_url': f'/p/{k}/'})
    known = {i['key'] for i in items}
    return {'engine': eng, 'projects': items, 'other_jobs': [_public(j) for k, j in _jobs.items() if k not in known]}


def _read_log(j, lines):
    try:
        return Path(j['log']).read_text(encoding='utf-8', errors='replace').splitlines()[-lines:]
    except (OSError, KeyError):
        return []


def job_detail(key, current_root, key_of, lines=600):
    if key in _jobs:
        return {'job': _public(_jobs[key]), 'log': _read_log(_jobs[key], lines)}
    for p in registry.projects(current_root):
        if key_of(p['root']) == key:
            j = _last_job(key, p['root'])
            if not j:
                return {'job': None, 'log': []}
            try:
                log = Path(j['log']).read_text(encoding='utf-8', errors='replace').splitlines()[-lines:]
            except (OSError, KeyError):
                log = []
            return {'job': _public(j), 'log': log}
    return {'error': 'unknown project'}


# ---------------------------------------------------------------- job runner

def _save(j):
    try:
        d = Path(j.get('dir') or _jobdir(j['root'])); d.mkdir(parents=True, exist_ok=True)
        tmp = d / (j['id'] + '.tmp'); tmp.write_text(json.dumps(j, indent=1), encoding='utf-8'); tmp.replace(d / (j['id'] + '.json'))
    except OSError:
        pass


def _log(j, text):
    try:
        with open(j['log'], 'a', encoding='utf-8') as f:
            for line in str(text).splitlines() or ['']:
                f.write(time.strftime('%H:%M:%S ') + line + '\n')
    except OSError:
        pass


def _stream_line(line):
    """One readable line from Claude's stream-json output."""
    try:
        e = json.loads(line)
    except ValueError:
        return line.rstrip()[:400]
    t = e.get('type')
    if t == 'assistant':
        out = []
        for c in e.get('message', {}).get('content', []):
            if c.get('type') == 'text' and c.get('text', '').strip():
                out.append('agent: ' + c['text'].strip().replace('\n', ' ')[:400])
            elif c.get('type') == 'tool_use':
                i = c.get('input', {})
                out.append(f"tool {c.get('name')}: " + str(i.get('command') or i.get('file_path') or i.get('pattern') or i.get('description') or i.get('query') or '')[:240])
        return '\n'.join(out) or None
    if t == 'result':
        return f"agent finished: {e.get('subtype')} · turns {e.get('num_turns')} · cost ${e.get('total_cost_usd') or 0:.2f}\n" + str(e.get('result') or '')[:3000]
    if t == 'system' and e.get('subtype') == 'init':
        return f"agent started: model {e.get('model')} · session {e.get('session_id', '')[:8]}"
    return None


def _run(j, step, argv, fmt=None, timeout=900, input_text=None):
    """Run one step, streaming its output to the job log. Returns (exit code, collected stdout)."""
    st = next(s for s in j['steps'] if s['name'] == step)
    st.update(state='running', started=time.time()); _save(j)
    _log(j, f'==== {st["label"]}'); _log(j, '$ ' + ' '.join(str(a) if len(str(a)) < 120 else str(a)[:117] + '...' for a in argv))
    env = {**os.environ, 'AXONLOOP_PROJECT': j['root'], 'PYTHONIOENCODING': 'utf-8', 'AXONLOOP_UPDATER': '1'}
    for v in ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT'):
        env.pop(v, None)  # the agent is a fresh top-level session, not a child of whoever started the hub
    out = []
    try:
        p = subprocess.Popen(argv, cwd=j['root'], env=env, stdin=subprocess.PIPE if input_text else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
        _procs[j['key']] = p
        if input_text:
            try:
                p.stdin.write(input_text); p.stdin.close()  # the prompt goes in on stdin: cmd.exe cuts a multi-line argument at the first newline
            except OSError:
                pass
        t0 = time.time(); seen = [time.time()]

        def watchdog():  # the read loop blocks on a silent process, so time limits are enforced here
            while p.poll() is None:
                time.sleep(5)
                idle, total = time.time() - seen[0], time.time() - t0
                if idle > IDLE_LIMIT or total > timeout:
                    _log(j, f'watchdog: step stopped ({"no output for %ds" % idle if idle > IDLE_LIMIT else "over its %ds limit" % timeout})')
                    st['summary'] = 'stopped by watchdog: ' + ('no output' if idle > IDLE_LIMIT else 'time limit'); _kill(p); return
        threading.Thread(target=watchdog, daemon=True).start()
        for line in p.stdout:
            seen[0] = time.time()
            out.append(line)
            shown = fmt(line) if fmt else line.rstrip()
            if shown:
                _log(j, shown)
                if shown.startswith('agent: STEP:') or 'STEP:' in shown[:20]:
                    st['summary'] = shown.split('STEP:', 1)[1].strip()[:160]; _save(j)
        code = p.wait()
    except OSError as e:
        _log(j, f'could not start: {e}'); code = -1
    finally:
        _procs.pop(j['key'], None)
    if j.get('stop'):
        code = code or -2
    st.update(state='done' if code == 0 else 'failed', finished=time.time(), exit=code); _save(j)
    _log(j, f'---- {st["label"]}: {"ok" if code == 0 else "failed (exit %s)" % code}')
    return code, ''.join(out)


def _summ(text, keys):
    try:
        d = json.loads(text)
        return ', '.join(f'{k}: {len(d[k]) if isinstance(d.get(k), list) else d.get(k)}' for k in keys if k in d)
    except ValueError:
        return ''


def _work(j):
    fl = [sys.executable, str(Path(j['root'], '.axonloop/axonloop.py'))]
    try:
        code, out = _run(j, 'apply', fl + ['update', 'apply'] + (['--full'] if j['full'] else []))
        s = next(x for x in j['steps'] if x['name'] == 'apply')
        s['summary'] = _summ(out, ['from', 'to', 'updated', 'added', 'kept_edited', 'deleted_upstream', 'backup'])
        if code:
            raise RuntimeError('update apply failed')
        try:
            j['to'] = (Path(j['root'], '.axonloop/VERSION').read_text(encoding='utf-8').strip())
        except OSError:
            pass
        if j['stop']: raise RuntimeError('stopped')
        code, out = _run(j, 'setup', fl + ['project-setup', 'fix'], timeout=300)
        next(x for x in j['steps'] if x['name'] == 'setup')['summary'] = _summ(out, ['fixed'])
        if j['stop']: raise RuntimeError('stopped')
        _run(j, 'doctor', fl + ['doctor'], timeout=300)
        if j['stop']: raise RuntimeError('stopped')
        if j['agent']:
            exe = shutil.which('claude')
            if not exe:
                st = next(x for x in j['steps'] if x['name'] == 'agent')
                st.update(state='skipped', summary='Claude Code CLI not found on PATH'); _log(j, 'agent step skipped: claude not on PATH')
            else:
                prompt = AGENT_PROMPT.format(old=j.get('from') or '?', new=j.get('to') or '?')
                argv = [exe, '-p', prompt, '--output-format', 'stream-json', '--verbose', '--setting-sources', 'project,local',
                        '--permission-mode', 'acceptEdits', '--allowedTools',
                        'Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,TodoWrite,Task,Bash(python:*),Bash(py:*),Bash(git status:*),Bash(git diff:*),Bash(git log:*),Bash(node --check:*)']
                _run(j, 'agent', argv, fmt=_stream_line, timeout=3600)
        if j['stop']: raise RuntimeError('stopped')
        code, out = _run(j, 'verify', fl + ['project-setup', 'status'], timeout=120)
        vs = next(x for x in j['steps'] if x['name'] == 'verify')
        try:
            g = json.loads(out)
            gate = ('setup gate open (grandfathered); ' + f"{g.get('done')}/{g.get('total')} steps meet the current standard: run /axonloop-audit for the rest"
                    if g.get('grandfathered') else 'setup complete' if g.get('complete') else f"setup in progress {g.get('done')}/{g.get('total')}: work is blocked until /project-setup finishes")
        except (ValueError, AttributeError):
            gate = 'setup status unreadable'
        vs['summary'] = f"pinned {j.get('to')} · {gate}"
        _log(j, 'verify: ' + vs['summary'])
        j['state'] = 'done' if all(s['state'] in ('done', 'skipped') for s in j['steps']) else 'done with problems'
    except Exception as e:
        j['state'] = 'stopped' if j['stop'] else 'failed'
        _log(j, f'job {j["state"]}: {e}')
        for s in j['steps']:
            if s['state'] == 'pending':
                s['state'] = 'skipped'
    j['finished'] = time.time(); _save(j)
    _log(j, f'==== update job {j["state"]} in {int(j["finished"] - j["started"])}s')


def start_update(keys, full, agent, current_root, key_of):
    """Start one update job per selected project, each in its own thread (and its own agent)."""
    started = []
    for p in registry.projects(current_root):
        k = key_of(p['root'])
        if keys != 'all' and k not in keys:
            continue
        if not Path(p['root'], '.axonloop/axonloop.py').is_file():
            continue
        with _lock:
            if (_jobs.get(k) or {}).get('state') == 'running':
                continue
            jid = time.strftime('%Y%m%d-%H%M%S')
            d = _jobdir(p['root'])
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            steps = [('apply', 'Apply the update' + (' (full)' if full else '')), ('setup', 'Repair setup and CLAUDE.md'), ('doctor', 'Doctor check'),
                     ('agent', 'Updater agent adapts the project'), ('verify', 'Verify setup and version')]
            j = {'id': jid, 'key': k, 'name': p['name'], 'root': p['root'], 'full': bool(full), 'agent': bool(agent), 'stop': False,
                 'state': 'running', 'started': time.time(), 'from': p.get('pinned'), 'to': None, 'log': str(d / (jid + '.log')),
                 'steps': [{'name': n, 'label': l, 'state': 'pending' if (n != 'agent' or agent) else 'skipped'} for n, l in steps]}
            _jobs[k] = j
        _save(j)
        _log(j, f'update job for {p["name"]} at {p["root"]}: {j["from"]} -> newest installed engine' + (' (full)' if full else '') + (' with updater agent' if agent else ''))
        threading.Thread(target=_work, args=(j,), daemon=True).start()
        started.append(k)
    return {'started': started}


IDLE_LIMIT = int(os.environ.get('AXONLOOP_UPDATE_IDLE', '600'))  # seconds without output before a step counts as stuck


def _kill(p):
    """Kill a step and its children (the agent runs tools as child processes)."""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True, creationflags=NOWIN)
        else:
            p.kill()
    except OSError:
        pass


# ---------------------------------------------------------------- add projects, discover them, start agents

_disc = {'at': 0, 'items': []}
SKIP = ('\\appdata\\', '/appdata/', '\\temp\\', '/tmp/', '\\.claude\\', 'scratch', '\\windows\\')


def discover(force=False):
    """Folders Claude Code has worked in (~/.claude/projects/*/*.jsonl `cwd`), newest first, not yet in the hub.
    Temp, AppData and scratch folders are left out; each entry says whether AxonLoop is already installed there."""
    if not force and time.time() - _disc['at'] < 60:
        return _disc['items']
    base = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude') / 'projects'
    known = {str(Path(r).resolve()).casefold() for r in registry._load()}
    seen = {}
    try:
        dirs = [d for d in base.iterdir() if d.is_dir()]
    except OSError:
        dirs = []
    for d in dirs:
        try:
            files = sorted(d.glob('*.jsonl'), key=lambda f: f.stat().st_mtime, reverse=True)[:3]
        except OSError:
            continue
        for f in files:
            cwd = None
            try:
                with open(f, encoding='utf-8', errors='replace') as fh:
                    for _, line in zip(range(40), fh):
                        if '"cwd"' in line:
                            try:
                                cwd = json.loads(line).get('cwd')
                            except ValueError:
                                continue
                            if cwd:
                                break
            except (OSError, ValueError):
                continue
            if not cwd:
                continue
            low = cwd.casefold().replace('/', '\\') + '\\'
            if any(x in low for x in SKIP) and not os.environ.get('AXONLOOP_DISCOVER_ALL'):
                break
            try:
                root = Path(cwd).resolve()
            except OSError:
                break
            if not root.is_dir() or str(root).casefold() in known or root == root.parent:
                break
            k = str(root).casefold()
            m = f.stat().st_mtime
            if k not in seen or seen[k]['last_used'] < m:
                seen[k] = {'path': str(root), 'name': root.name, 'last_used': m, 'axonloop': (root / '.axonloop').is_dir(),
                           'git': (root / '.git').exists()}
            break
    _disc.update(at=time.time(), items=sorted(seen.values(), key=lambda x: -x['last_used'])[:40])
    return _disc['items']


SETUP_PROMPT = ('You are setting up AxonLoop in this project and you work unattended: never ask questions, decide and continue. '
                'Follow skill /project-setup step by step until python .axonloop/axonloop.py project-setup complete succeeds: analyse the project, '
                'record each step with project-setup record, tailor agents and skills, write the docs, import the plan. '
                'Before each step print one line that starts with STEP: and says what you are doing. Finish with a short report.')


def _agent_argv(prompt, mode):
    exe = shutil.which('claude')
    if not exe:
        return None
    perm = 'bypassPermissions' if mode == 'auto' else 'plan' if mode == 'plan' else 'acceptEdits'
    argv = [exe, '-p', '--output-format', 'stream-json', '--verbose', '--setting-sources', 'project,local', '--permission-mode', perm]  # the prompt goes in on stdin
    if perm == 'acceptEdits':
        argv += ['--allowedTools', 'Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,TodoWrite,Task,Bash(python:*),Bash(py:*),Bash(git status:*),'
                 'Bash(git diff:*),Bash(git log:*),Bash(node --check:*),Bash(npm test:*),Bash(cargo check:*),Bash(cargo test:*)']
    return argv


def _new_job(key, name, root, d, steps, **extra):
    with _lock:
        if (_jobs.get(key) or {}).get('state') == 'running':
            return None
        jid = time.strftime('%Y%m%d-%H%M%S')
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        j = {'id': jid, 'key': key, 'name': name, 'root': str(root), 'dir': str(d), 'stop': False, 'state': 'running', 'started': time.time(),
             'from': None, 'to': None, 'full': False, 'agent': False, 'log': str(Path(d) / (jid + '.log')),
             'steps': [{'name': n, 'label': l, 'state': 'pending'} for n, l in steps], **extra}
        _jobs[key] = j
    _save(j)
    return j


def _finish(j):
    if j['stop']:
        j['state'] = 'stopped'
    elif j['state'] == 'running':
        j['state'] = 'done' if all(s['state'] in ('done', 'skipped') for s in j['steps']) else 'failed'
    for s in j['steps']:
        if s['state'] == 'pending':
            s['state'] = 'skipped'
    j['finished'] = time.time(); _save(j)
    _log(j, f'==== {j.get("kind", "job")} {j["state"]} in {int(j["finished"] - j["started"])}s')


def _work_agent(j):
    try:
        argv = _agent_argv(j['prompt'], j.get('mode'))
        if not argv:
            _log(j, 'Claude Code CLI (claude) is not on PATH'); j['steps'][0]['state'] = 'failed'
        else:
            _run(j, 'agent', argv, fmt=_stream_line, timeout=int(j.get('timeout') or 7200), input_text=j['prompt'])
    except Exception as e:
        _log(j, f'agent job failed: {e}'); j['state'] = 'failed'
    _finish(j)


def start_agent(key, prompt, mode, current_root, key_of):
    """A headless Claude Code agent in a registered project, with the owner's prompt; its activity is logged like an update."""
    prompt = (prompt or '').strip()
    if not prompt:
        return {'error': 'Write what the agent should do.'}
    p = next((x for x in registry.projects(current_root) if key_of(x['root']) == key), None)
    if not p:
        return {'error': 'Unknown project.'}
    label = 'Agent: ' + (prompt[:60] + ('...' if len(prompt) > 60 else ''))
    j = _new_job(key, p['name'], p['root'], _jobdir(p['root']), [('agent', label)], kind='agent', prompt=prompt[:4000], mode=mode or 'edits')
    if not j:
        return {'error': 'This project already has a job running. Stop it or wait for it.'}
    _log(j, f'agent for {p["name"]} ({mode or "edits"} mode): {prompt}')
    threading.Thread(target=_work_agent, args=(j,), daemon=True).start()
    return {'started': [key]}


def set_mode(key, mode, current_root, key_of):
    """One click: switch a project to autonomous (full permissions, no prompts) or standard. Rewrites its settings and reads them back."""
    if mode not in ('autonomous', 'standard', 'force'):
        return {'error': 'Mode must be autonomous, standard or force.'}
    p = next((x for x in registry.projects(current_root) if key_of(x['root']) == key), None)
    if not p or not Path(p['root'], '.axonloop/axonloop.py').is_file():
        return {'error': 'Unknown project, or AxonLoop is not installed there.'}
    try:
        r = subprocess.run([sys.executable, str(Path(p['root'], '.axonloop/axonloop.py')), *(['perms', 'force'] if mode == 'force' else ['mode', mode])], cwd=p['root'], capture_output=True, text=True, timeout=120,
                           env={**os.environ, 'AXONLOOP_PROJECT': p['root']}, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return {'error': str(e)}
    if r.returncode:
        return {'error': (r.stderr or r.stdout).strip()[-300:] or 'Could not apply the mode.'}
    _disc['at'] = 0
    try:
        o = json.loads(r.stdout)
        if mode == 'force':
            o = {'mode': o.get('mode'), 'settings_default_mode': o['layers']['project']['default_mode']}
        return {'ok': True, **o, 'note': 'Start a new Claude Code session in the project for it to take effect.'}
    except ValueError:
        return {'ok': True}


def _work_install(j, setup_agent):
    from axonloop.paths import boot_argv
    root = j['root']
    try:
        if not Path(root, '.axonloop/axonloop.py').is_file():
            code, out = _run(j, 'install', [*boot_argv(), 'install', root, '--apply'] + (['--minimal'] if setup_agent else []), timeout=900)
            j['steps'][0]['summary'] = _summ(out, ['installed', 'version', 'agents', 'skills']) or ('ok' if code == 0 else 'failed')
            if code:
                raise RuntimeError('install failed')
        else:
            j['steps'][0].update(state='skipped', summary='AxonLoop already installed')
        fl = [sys.executable, str(Path(root, '.axonloop/axonloop.py'))]
        code, _ = _run(j, 'register', fl + ['projects', 'register', root], timeout=120)
        if code:
            raise RuntimeError('register failed')
        if setup_agent and not j['stop']:
            from axonloop.core import setup_agent as _sa
            argv = _sa.argv()  # separate Claude Code CLI session, every permission, all sub-agents
            if argv:
                _run(j, 'agent', argv, fmt=_stream_line, timeout=7200, input_text=_sa.prompt_for())
            else:
                next(s for s in j['steps'] if s['name'] == 'agent').update(state='skipped', summary='claude not on PATH')
    except Exception as e:
        _log(j, f'add project failed: {e}'); j['state'] = 'failed'
    _finish(j)


def add_project(path, install, setup_agent, key_of):
    """Add a folder to the hub: register it, installing AxonLoop first when it is missing, then (optionally) let an agent
    run /project-setup. Runs as a job with a live log."""
    try:
        root = Path(os.path.expandvars(os.path.expanduser(str(path or '').strip().strip('"')))).resolve()
    except (OSError, ValueError):
        return {'error': 'Not a valid path.'}
    if not str(path or '').strip() or not root.is_dir():
        return {'error': f'Folder not found: {root}'}
    if root == root.parent or root == Path.home().resolve():
        return {'error': 'Pick a project folder, not a drive or your home folder.'}
    has = (root / '.axonloop/axonloop.py').is_file()
    if not has and not install:
        return {'error': 'AxonLoop is not installed there. Tick "install AxonLoop" to add it.'}
    k = key_of(root)
    steps = [('install', 'Install AxonLoop'), ('register', 'Register in the hub')] + ([('agent', 'Setup agent runs /project-setup')] if setup_agent else [])
    j = _new_job(k, root.name, root, registry.HOME / 'hub-jobs' / k, steps, kind='add project')
    if not j:
        return {'error': 'A job is already running for this folder.'}
    _log(j, f'add project {root}' + ('' if has else ' (install AxonLoop)') + (' then run the setup agent' if setup_agent else ''))
    threading.Thread(target=_work_install, args=(j, setup_agent), daemon=True).start()
    _disc['at'] = 0
    return {'started': [k]}


def stop_update(key):
    j = _jobs.get(key)
    if not j or j.get('state') != 'running':
        return {'stopped': False}
    j['stop'] = True
    p = _procs.get(key)
    if p:
        try:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True, creationflags=NOWIN)
            else:
                p.kill()
        except OSError:
            pass
    _log(j, 'stop requested by the owner')
    return {'stopped': True}


PAGE = r'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AxonLoop Hub</title><style>
:root{--bg:#0d0f14;--card:#151922;--card2:#1b2030;--fg:#e7e9f0;--mut:#8a93a8;--line:#252b3a;--acc:#6ea8ff;--acc2:#a78bfa;--ok:#34d399;--warn:#fbbf24;--bad:#f87171;--run:#60a5fa}
@media (prefers-color-scheme: light){:root{--bg:#f5f6fa;--card:#fff;--card2:#f0f2f8;--fg:#171b26;--mut:#5b6478;--line:#e2e5ee;--acc:#2563eb;--acc2:#7c3aed;--ok:#059669;--warn:#b45309;--bad:#dc2626;--run:#2563eb}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1280px;margin:0 auto;padding:20px 16px 60px}.mut{color:var(--mut)}.small{font-size:12px}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;margin-bottom:18px}
h1{font-size:22px;margin:0;display:flex;align-items:center;gap:10px}.logo{width:28px;height:28px;border-radius:8px;background:linear-gradient(135deg,var(--acc),var(--acc2))}
h3{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--mut)}
button,select{background:var(--card2);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 11px;cursor:pointer;font:inherit}
button:hover{border-color:var(--acc)}button.pri{background:var(--acc);border-color:var(--acc);color:#fff}button.danger{color:var(--bad)}button:disabled{opacity:.45;cursor:default}
label.chk{display:inline-flex;gap:6px;align-items:center;color:var(--mut)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:18px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px}.stat b{display:block;font-size:22px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:14px}
@media (max-width:520px){.grid{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:12px;min-width:0}
.card h2{font-size:16px;margin:0;display:flex;gap:8px;align-items:center;flex-wrap:wrap}.root{font-size:12px;color:var(--mut);word-break:break-all;margin-top:2px}
.pill{font-size:11px;border-radius:99px;padding:2px 9px;border:1px solid var(--line);white-space:nowrap}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}.run{color:var(--run)}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.sec{border-top:1px solid var(--line);padding-top:10px}
.prog{height:6px;background:var(--line);border-radius:6px;overflow:hidden}.prog i{display:block;height:100%;background:var(--ok)}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block;background:var(--mut)}.dot.live{background:var(--run);box-shadow:0 0 0 0 var(--run);animation:pulse 1.6s infinite}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(96,165,250,.6)}70%{box-shadow:0 0 0 7px rgba(96,165,250,0)}100%{box-shadow:0 0 0 0 rgba(96,165,250,0)}}
.agents{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:4px}.agents li{display:flex;gap:8px;align-items:center;background:var(--card2);border-radius:8px;padding:5px 8px;min-width:0}
.agents li span.t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.steps{display:flex;gap:4px}.steps i{flex:1;height:6px;border-radius:4px;background:var(--line)}.steps i.done{background:var(--ok)}.steps i.running{background:var(--run);animation:blink 1s infinite alternate}.steps i.failed{background:var(--bad)}.steps i.skipped{background:repeating-linear-gradient(45deg,var(--line),var(--line) 3px,transparent 3px,transparent 6px)}
@keyframes blink{from{opacity:.5}to{opacity:1}}
.jobs{display:flex;flex-direction:column;gap:8px}.job{display:grid;grid-template-columns:minmax(120px,200px) 1fr auto;gap:12px;align-items:center;background:var(--card2);border-radius:10px;padding:8px 12px}
@media (max-width:640px){.job{grid-template-columns:1fr}}
pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;max-height:200px;overflow:auto;font-size:11px;white-space:pre-wrap;margin:0}
dialog{width:min(1000px,calc(100vw - 24px));max-height:calc(100vh - 40px);background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:14px;padding:0}
dialog::backdrop{background:rgba(0,0,0,.55)}.dh{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line)}
.db{display:grid;grid-template-columns:260px 1fr;gap:0;height:min(70vh,640px)}@media (max-width:700px){.db{grid-template-columns:1fr;height:auto}}
.sl{border-right:1px solid var(--line);padding:12px;overflow:auto}.sl div{padding:8px;border-radius:8px;margin-bottom:6px;background:var(--card2)}
#log{margin:0;border:0;border-radius:0;max-height:none;height:100%;font:12px/1.45 ui-monospace,Consolas,monospace;padding:12px;overflow:auto}
a{color:var(--acc);text-decoration:none}</style></head><body><main>
<header><div><h1><span class="logo"></span>AxonLoop Hub</h1><div class="mut small" id="eng">loading...</div></div>
<div class="row"><label class="chk" title="After applying, a separate Claude Code agent adapts each project to the new version"><input type="checkbox" id="withagent" checked> updater agent</label>
<button class="pri" id="addBtn">+ Add project</button><button id="refresh">Refresh</button><button id="all">Update all outdated</button><button id="allfull" title="Replaces edited managed files and deletes removed ones; every file is backed up first">Full update all</button></div></header>
<div class="stats" id="stats"></div>
<div class="panel" id="jobsPanel" hidden><h3>Jobs: updates, agents, new projects</h3><div class="jobs" id="jobs"></div></div>
<div class="panel" id="agentsPanel" hidden><h3>Agents working now</h3><ul class="agents" id="allAgents"></ul></div>
<div class="grid" id="grid"></div></main>
<dialog id="addDlg"><div class="dh"><b>Add a project</b><button onclick="addDlg.close()">Close</button></div>
<div style="padding:16px;display:flex;flex-direction:column;gap:12px;max-height:75vh;overflow:auto">
<div class="row"><input id="addPath" placeholder="Folder path, e.g. G:\Web Development\my-app" style="flex:1;min-width:0;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)"><button class="pri" onclick="addProject()">Add</button></div>
<div class="row small"><label class="chk"><input type="checkbox" id="addInstall" checked> install AxonLoop if missing</label><label class="chk"><input type="checkbox" id="addSetup" checked> then let an agent run /project-setup</label></div>
<div id="addMsg" class="small"></div>
<div><div class="row" style="justify-content:space-between"><h3 style="margin:0">Found in your Claude Code sessions</h3><button onclick="loadDisc(true)">Rescan</button></div><ul class="agents" id="disc"><li class="mut small">loading...</li></ul></div></div></dialog>
<dialog id="agentDlg"><div class="dh"><b id="agTitle">Start an agent</b><button onclick="agentDlg.close()">Close</button></div>
<div style="padding:16px;display:flex;flex-direction:column;gap:10px">
<textarea id="agPrompt" rows="6" placeholder="What should the agent do? e.g. Review the open blockers and fix what you can, or run /project-analyze" style="width:100%;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font:inherit"></textarea>
<div class="row small"><span class="mut">Quick:</span><button onclick="agQuick('Run skill /project-analyze and add any missing work to the plan.')">Analyze</button><button onclick="agQuick('Run skill /axonloop-audit and fix what it finds.')">Audit</button><button onclick="agQuick('Run skill /project-docs and bring the docs up to date.')">Docs</button><button onclick="agQuick('Work through the ready tasks in the plan following skill /project-run.')">Run plan</button></div>
<div class="row"><label class="small mut">Permissions <select id="agMode"><option value="auto">Full autonomy, no permission checks (default)</option><option value="edits">Edit files, run safe commands</option><option value="plan">Plan only, change nothing</option></select></label><span style="flex:1"></span><button class="pri" onclick="startAgent()">Start agent</button></div>
<div id="agMsg" class="small"></div></div></dialog>
<dialog id="dlg"><div class="dh"><div><b id="dTitle">Update</b> <span class="pill" id="dState"></span><div class="mut small" id="dSub"></div></div>
<div class="row"><label class="chk"><input type="checkbox" id="follow" checked> follow</label><button class="danger" id="dStop">Stop</button><button id="dClose">Close</button></div></div>
<div class="db"><div class="sl" id="dSteps"></div><pre id="log"></pre></div></dialog>
<script>
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ago=t=>{if(!t)return'';const s=Math.max(0,Date.now()/1000-t);return s<60?Math.round(s)+'s':s<3600?Math.round(s/60)+'m':Math.round(s/3600)+'h'};
const ICON={done:'&#10003;',running:'&#9679;',failed:'&#10007;',skipped:'&ndash;',pending:'&#9675;'};
const TONE={done:'ok',running:'run',failed:'bad','done with problems':'warn',stopped:'warn',interrupted:'warn',skipped:'mut',pending:'mut'};
let data=null,timer=null,openKey=null,logTimer=null;const detail={},tok={},outs={},agentsBy={},settingsBy={};
async function load(){try{const r=await fetch('/hub/overview',{cache:'no-store'});data=await r.json();render()}catch(e){$('#eng').textContent='Hub not reachable: '+e.message}
 const busy=data&&data.projects.some(p=>p.job&&p.job.state==='running');clearTimeout(timer);timer=setTimeout(load,busy?2500:15000)}
async function upd(keys,full){if(!keys.length)return;if(full&&!confirm('Full update replaces files you edited and deletes removed ones (all backed up first). Continue?'))return;
 const agent=$('#withagent').checked;
 const r=await fetch('/hub/update',{method:'POST',headers:{'Content-Type':'application/json','X-AxonLoop':'1'},body:JSON.stringify({keys,full,agent})});const d=await r.json();
 await load();if(d.started&&d.started.length===1)openLog(d.started[0])}
async function stopJob(k){await fetch('/hub/job/stop',{method:'POST',headers:{'Content-Type':'application/json','X-AxonLoop':'1'},body:JSON.stringify({key:k})});load()}
function strip(j){return `<div class="steps" title="${esc(j.steps.map(s=>s.label+': '+s.state).join('\n'))}">${j.steps.map(s=>`<i class="${s.state}"></i>`).join('')}</div>`}
function jobLine(j){const cur=j.steps.find(s=>s.state==='running');return cur?`${esc(cur.label)}${cur.summary?' &middot; '+esc(cur.summary):''}`:`${esc(j.state)} &middot; ${ago(j.finished||j.started)} ago`}
function render(){const e=data.engine,ps=data.projects;
 $('#eng').innerHTML=`Global engine <b>${esc(e.current||'?')}</b> &middot; ${e.installed.length} versions installed &middot; ${esc(e.home)}${e.claude?'':' &middot; <span class="warn">claude CLI not found: updater agent disabled</span>'}`;
 if(!e.claude)$('#withagent').checked=false,$('#withagent').disabled=true;
 const out=ps.filter(p=>p.outdated),run=ps.filter(p=>p.job&&p.job.state==='running');
 const allAg=Object.values(agentsBy).flat();
 $('#stats').innerHTML=[['Projects',ps.length],['Up to date',ps.length-out.length],['Outdated',out.length],['Updating',run.length],['Agents working',allAg.length]].map(([k,v])=>`<div class="stat"><span class="mut small">${k}</span><b>${v}</b></div>`).join('');
 $('#all').disabled=!out.length;
 const jobs=[...ps.filter(p=>p.job),...(data.other_jobs||[]).map(j=>({key:j.key,name:j.name,job:j}))];$('#jobsPanel').hidden=!jobs.length;
 $('#jobs').innerHTML=jobs.map(p=>{const j=p.job;return `<div class="job"><div><b>${esc(p.name)}</b><div class="small mut">${j.kind?esc(j.kind):`${esc(j.from||'?')} &rarr; ${esc(j.to||data.engine.current)}${j.full?' &middot; full':''}${j.agent?' &middot; agent':''}`}</div></div>
  <div>${strip(j)}<div class="small ${TONE[j.state]||''}" style="margin-top:4px">${jobLine(j)}</div></div>
  <div class="row"><button onclick="openLog('${p.key}')">View log</button>${j.state==='running'?`<button class="danger" onclick="stopJob('${p.key}')">Stop</button>`:''}</div></div>`}).join('');
 $('#agentsPanel').hidden=!allAg.length;
 $('#allAgents').innerHTML=allAg.map(a=>`<li><span class="dot live"></span><span class="t"><b>${esc(a.project)}</b> &middot; ${esc(a.label||a.type||'agent')}</span><span class="small mut">${esc(a.tool||'')} ${esc(a.configured_model||'')} ${a.started?ago(a.started):''}</span></li>`).join('');
 $('#grid').innerHTML=ps.map(card).join('')||'<p class="mut">No projects registered. Run <code>axonloop install DIR --apply</code> or <code>axonloop projects scan DIR</code>.</p>';
 ps.forEach(p=>{if(!detail[p.key])loadDetail(p.key)})}
function ago2(t){if(!t)return'';const x=Math.max(0,Date.now()/1000-t);return x<60?Math.round(x)+'s':x<3600?Math.round(x/60)+'m':Math.round(x/3600)+'h'}
function working(p){const w=((p.summary||{}).working)||[];
 if(!w.length)return '<div class="small mut">Nothing working right now.</div>';
 return `<div><div class="small mut" style="margin-bottom:4px">Working now (${w.length})</div><ul class="agents">${w.map(x=>`<li><span class="dot live"></span><span class="t"><b>Claude Code session</b> <span class="mono small">${esc(x.id)}</span> <span class="small mut">${esc(x.kind)} &middot; last signal ${ago2(x.last_signal)} ago${x.subagents?` &middot; ${x.subagents} subagent${x.subagents>1?'s':''}`:''}</span>${x.doing&&x.doing.length?`<div class="small mut">${x.doing.map(esc).join(' &middot; ')}</div>`:''}</span></li>`).join('')}</ul></div>`}
function testLine(p){const t=(p.summary||{}).tests;if(!t)return '';const l=t.latest;
 const last=l?`last run ${esc(l.status||'?')}${l.finished?' '+ago2(l.finished)+' ago':''}`:'no test run recorded yet';
 return `<div class="row small"><span class="mut">Tests: ${t.registered||0} registered &middot; ${last}${t.running?' &middot; <span class="run">running</span>':''}</span><span style="flex:1"></span><button onclick="runTests('${p.key}')" ${t.running||!t.registered?'disabled':''}>Run tests</button></div>`}
async function runTests(k){const d=await api(k,'tests/run',{});if(d.error)alert(d.error);setTimeout(load,1500)}
function card(p){const e=data.engine,s=p.summary||{},pr=s.progress||{},c=s.counts||{},j=p.job,run=j&&j.state==='running';
 const ver=p.outdated?`<span class="pill warn" title="pinned &rarr; global">${esc(p.pinned)} &rarr; ${esc(e.current)}</span>`:`<span class="pill ok">${esc(p.pinned||'?')}</span>`;
 return `<div class="card"><div><h2><span class="dot ${p.online?'live':''}" title="${p.online?'active in the hub':'loading'}"></span><span>${esc(p.name)}</span>${ver}${run?'<span class="pill run">updating</span>':''}</h2><div class="root">${esc(p.root)}</div></div>
 <div class="row small mut"><span>Setup: ${esc(p.setup||'n/a')}</span><span>&middot; mode <select onchange="setMode('${p.key}',this.value)" title="One click: rewrites this project's settings (autonomous = every permission, no prompts)">${['autonomous','standard'].map(m=>`<option ${m===p.mode?'selected':''}>${m}</option>`).join('')}</select></span><span>&middot; <a href="#" onclick="setMode('${p.key}','force');return false" title="Rewrite this project's Claude settings now, even if the files are read-only or locked">force settings</a> &middot; <a href="/p/${p.key}/#/permissions" title="Edit this project's permission rules">permissions</a></span>${p.engine?`<span>&middot; server ${esc(p.engine)}</span>`:''}</div>
 ${working(p)}
 ${testLine(p)}
 ${pr.total!=null?`<div><div class="row small mut">${pr.done||0}/${pr.total} tasks done (${pr.percent||0}%) &middot; running ${c.running||0} &middot; blocked ${c.blocked||0} &middot; review ${c.review||0}</div><div class="prog"><i style="width:${pr.percent||0}%"></i></div></div>`:''}
 <div class="row"><a href="${p.hub_url}#/overview"><button class="pri">Open dashboard</button></a>
  <button ${run?'disabled':''} onclick="upd(['${p.key}'],false)">${run?'Updating...':'Update'}</button><button ${run?'disabled':''} onclick="upd(['${p.key}'],true)">Full update</button><button ${run?'disabled':''} onclick="openAgent('${p.key}')">Start agent</button></div>
 ${j?`<div class="sec">${strip(j)}<div class="row small" style="margin-top:6px;justify-content:space-between"><span class="${TONE[j.state]||''}">Update: ${jobLine(j)}</span><button onclick="openLog('${p.key}')">View log</button></div></div>`:''}
 <div class="sec" id="x-${p.key}">${detail[p.key]||'<span class="mut small">loading runner, agents and actions...</span>'}</div></div>`}
async function api(k,path,body){const o=body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-Project-Token':tok[k]||''},body:JSON.stringify(body)};
 const r=await fetch(`/p/${k}/api/${path}`,o);let d;try{d=await r.json()}catch{d={error:r.status+' '+r.statusText}}if(!r.ok&&!d.error)d.error=r.status;return d}
async function wake(k){const el=document.getElementById('x-'+k);if(el)el.innerHTML='<span class="mut small">starting...</span>';await loadDetail(k);load()}
const DONE=['stopped','done','finished','interrupted','failed','error','cancelled','completed'];
async function loadDetail(k){const name=(data.projects.find(p=>p.key===k)||{}).name;try{const s=await api(k,'state');if(s.error)throw new Error(s.error);tok[k]=s.token;if(!settingsBy[k])loadSettings(k);
 const ag=((s.live||{}).agents||[]).filter(a=>!DONE.includes(a.display_status||a.status));agentsBy[k]=ag.map(a=>({...a,project:name}));
 const rn=s.runner||{},acts=s.actions||[],q=Object.values(s.questions||{}).filter(x=>!x.answered&&x.status!=='answered').length;
 detail[k]=`<div class="row" style="justify-content:space-between"><div class="row"><b>Runner</b><span class="pill ${rn.running?'run':''}">${rn.running?'running':esc(rn.state||'idle')}</span><span class="small mut">ready ${(s.startable||[]).filter(t=>t.startable).length} &middot; questions ${q}</span></div>
  ${rn.running?`<button class="danger" onclick="runner('${k}','stop')">Stop runner</button>`:`<button class="pri" onclick="runner('${k}','start')">Start runner</button>`}</div>
 <div class="row small" style="margin-top:8px"><span class="mut">Main agent</span>
  <select onchange="setSetting('${k}','runner_model',this.value)" title="Model of the main agent that starts and supervises the work (applies at the next start)">${['haiku','sonnet','opus'].map(m=>`<option ${m===((settingsBy[k]||{}).runner_model||'haiku')?'selected':''}>${m}</option>`).join('')}</select>
  <select onchange="setSetting('${k}','runner_effort',this.value)" title="Thinking effort of the main agent">${['low','medium','high'].map(m=>`<option ${m===((settingsBy[k]||{}).runner_effort||'low')?'selected':''}>${m}</option>`).join('')}</select>
  <span class="mut">${rn.running?'restart the runner to apply':'applies at start'}</span></div>
 <div style="margin-top:10px"><b>Agents</b> <span class="small mut">${ag.length} working</span>${ag.length?'<ul class="agents">'+ag.slice(0,10).map(a=>`<li><span class="dot live"></span><span class="t">${esc(a.label||a.type||'agent')}</span><span class="small mut">${esc(a.tool||'')} ${esc(a.configured_model||'')} ${a.started?ago(a.started):''}</span></li>`).join('')+'</ul>':''}</div>
 ${acts.length?`<div class="row" style="margin-top:10px"><select id="a-${k}" style="flex:1;min-width:0">${[...new Set(acts.map(a=>a.group))].map(g=>`<optgroup label="${esc(g)}">${acts.filter(a=>a.group===g).map(a=>`<option value="${esc(a.id)}" title="${esc(a.description)}">${esc(a.label)}</option>`).join('')}</optgroup>`).join('')}</select><button onclick="act('${k}')">Run action</button></div>`:'<div class="small mut" style="margin-top:8px">Actions need AxonLoop 0.7.6 or later in this project: update it.</div>'}
 ${outs[k]?`<details open style="margin-top:8px"><summary class="small">${esc(outs[k].title)}</summary><pre>${esc(outs[k].text)}</pre></details>`:''}`}
 catch(e){detail[k]=`<span class="bad small">Could not reach the dashboard: ${esc(e.message)}</span>`;agentsBy[k]=[]}
 const el=document.getElementById('x-'+k);if(el)el.innerHTML=detail[k]}
async function loadSettings(k){const d=await api(k,'settings');if(!d.error)settingsBy[k]=d;return d}
async function setMode(k,mode){const r=await fetch('/hub/mode',{method:'POST',headers:{'X-AxonLoop':'1','Content-Type':'application/json'},body:JSON.stringify({key:k,mode})});const d=await r.json();if(d.error)alert(d.error);else alert('Mode '+d.mode+' applied to .claude/settings.json ('+d.settings_default_mode+'). '+d.note);setTimeout(load,500)}
async function setSetting(k,key,val){const d=await api(k,'settings',{[key]:val});if(d.error){alert(d.error);return}settingsBy[k]=d;loadDetail(k)}
async function runner(k,a){const d=await api(k,'runner/'+a,{});if(d.error)alert(d.error);setTimeout(()=>loadDetail(k),1500)}
async function act(k){const id=document.getElementById('a-'+k).value;outs[k]={title:'Running '+id+'...',text:''};loadDetail(k);
 const d=await api(k,'actions/run',{action:id});const r=d.result||d;
 outs[k]={title:`${id}: ${d.error?'error':(r.ok===false?'failed':'done')}`,text:d.error?String(d.error):(r.steps||[]).map(st=>`$ ${st.command} (exit ${st.exit})\n${typeof st.output==='string'?st.output:JSON.stringify(st.output,null,1)}`).join('\n\n')||JSON.stringify(r,null,1)};loadDetail(k)}
async function openLog(k){openKey=k;const dl=$('#dlg');if(!dl.open)dl.showModal();await pollLog();clearInterval(logTimer);logTimer=setInterval(pollLog,1500)}
async function pollLog(){if(!openKey)return;const r=await fetch('/hub/job?key='+openKey,{cache:'no-store'});const d=await r.json();const j=d.job;if(!j)return;
 $('#dTitle').textContent=`${j.kind?j.kind[0].toUpperCase()+j.kind.slice(1):'Update'}: ${j.name}`;$('#dState').textContent=j.state;$('#dState').className='pill '+(TONE[j.state]||'');
 $('#dSub').textContent=`${j.kind?(j.prompt?j.prompt.slice(0,140)+' · ':''):(j.from||'?')+' -> '+(j.to||'...')+' · '}${j.full?'full · ':''}${j.agent?'with updater agent · ':''}started ${new Date(j.started*1000).toLocaleTimeString()}${j.finished?' · took '+Math.round(j.finished-j.started)+'s':''}`;
 $('#dStop').hidden=j.state!=='running';
 $('#dSteps').innerHTML=j.steps.map((s,i)=>`<div><b class="${TONE[s.state]||''}">${ICON[s.state]||''} ${i+1}. ${esc(s.label)}</b><div class="small mut">${esc(s.state)}${s.started?' &middot; '+Math.round((s.finished||Date.now()/1000)-s.started)+'s':''}${s.exit!=null&&s.exit!==0?' &middot; exit '+s.exit:''}</div>${s.summary?`<div class="small">${esc(s.summary)}</div>`:''}</div>`).join('');
 const L=$('#log');L.textContent=d.log.join('\n');if($('#follow').checked)L.scrollTop=L.scrollHeight;
 if(j.state!=='running'){clearInterval(logTimer);logTimer=null}}
$('#dClose').onclick=()=>{$('#dlg').close();openKey=null;clearInterval(logTimer)};$('#dStop').onclick=()=>openKey&&stopJob(openKey);
const addDlg=$('#addDlg'),agentDlg=$('#agentDlg');let agKey=null;
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json','X-AxonLoop':'1'},body:JSON.stringify(b)});return r.json()}
async function loadDisc(refresh){$('#disc').innerHTML='<li class="mut small">scanning Claude Code sessions...</li>';const d=await (await fetch('/hub/discover'+(refresh?'?refresh=1':''),{cache:'no-store'})).json();
 $('#disc').innerHTML=d.length?d.map(x=>`<li><span class="dot ${x.axonloop?'live':''}" title="${x.axonloop?'AxonLoop installed':'no AxonLoop yet'}"></span><span class="t"><b>${esc(x.name)}</b> <span class="small mut">${esc(x.path)}</span></span><span class="small mut">${ago(x.last_used)} ago</span><button onclick="addProject(${esc(JSON.stringify(x.path))})">${x.axonloop?'Add':'Install + add'}</button></li>`).join(''):'<li class="mut small">No other project folders found in your Claude Code sessions.</li>'}
async function addProject(path){path=path||$('#addPath').value;$('#addMsg').textContent='';const d=await post('/hub/add',{path,install:$('#addInstall').checked,setup_agent:$('#addSetup').checked});
 if(d.error){$('#addMsg').innerHTML=`<span class="bad">${esc(d.error)}</span>`;return}addDlg.close();await load();openLog(d.started[0])}
function openAgent(k){agKey=k;const p=data.projects.find(x=>x.key===k);$('#agTitle').textContent='Start an agent in '+(p?p.name:'');$('#agMsg').textContent='';agentDlg.showModal();$('#agPrompt').focus()}
function agQuick(t){$('#agPrompt').value=t}
async function startAgent(){const mode=$('#agMode').value;
 const d=await post('/hub/agent',{key:agKey,prompt:$('#agPrompt').value,mode});if(d.error){$('#agMsg').innerHTML=`<span class="bad">${esc(d.error)}</span>`;return}
 agentDlg.close();$('#agPrompt').value='';await load();openLog(agKey)}
$('#addBtn').onclick=()=>{addDlg.showModal();loadDisc(false)};
$('#refresh').onclick=()=>{Object.keys(detail).forEach(k=>delete detail[k]);load()};
$('#all').onclick=()=>upd(data.projects.filter(p=>p.outdated).map(p=>p.key),false);$('#allfull').onclick=()=>upd(data.projects.map(p=>p.key),true);
setInterval(()=>{if(!data)return;data.projects.forEach(p=>loadDetail(p.key));render()},10000);
load();</script></body></html>'''
