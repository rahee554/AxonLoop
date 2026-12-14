"""Localhost dashboard, no third-party dependencies."""

import argparse, collections, json, os, re, select, shutil, socket, webbrowser, threading, secrets, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from axonloop.core.agent_manager import snapshot
from axonloop.core import registry
from axonloop.core import insights
from axonloop.core import lessons
from axonloop.core import testruns
from axonloop.core import logview
from axonloop.core import status as fl_status
from axonloop.dashboard import wsproto
from axonloop.core.task_manager import P, ROOT, ENV, read, stats, load, atomic, ready, transaction, event, require

TOKEN = secrets.token_urlsafe(32)
from axonloop.paths import ENGINE, cli_argv, cli_env

UI = ENGINE / 'dashboard/frontend'
LOG = P / 'logs'


def telemetry():
    if not LOG.exists():
        return []
    result = []
    for f in sorted(LOG.glob('activity-*.json'), reverse=True)[:150]:
        try:
            result.append(load(f))
        except (ValueError, OSError):
            pass
    return result


def frontmatter(path):
    meta = {}
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return meta
    if not lines or lines[0].strip() != '---':
        return meta
    for line in lines[1:40]:
        if line.strip() == '---':
            break
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta


INTEGRATIONS = [
    ('Claude Code', '.claude/CLAUDE.md', 'agents, skills, hooks, permissions'),
    ('Shared contract (Codex, Cursor, Copilot, Jules, Amp…)', 'AGENTS.md', 'reads AGENTS.md natively'),
    ('Gemini CLI', 'GEMINI.md', 'or set contextFileName to AGENTS.md'),
    ('Cursor rules', '.cursor/rules', 'optional project rules'),
    ('GitHub Copilot', '.github/copilot-instructions.md', 'optional'),
    ('Codex config', '.codex', 'optional local config'),
]


def roster():
    agents = []
    for f in sorted((ROOT / '.claude/agents').glob('*.md')):
        m = frontmatter(f)
        name = m.get('name', f.stem)
        group = 'critic' if name.startswith('critic-') else 'worker' if name.startswith('implementer') else 'specialist'
        agents.append(
            {
                'name': name,
                'description': m.get('description', ''),
                'model': m.get('model', 'inherit'),
                'effort': m.get('effort', ''),
                'group': group,
            }
        )
    skills = []
    for f in sorted((ROOT / '.claude/skills').glob('*/SKILL.md')):
        m = frontmatter(f)
        skills.append({'name': m.get('name', f.parent.name), 'description': m.get('description', '')})
    integrations = [{'name': n, 'path': p, 'note': d, 'present': (ROOT / p).exists()} for n, p, d in INTEGRATIONS]
    return {'agents': agents, 'skills': skills, 'integrations': integrations}


STATIC_TYPES = {
    '.html': 'text/html',
    '.js': 'text/javascript',
    '.css': 'text/css',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.woff2': 'font/woff2',
}


def static_file(path):
    """Map a URL path to a whitelisted file under frontend/ or assets/, or None. No listings, no escapes."""
    if path == '/':
        path = '/index.html'
    parts = path[1:].split('/')
    if not path.startswith('/') or any(not x or x.startswith('.') or any(c in x for c in ':\\\x00') for x in parts):
        return None
    roots = [ENGINE / 'dashboard/assets'] if parts[0] == 'assets' else [UI, ENGINE / 'dashboard/assets']
    if parts[0] == 'assets':
        parts = parts[1:]
    for base in roots:
        base = base.resolve()
        file = base.joinpath(*parts).resolve() if parts else base
        if file.suffix.lower() in STATIC_TYPES and file.is_relative_to(base) and file.is_file():
            return file
    return None


def runner_state():
    try:
        st = json.loads((P / 'runtime/runner/runner.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        st = {}
    pid = st.get('supervisor_pid')
    if pid:
        try:
            from axonloop.scripts import runner as _r

            st['running'] = _r.alive(pid)
        except Exception:
            st['running'] = False
    else:
        st['running'] = False
    log = Path(st['log']) if st.get('log') else None
    if log and log.is_file():
        try:
            from axonloop.scripts import runner as _r

            with open(log, 'rb') as f:
                f.seek(max(0, log.stat().st_size - 60000))
                lines = f.read().decode('utf-8', 'replace').splitlines()[1:]
            st['log_tail'] = [_r._short(l) for l in lines if l.strip()][-30:]
        except Exception:
            pass
    try:
        from axonloop.core import runnersession as _rs
        from axonloop.scripts import runner as _r

        st['session'] = _rs.info(P / 'runtime/runner', _r.alive, P)
    except Exception:
        st['session'] = {'alive': False, 'session_id': None, 'model': 'haiku'}
    st['clis'] = {c: bool(shutil.which(c)) for c in ('claude', 'codex')}
    try:
        from axonloop.scripts import runner as _r

        st['trusted'], st['trust_note'] = _r.trusted('claude')
    except Exception:
        st['trusted'], st['trust_note'] = None, ''
    return st


def startable(s):
    """Planned tasks whose dependencies are done, in priority order, with whether a run could take them right now."""
    from axonloop.core.task_manager import capacity, conflict, active

    run = active(s)
    h = load(ENV).get('health', {})
    backlog = sum(t['status'] == 'review' for t in s['tasks'].values())
    over = h.get('enforce_review_limit', True) and backlog > h.get('max_review_backlog', 10)
    out = []
    for t in sorted(s['tasks'].values(), key=lambda z: (-z.get('priority', 50), z['id'])):
        if not ready(s, t):
            continue
        why = []
        if not capacity(s, t['model']):
            why.append('Agent quota for this model is full')
        if any(conflict(t['files'], r['files']) for r in run):
            why.append('Its files belong to a running task')
        if over:
            why.append(f'Review backlog is {backlog}: review before starting new work')
        out.append(
            {
                'id': t['id'],
                'title': t['title'],
                'priority': t.get('priority', 50),
                'model': t['model'],
                'risk': t.get('risk', 'normal'),
                'phase': t.get('phase'),
                'files': t['files'][:6],
                'startable': not why,
                'why': why,
            }
        )
    return out


def working_now(live):
    """Sessions doing work right now (main Claude Code sessions, e.g. in VS Code) with their running subagents: what the hub shows."""
    agents = live.get('agents') or []
    out = []
    for x in live.get('sessions') or []:
        if x.get('display_status') != 'running':
            continue
        mine = [a for a in agents if a.get('session_id') == x['id'] and a.get('display_status') in ('running', 'unconfirmed')]
        out.append(
            {
                'id': str(x['id'])[:8],
                'kind': x.get('kind') or 'interactive',
                'last_signal': x.get('updated'),
                'started': x.get('started'),
                'subagents': len(mine),
                'doing': [(a.get('label') or a.get('type') or 'subagent')[:80] for a in mine[:3]],
            }
        )
    return out


def tests_now(s):
    try:
        from axonloop.core import testruns

        sm = testruns.summary()
        latest = sm.get('latest') or None
        return {
            'registered': len(s.get('tests') or {}),
            'running': bool(sm.get('running')),
            'latest': {k: latest.get(k) for k in ('id', 'status', 'started', 'finished', 'passed', 'failed', 'exit') if k in latest}
            if isinstance(latest, dict)
            else None,
            'command': (sm.get('command') or {}).get('argv'),
        }
    except Exception as exc:
        return {'registered': len(s.get('tests') or {}), 'error': type(exc).__name__}


CHANGELOG_ACTIONS = ('commit', 'complete', 'reopen', 'fix-planned', 'finding-verified', 'decision', 'settings-update')


def _load_or(path, default):
    """A JSON file under the runtime folder, or `default` when it is not there yet."""
    return load(path) if path.exists() else default


def _plan_section(s):
    """The plan as the dashboard shows it: tasks, history, decisions, questions, tests, findings, commits."""
    return {
        'tasks': [{**{k: v for k, v in t.items() if k != 'lease'}, 'ready': ready(s, t)} for t in s['tasks'].values()],
        'events': s['events'][-100:][::-1],
        'decisions': s['decisions'][-300:][::-1],
        'questions': s.get('questions', {}),
        'tests': s['tests'],
        'findings': s['findings'],
        'changelog': [e for e in reversed(s['events']) if e['action'] in CHANGELOG_ACTIONS][:100],
        'commits': s['commits'],
        'backups': s['backups'],
        'startable': startable(s),
        'lessons': lesson_state(),
        'autopilot': autopilot_state(s),
    }


def _runtime_section():
    """Everything that is not in the plan: environment, update, runner, maintenance, logs, test runs, roster."""
    return {
        'activity': telemetry(),
        'environment': _load_or(P / 'runtime/environment-report.json', {}),
        'update': _load_or(P / 'runtime/update.json', {}),
        'maintenance': _load_or(P / 'runtime/maintenance.json', {}),
        'runner': runner_state(),
        'roster': roster(),
        'version': (P / 'VERSION').read_text().strip() if (P / 'VERSION').exists() else '',
        'logs': {
            'count': sum(1 for f in LOG.glob('*') if f.is_file()),
            'bytes': sum(f.stat().st_size for f in LOG.glob('*') if f.is_file()),
        },
        'testruns': testruns.summary(),
        'actions': actions_catalog(),
        'token': TOKEN,
        'root': str(ROOT),
        'projects': registry.projects(ROOT),
    }


def build_state():
    s = read()
    st = stats(s)
    ins = insights.compute(s, load(ENV))
    live = snapshot()
    registry.write_summary(
        ROOT,
        {
            'counts': st['counts'],
            'progress': ins.get('progress'),
            'warnings': len(ins.get('warnings', [])),
            'onboarded': s['project'].get('onboarded'),
            'updated': time.time(),
            'working': working_now(live),
            'tests': tests_now(s),
        },
    )
    return {'stats': st, 'insights': ins, 'live': live, 'policy': load(ENV), **_plan_section(s), **_runtime_section()}


def actions_catalog():
    try:
        from axonloop.dashboard import actions

        return actions.catalog()
    except Exception:
        return []


def autopilot_state(s):
    try:
        from axonloop.core import autopilot

        return {
            'settings': autopilot.settings(),
            'last': autopilot.last(),
            'supervisor_pending': [q['id'] for q in autopilot.pending_for_supervisor(s)],
        }
    except Exception:
        return {}


def lesson_state():
    d = lessons.load()
    items = sorted(lessons.live(d), key=lambda x: -x['confidence'])[:300]
    return {
        'summary': lessons.summary(),
        'items': [
            {k: x[k] for k in ('id', 'category', 'kind', 'text', 'tags', 'confidence', 'hits', 'created', 'expires', 'tasks')}
            for x in items
        ],
        'categories': {c: l for c, l in lessons.CATEGORIES.items()},
    }


def _fingerprint():
    def fp(p):
        try:
            st = p.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (0, 0)

    from axonloop.core import agent_manager as _am

    files = [
        P / 'project/plan.db',
        P / 'project/plan.db-wal',
        ENV,
        P / 'runtime/environment-report.json',
        P / 'runtime/maintenance.json',
        P / 'runtime/runner/runner.json',
        P / 'runtime/update.json',
        ROOT / '.mcp.json',
        ROOT / '.claude/settings.json',
        P / 'project/lessons.json',
    ]
    try:
        log = json.loads((P / 'runtime/runner/runner.json').read_text(encoding='utf-8')).get('log')
    except (OSError, ValueError):
        log = None
    if log:
        files.append(Path(log))
    return (tuple(fp(p) for p in files), _am.stamp(), testruns.stamp(), logview.stamp(), int(time.time() // 10))


_VOLATILE = re.compile(r'"(?:updated|seen)":\s*-?\d+(?:\.\d+)?')


def _norm(v):
    return _VOLATILE.sub('', json.dumps(v, sort_keys=True, ensure_ascii=False))


class Live:
    """One change tracker per server: rebuilds the state when something changed and keeps recent deltas for WebSocket clients."""

    def __init__(self):
        self.cv = threading.Condition()
        self.lock = threading.Lock()
        self.epoch = secrets.token_hex(4)
        self.seq = int(time.time())
        self.log = collections.deque(maxlen=200)
        self.state = None
        self.nk = {}
        self.nt = {}
        self.fp = None
        self.clients = 0
        self.thread = None

    def poll(self):
        """Rebuild and diff if anything changed since the last call. Returns the current seq."""
        with self.lock:
            fp = _fingerprint()
            if self.state is not None and fp == self.fp:
                return self.seq
            new = build_state()
            self.fp = fp
            nk = {k: _norm(v) for k, v in new.items() if k != 'tasks'}
            nt = {t['id']: _norm(t) for t in new['tasks']}
            if self.state is not None:
                delta = {}
                sets = {k: new[k] for k in nk if nk[k] != self.nk.get(k)}
                if sets:
                    delta['set'] = sets
                up = [t for t in new['tasks'] if nt[t['id']] != self.nt.get(t['id'])]
                rm = [i for i in self.nt if i not in nt]
                if up or rm:
                    delta['tasks'] = {'upsert': up, 'remove': rm}
                if delta:
                    with self.cv:
                        self.seq += 1
                        self.log.append((self.seq, delta))
                        self.cv.notify_all()
            self.state, self.nk, self.nt = new, nk, nt
            return self.seq

    def snapshot(self):
        self.poll()
        with self.lock:
            return self.seq, self.state

    def after(self, seq):
        """Deltas newer than seq, or None when the client fell behind the buffer (it needs a snapshot)."""
        with self.cv:
            if seq > self.seq:
                return None
            items = [x for x in self.log if x[0] > seq]
            if items and items[0][0] != seq + 1:
                return None
            if not items and seq < self.seq:
                return None
            return items

    def wait(self, seq, timeout):
        with self.cv:
            self.cv.wait_for(lambda: self.seq > seq, timeout)

    def attach(self):
        with self.cv:
            self.clients += 1
            if self.thread is None:
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()

    def detach(self):
        with self.cv:
            self.clients -= 1

    def _loop(self):
        while True:
            try:
                with self.cv:
                    if self.clients <= 0:
                        self.cv.wait(5)
                    if self.clients <= 0:
                        continue
                self.poll()
            except Exception as exc:
                print('Live:', type(exc).__name__, file=sys.stderr)
            time.sleep(1)


LIVE = Live()


class Server(ThreadingHTTPServer):
    # One port, one project. Python's default SO_REUSEADDR lets a second process bind the same port on Windows,
    # so two projects' dashboards would silently share a URL.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def api_get(self, path, q):
        if path == '/api/status':
            return fl_status.collect(load(ENV), runner_state(), probe=q.get('probe', '1') != '0', force=q.get('fresh') == '1')
        if path == '/api/startable':
            s = read()
            items = startable(s)
            return {
                'tasks': items,
                'next': next((t['id'] for t in items if t['startable']), None),
                'runner': {k: runner_state().get(k) for k in ('running', 'state')},
            }
        if path == '/api/tests/runs':
            return {'runs': testruns.list_runs(int(q.get('limit', 30))), 'command': testruns.command(), 'running': bool(testruns._active)}
        if path == '/api/tests/command':
            return testruns.command()
        if path.startswith('/api/tests/runs/'):
            return testruns.get(path.rsplit('/', 1)[1], int(q.get('tail', 400)))
        if path == '/api/logs':
            return {'sources': logview.sources()}
        return logview.read(path.rsplit('/', 1)[1], q.get('file'), int(q.get('tail', 300)), q.get('q', ''))

    def api_get070(self, path, q):
        from axonloop.core import runnerchat
        from axonloop.dashboard import api070

        rdir = P / 'runtime/runner'
        if path == '/api/runner':
            return runner_state()
        if path == '/api/runner/log':
            n = int(q.get('lines', 200))
            require(n >= 1, 'lines must be positive')
            n = min(n, 1000)
            try:
                log = json.loads((rdir / 'runner.json').read_text(encoding='utf-8')).get('log')
            except (OSError, ValueError):
                log = None
            require(log, 'No runner log available')
            return {'lines': runnerchat.tail_log(log, P / 'runtime', n), 'log': Path(log).name}
        if path == '/api/runner/chat':
            from axonloop.core import runnersession

            return {'messages': runnersession.transcript_chat(rdir, 300)}
        if path == '/api/mcp/status':
            return api070.mcp_status(ROOT)
        if path == '/api/perms':
            from axonloop.core import perms

            return perms.show(ROOT)
        if path == '/api/envcmds':
            from axonloop.dashboard import envview

            return envview.show(ROOT)
        if path == '/api/ecosystem':
            from axonloop.core import ecolib

            return {'scan': ecolib.last(ROOT), 'research': ecolib.last_research(ROOT), 'footprint': ecolib.footprint(ROOT)}
        if path == '/api/update':
            return api070.update_info(P, (P / 'VERSION').read_text().strip() if (P / 'VERSION').exists() else '')
        return api070.read_settings(P)

    def post070(self, x):
        """New 0.7 POST routes. Returns the JSON-able result, or None when the path is not one of them."""
        from axonloop.core import runnerchat
        from axonloop.dashboard import api070

        if self.path == '/api/runner/message':
            require(isinstance(x, dict), 'JSON object required')
            rec = runnerchat.add_message(P / 'runtime/runner', x.get('text'))
            return {'ok': True, 'id': rec['id'], 'ts': rec['ts']}
        if self.path == '/api/update/apply':
            r = subprocess.run(
                cli_argv('update', 'apply', '--mode', 'global'), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=300
            )
            require(r.returncode == 0, (r.stderr or r.stdout).strip()[-400:] or 'Update failed')
            try:
                return json.loads(r.stdout)
            except ValueError:
                return {'ok': True, 'output': r.stdout.strip()[-2000:]}
        if self.path == '/api/settings' and isinstance(x, dict) and 'total' not in x:
            return api070.write_settings(P, x)
        if self.path == '/api/ecosystem':
            # Scan / research / adjust run as CLI commands; results are cached in .axonloop/runtime/ecosystem.json and read back by GET.
            act = x.get('action') if isinstance(x, dict) else None
            require(act in ('scan', 'research', 'adjust', 'search'), 'Unknown ecosystem action')
            args = ['ecosystem', act]
            if act == 'adjust':
                args.append('--apply')
            if act == 'search':
                require(str(x.get('text', '')).strip(), 'Type what to look for')
                args += [str(x['text'])[:200]]
            r = subprocess.run(cli_argv(*args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=240)
            require(r.returncode == 0, (r.stderr or r.stdout).strip()[-500:] or 'Ecosystem command failed')
            with transaction() as s:
                event(s, 'ecosystem-' + act)
            from axonloop.core import ecolib

            out = {'scan': ecolib.last(ROOT), 'research': ecolib.last_research(ROOT), 'footprint': ecolib.footprint(ROOT)}
            if act in ('adjust', 'search'):
                try:
                    out['result'] = json.loads(r.stdout)
                except ValueError:
                    pass
            return out
        if self.path == '/api/perms':
            # Owner edits this project's permissions; the CLI does the work (rules kept in environment.json, settings regenerated, written by force, read back).
            act = x.get('action') if isinstance(x, dict) else None
            rules = [r for r in (x.get('rules') or []) if isinstance(r, str) and r.strip()] if isinstance(x, dict) else []
            require(act in ('allow', 'ask', 'deny', 'remove', 'default-mode', 'preset', 'force', 'reset'), 'Unknown permissions action')
            if act in ('allow', 'ask', 'deny', 'remove'):
                require(rules, 'Give at least one rule, for example Bash(cargo *)')
            if act in ('default-mode', 'preset'):
                rules = [str(x.get('value', ''))]
            r = subprocess.run(cli_argv('perms', act, *rules), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=180)
            require(r.returncode == 0, (r.stderr or r.stdout).strip()[-500:] or 'Could not change the permissions')
            with transaction() as s:
                event(s, 'permissions-change', action=act, rules=rules[:5])
            try:
                return json.loads(r.stdout)
            except ValueError:
                return {'ok': True, 'output': r.stdout.strip()[-1500:]}
        if self.path == '/api/envcmds':
            # Owner runs one environment action from the page; names and statuses come back, never a .env value.
            from axonloop.dashboard import envview

            require(isinstance(x, dict) and x.get('action') in envview.ACTIONS, 'Unknown environment action')
            res = envview.act(ROOT, x['action'], x.get('ids'))
            with transaction() as s:
                event(s, 'environment-' + x['action'])
            return res
        if self.path == '/api/mode':
            # Owner switches the mode in the UI: environment.json and .claude/settings.json are rewritten together (configure --apply), then read back.
            require(
                isinstance(x, dict) and x.get('mode') in ('standard', 'autonomous'),
                'Mode must be standard or autonomous (dev mode needs the CLI: configure --mode dev --isolated)',
            )
            args = (
                ['configure', '--full', '--apply']
                if x['mode'] == 'autonomous'
                else ['configure', '--mode', 'standard', '--bypass', 'off', '--apply']
            )
            r = subprocess.run(cli_argv(*args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=120)
            require(r.returncode == 0, (r.stderr or r.stdout).strip()[-400:] or 'Could not apply the mode')
            try:
                cfg = json.loads((ROOT / '.claude/settings.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                cfg = {}
            applied = load(ENV).get('mode')
            require(applied == x['mode'], 'The mode was not saved')
            with transaction() as s:
                event(s, 'mode-change', mode=x['mode'])
            return {
                'ok': True,
                'mode': applied,
                'default_mode': (cfg.get('permissions') or {}).get('defaultMode'),
                'note': 'Applied to .claude/settings.json. Start a new Claude Code session for it to take effect.',
            }
        if self.path == '/api/actions/run':
            from axonloop.dashboard import actions

            require(isinstance(x, dict) and isinstance(x.get('action'), str), 'Give an action id')
            res = actions.run(x['action'])
            try:
                with transaction() as s:
                    event(s, 'owner-action', action=x['action'], ok=res['ok'])
            except Exception:
                pass
            return res
        if self.path == '/api/autopilot':
            # owner toggles: {decisions:{mode,auto_after_minutes,supervisor_timeout_minutes}, blockers:{auto_unblock,auto_continue}, run:true}
            from axonloop.core import autopilot

            require(isinstance(x, dict), 'JSON object required')
            out = {}
            if x.get('decisions') or x.get('blockers'):
                with transaction() as s:
                    out['settings'] = autopilot.save(x)
                    event(s, 'settings-update', autopilot=out['settings'])
            if x.get('run') or out:
                out['run'] = autopilot.run('dashboard')
            return out
        return None

    def websocket(self, query):
        """RFC 6455 endpoint: a full snapshot on connect (or the missed deltas when ?since=SEQ&epoch=E still fits), then deltas."""
        from urllib.parse import parse_qs

        key = self.headers.get('Sec-WebSocket-Key', '')
        origin = self.headers.get('Origin')
        if not wsproto.is_upgrade(self.headers) or self.headers.get('Sec-WebSocket-Version') != '13' or not key:
            self.send_error(400, 'WebSocket upgrade required')
            return
        port = self.server.server_port
        if origin and origin not in (f'http://127.0.0.1:{port}', f'http://localhost:{port}'):
            self.send_error(403)
            return
        q = {k: v[0] for k, v in parse_qs(query).items()}
        try:
            since = int(q.get('since', -1))
        except ValueError:
            since = -1
        sock = self.connection
        sock.sendall(wsproto.handshake_response(key))
        self.close_connection = True
        send = lambda obj: sock.sendall(wsproto.encode_frame(wsproto.OP_TEXT, json.dumps(obj, ensure_ascii=False)))
        reader = wsproto.Reader(sock)
        LIVE.attach()
        last_rx = last_ping = time.time()
        try:
            seq, state = LIVE.snapshot()
            missed = LIVE.after(since) if since >= 0 and q.get('epoch') == LIVE.epoch else None
            if missed is not None:
                send({'type': 'hello', 'epoch': LIVE.epoch, 'seq': since, 'resumed': True})
                sent = since
                for n, delta in missed:
                    send({'type': 'delta', 'epoch': LIVE.epoch, 'seq': n, **delta})
                    sent = n
            else:
                send({'type': 'snapshot', 'epoch': LIVE.epoch, 'seq': seq, 'state': state})
                sent = seq
            while True:
                LIVE.wait(sent, 0.5)
                items = LIVE.after(sent)
                if items is None:
                    seq, state = LIVE.snapshot()
                    send({'type': 'snapshot', 'epoch': LIVE.epoch, 'seq': seq, 'state': state})
                    sent = seq
                else:
                    for n, delta in items:
                        send({'type': 'delta', 'epoch': LIVE.epoch, 'seq': n, **delta})
                        sent = n
                if select.select([sock], [], [], 0)[0]:
                    if not reader.feed():
                        break
                    last_rx = time.time()
                    for op, data in reader.frames():
                        if op == wsproto.OP_PING:
                            sock.sendall(wsproto.encode_frame(wsproto.OP_PONG, data))
                        elif op == wsproto.OP_CLOSE:
                            sock.sendall(wsproto.close_frame())
                            return
                        elif op == wsproto.OP_TEXT:
                            try:
                                msg = json.loads(data.decode('utf-8'))
                            except ValueError:
                                continue
                            if isinstance(msg, dict) and msg.get('type') == 'ping':
                                send({'type': 'pong', 'seq': sent})
                now = time.time()
                if now - last_ping > 20:
                    sock.sendall(wsproto.encode_frame(wsproto.OP_PING, b'fl'))
                    last_ping = now
                if now - last_rx > 75:
                    sock.sendall(wsproto.close_frame(1001, 'idle'))
                    return
        except (OSError, ConnectionError, ValueError):
            pass
        finally:
            LIVE.detach()

    # GET routes. The first family is answered by api_get070, the second by api_get; anything else is a static file.
    GET_070 = frozenset(
        ('/api/runner', '/api/runner/log', '/api/runner/chat', '/api/mcp/status', '/api/update', '/api/settings', '/api/perms', '/api/ecosystem', '/api/envcmds')
    )
    GET_BASE = frozenset(('/api/status', '/api/startable', '/api/tests/runs', '/api/tests/command', '/api/logs'))
    GET_BASE_PREFIXES = ('/api/tests/runs/', '/api/logs/')
    CSP = "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"

    def _host_allowed(self):
        port = self.server.server_port
        return self.headers.get('Host', '') in {f'127.0.0.1:{port}', f'localhost:{port}'}

    def _identity(self):
        """Lets the registry confirm which project answers on a port."""
        from axonloop.paths import VERSION as engine_version

        body = json.dumps({'root': str(ROOT), 'engine': engine_version}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _event_stream(self):
        """Server-sent events: `changed` whenever the plan or runtime files change, a heartbeat otherwise."""
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        last = None
        try:
            while True:
                stamp = _fingerprint()
                if stamp != last:
                    self.wfile.write(b'data: changed\n\n')
                    last = stamp
                else:
                    self.wfile.write(b': heartbeat\n\n')
                self.wfile.flush()
                time.sleep(2)
        except (OSError, ConnectionError):
            pass

    def _json_route(self, path, query, handler, not_found_on_keyerror):
        """Answer a JSON GET route. Returns (bytes, mime), or None after sending an error."""
        from urllib.parse import parse_qs

        q = {k: v[0] for k, v in parse_qs(query).items()}
        try:
            return json.dumps(handler(path, q), ensure_ascii=False).encode(), 'application/json'
        except KeyError:
            if not not_found_on_keyerror:
                raise
            self.send_error(404)
        except (ValueError, TypeError) as exc:
            self.send_error(400, str(exc))
        return None

    def _body_for(self, path, query):
        """(bytes, mime) for a GET path, or None when an error response was already sent."""
        if path == '/api/state':
            return json.dumps(build_state(), ensure_ascii=False).encode(), 'application/json'
        if path in self.GET_070:
            return self._json_route(path, query, self.api_get070, False)
        if path in self.GET_BASE or path.startswith(self.GET_BASE_PREFIXES):
            return self._json_route(path, query, self.api_get, True)
        file = static_file(path)
        if file is None:
            self.send_error(404)
            return None
        return file.read_bytes(), STATIC_TYPES[file.suffix.lower()]

    def do_GET(self):
        from urllib.parse import urlsplit

        if not self._host_allowed():
            self.send_error(403)
            return
        url = urlsplit(self.path)
        path = url.path
        if path == '/api/identity':
            return self._identity()
        try:
            if path == '/api/events':
                return self._event_stream()
            if path == '/api/ws':
                return self.websocket(url.query)
            found = self._body_for(path, url.query)
            if found is None:
                return
            data, mime = found
            self.send_response(200)
            self.send_header('Content-Type', mime if mime in ('image/png', 'font/woff2') else mime + '; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', self.CSP)
            self.end_headers()
            self.wfile.write(data)
        except (OSError, ValueError, KeyError):
            self.send_error(500, 'Project state unavailable')

    def do_POST(self):
        expected = f'http://127.0.0.1:{self.server.server_port}'
        if (
            self.headers.get('Host') != expected.removeprefix('http://')
            or self.headers.get('Origin') != expected
            or not secrets.compare_digest(self.headers.get('X-Project-Token', ''), TOKEN)
        ):
            self.send_error(403)
            return
        try:
            require(self.headers.get('Content-Type') == 'application/json', 'JSON required')
            n = int(self.headers.get('Content-Length', 0))
            if self.path in ('/api/runner/start', '/api/runner/stop', '/api/update/apply') and n == 0:
                x = {}
            else:
                require(0 < n <= (32768 if self.path == '/api/runner/message' else 8192), 'Invalid length')
                x = json.loads(self.rfile.read(n))
            if self.path in ('/api/runner/start', '/api/runner/stop'):
                require(isinstance(x, dict), 'JSON object required')
                x = {**x, 'action': self.path.rsplit('/', 1)[1]}
                self.path = '/api/runner'
            res = self.post070(x)
            if res is not None:
                body = json.dumps(res, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path in ('/api/runner', '/api/unblock', '/api/decision', '/api/answer'):
                if self.path == '/api/runner':
                    require(x.get('action') in ('start', 'stop'), 'action must be start or stop')
                    args = [x['action']]
                    if x['action'] == 'start':
                        require(x.get('runtime', 'claude') in ('claude', 'codex'), 'Invalid runtime')
                        args += ['--runtime', x.get('runtime', 'claude')]
                        focus = x.get('focus') or []
                        require(
                            isinstance(focus, list)
                            and len(focus) <= 10
                            and all(isinstance(i, str) and i in read()['tasks'] for i in focus),
                            'Unknown focus task',
                        )
                        if focus:
                            args += ['--focus', ','.join(focus)]
                    r = subprocess.run(cli_argv('runner', *args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=60)
                else:
                    if self.path == '/api/unblock':
                        require(
                            isinstance(x.get('id'), str)
                            and isinstance(x.get('resolution'), str)
                            and 3 <= len(x['resolution'].strip()) <= 2000,
                            'Give the task and a resolution (3..2000 chars)',
                        )
                        if x.get('decision'):
                            require(isinstance(x['decision'], str) and len(x['decision']) <= 2000, 'Invalid decision')
                            subprocess.run(
                                cli_argv('project', 'decision', x['decision'], '--task', x['id'], '--by', 'owner'),
                                cwd=ROOT,
                                env=cli_env(),
                                capture_output=True,
                                text=True,
                                timeout=60,
                            )
                        args = ['unblock', x['id'], x['resolution'].strip()]
                    elif self.path == '/api/answer':
                        require(isinstance(x.get('id'), str), 'Question id required')
                        args = ['answer', x['id'], '--by', 'owner']
                        if x.get('recommended') is True:
                            args += ['--recommended']
                        elif x.get('choice') is not None:
                            require(type(x['choice']) is int, 'Invalid choice')
                            args += ['--choice', str(x['choice'])]
                        if x.get('text'):
                            require(isinstance(x['text'], str) and len(x['text']) <= 2000, 'Answer too long')
                            args += ['--text', x['text']]
                    else:
                        require(isinstance(x.get('text'), str) and 3 <= len(x['text'].strip()) <= 2000, 'Decision text 3..2000 chars')
                        args = ['decision', x['text'].strip(), '--by', 'owner']
                        tids = x.get('tasks') or []
                        require(isinstance(tids, list) and len(tids) <= 20 and all(isinstance(i, str) for i in tids), 'Invalid tasks')
                        if tids:
                            args += ['--task', ','.join(tids)]
                        if x.get('topic'):
                            require(isinstance(x['topic'], str) and len(x['topic']) <= 200, 'Invalid topic')
                            args += ['--topic', x['topic']]
                    r = subprocess.run(cli_argv('project', *args), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=60)
                require(r.returncode == 0, (r.stderr or r.stdout).strip()[-400:] or 'Command failed')
                body = (r.stdout.strip() or '{"ok":true}').encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith('/api/lessons/'):
                act = self.path.rsplit('/', 1)[1]
                if act == 'add':
                    r = lessons.add(
                        str(x.get('text', '')), x.get('category'), x.get('tags', ''), x.get('kind', 'convention'), None, 0.6, 90
                    )
                else:
                    require(act in ('confirm', 'refute', 'delete') and isinstance(x.get('id'), str), 'Unknown lesson action')
                    r = lessons.delete(x['id']) if act == 'delete' else lessons.adjust(x['id'], 0.15 if act == 'confirm' else -0.3)
                lessons.summary(True)
                body = json.dumps(r).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path in ('/api/tests/run', '/api/tests/command'):
                if self.path == '/api/tests/run':
                    body = json.dumps(testruns.start()).encode()
                else:
                    require(isinstance(x.get('command', ''), str), 'command must be text')
                    with transaction() as s:
                        testruns.set_command(x.get('command', ''))
                        event(s, 'settings-update')
                    body = json.dumps(testruns.command()).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path in ('/api/projects/open', '/api/projects/forget', '/api/update/check'):
                if self.path == '/api/update/check':
                    r = subprocess.run(
                        cli_argv('update', 'check', '--force'), cwd=ROOT, env=cli_env(), capture_output=True, text=True, timeout=60
                    )
                    body = r.stdout.encode() or b'{}'
                else:
                    root = Path(str(x.get('root', '')))
                    require(
                        registry.known(root)
                        and ((root / '.axonloop/axonloop.py').is_file() or (root / '.axonloop/scripts/dashboard.py').is_file()),
                        'Unknown project',
                    )
                    if self.path.endswith('forget'):
                        require(root.resolve() != ROOT.resolve(), 'Cannot forget the current project')
                        registry.forget(root)
                        body = b'{"ok":true}'
                    else:
                        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
                        subprocess.Popen(
                            (
                                cli_argv('dashboard', '--no-browser', root=root)
                                if (root / '.axonloop/axonloop.py').is_file()
                                else [sys.executable, str(root / '.axonloop/scripts/dashboard.py'), '--no-browser']
                            ),
                            cwd=root,
                            env=cli_env(root),
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=flags,
                            start_new_session=os.name != 'nt',
                        )
                        url = None
                        for _ in range(40):
                            time.sleep(0.25)
                            e = [p for p in registry.projects(ROOT) if Path(p['root']).resolve() == root.resolve()]
                            if e and e[0]['online']:
                                url = e[0]['url']
                                break
                        require(url, 'Dashboard did not start')
                        body = json.dumps({'url': url}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == '/api/priority':
                require(type(x['priority']) is int and 0 <= x['priority'] <= 100, 'Priority must be 0..100')
                with transaction() as s:
                    s['tasks'][x['id']]['priority'] = x['priority']
                    event(s, 'priority', x['id'], priority=x['priority'])
            elif self.path == '/api/profile':
                require(
                    isinstance(x.get('name'), str)
                    and 0 < len(x['name']) <= 200
                    and isinstance(x.get('scope'), str)
                    and len(x['scope']) <= 4000,
                    'Invalid project profile',
                )
                with transaction() as s:
                    s['project'].update(name=x['name'], scope=x['scope'])
                    event(s, 'profile-update')
            elif self.path == '/api/settings':
                with transaction() as s:
                    e = load(ENV)
                    l = e['limits']
                    require(type(x['total']) is int and 1 <= x['total'] <= 100, 'Total must be 1..100')
                    require(all(type(x[m]) is int and 0 <= x[m] <= 100 for m in ('haiku', 'sonnet', 'opus')), 'Invalid quota')
                    require(sum(x[m] for m in ('haiku', 'sonnet', 'opus')) >= x['total'], 'Model quotas must cover total')
                    require(x['commit_mode'] in ('task', 'batch', 'manual'), 'Invalid commit mode')
                    require(type(x['retention_days']) is int and 1 <= x['retention_days'] <= 365, 'Invalid retention')
                    require(type(x['depth']) is int and 1 <= x['depth'] <= 3, 'Invalid depth')
                    l.update(total=x['total'], models={m: x[m] for m in ('haiku', 'sonnet', 'opus')}, spawn_depth=x['depth'])
                    e['git']['commit_mode'] = x['commit_mode']
                    e['logs']['retention_days'] = x['retention_days']
                    require(x['stray_mode'] in ('report', 'delete', 'off'), 'Invalid cleaner mode')
                    e['maintenance']['stray_mode'] = x['stray_mode']
                    if 'build_preferred' in x:
                        require(x['build_preferred'] in ('host', 'wsl', 'docker', 'vm', 'auto'), 'Invalid build target')
                        e['build']['preferred'] = x['build_preferred']
                        require(type(x['min_free_gib']) is int and 1 <= x['min_free_gib'] <= 10000, 'Invalid disk limit')
                        e['build']['min_free_gib'] = x['min_free_gib']
                        require(type(x['rust_incremental']) is bool, 'Invalid incremental setting')
                        e['build']['rust_incremental'] = x['rust_incremental']
                        require(type(x['test_timeout']) is int and 10 <= x['test_timeout'] <= 86400, 'Invalid test timeout')
                        e['testing']['timeout_seconds'] = x['test_timeout']
                        require(type(x['max_retries']) is int and 1 <= x['max_retries'] <= 20, 'Invalid retries')
                        e['budget']['max_retries_per_task'] = x['max_retries']
                    atomic(ENV, e)
                    event(s, 'settings-update')
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        except (ValueError, TypeError, KeyError, OSError) as exc:
            self.send_error(400, str(exc))

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--port', type=int)
    p.add_argument('--no-browser', action='store_true')
    a = p.parse_args()
    port = a.port if a.port is not None else load(ENV)['dashboard']['preferred_port']
    server = None
    for cand in ([port] if port == 0 else [port + i for i in range(20)]) + [0]:
        try:
            server = Server(('127.0.0.1', cand), Handler)
            break
        except OSError:
            continue
    url = f'http://127.0.0.1:{server.server_port}'
    atomic(P / 'runtime/dashboard.json', {'url': url, 'pid': os.getpid()})
    _pj = read()['project']
    registry.register(ROOT, _pj.get('name') if _pj.get('onboarded') else ROOT.name, url)
    print('Project dashboard: ' + url, flush=True)

    def maintain_loop():
        from axonloop.scripts.maintenance import run

        while True:
            try:
                run()
            except Exception as exc:
                print('Maintenance:', type(exc).__name__, file=sys.stderr)
            try:
                from axonloop.core import autopilot

                autopilot.run('dashboard-timer')  # auto decisions / auto-unblock / auto-continue while the dashboard runs
            except Exception as exc:
                print('Autopilot:', type(exc).__name__, file=sys.stderr)
            threading.Event().wait(60)

    threading.Thread(target=maintain_loop, daemon=True).start()
    if not a.no_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
