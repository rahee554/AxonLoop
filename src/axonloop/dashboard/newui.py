"""AxonLoop "new" Workspace, served by the hub at /hub/new.

The page is its own client. It reads sessions, chats, usage, projects, runner and settings from the existing
/hub/workspace/api routes (same token, same checks) and sends its writes there too (send, rename, trash, kill,
runner, settings). This module adds the read-only AxonLoop and git views, the chat question answers, the
permission bridge endpoint (chatbridge), and static files.

Commands run with argument lists (no shell), only for registered AxonLoop projects, with fixed subcommands from an
allowlist. The only write here is answering a waiting question, which the bridge then returns to Claude.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from axonloop.dashboard import chatbridge
from axonloop.dashboard import workspace as ws
from axonloop.dashboard import workspace_ops as ops

NEW_DIR = Path(__file__).resolve().parent / 'new_ui' / 'static'
NEW_FILES = {'index.html': 'text/html; charset=utf-8', 'app.js': 'application/javascript; charset=utf-8',
             'style.css': 'text/css; charset=utf-8'}

# Read-only AxonLoop views -> axonloop.py argument lists. Nothing else can be run through this module.
PLAN_KINDS = {
    'summary': ['answer', 'summary'],
    'tasks': ['task', 'list'],
    'blockers': ['answer', 'blockers'],
    'testing': ['answer', 'testing'],
    'runs': ['answer', 'runs'],
    'findings': ['answer', 'findings'],
    'fixers': ['answer', 'fixers'],
    'critical': ['answer', 'critical'],
    'agents': ['answer', 'agents'],
    'policy': ['answer', 'policy'],
    'health': ['answer', 'health'],
    'learn': ['learn', 'list'],
    'doctor': ['doctor'],
    'resources': ['analyze-resources'],
}
TASK_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$')
GIT_LOG_N = 40
DIFF_MAX_BYTES = 200_000


def _project_root(query):
    pid = (query.get('projectId') or [''])[0]
    proj = ops._project(pid)  # registered AxonLoop projects only (LookupError-style Refused otherwise)
    return proj.get('path') or '', ops._fl_path(proj)


def _plan(query):
    kind = (query.get('kind') or ['summary'])[0]
    tid = (query.get('id') or [''])[0]
    # Validate the request before looking at any project, so a bad view is always a 400.
    if kind == 'task':
        if not TASK_ID.match(tid):
            raise ops.Refused(400, 'A task id is required (for example FL-001).')
        args = ['task', 'show', tid]
    elif kind in PLAN_KINDS:
        args = list(PLAN_KINDS[kind])
        if args[0] == 'answer':
            args = ['answer', '--limit', '500', args[1]]
    else:
        raise ops.Refused(400, 'Unknown plan view.')
    root, (_, fl, installed) = _project_root(query)
    if not installed:
        raise ops.Refused(409, 'AxonLoop is not installed in this project.')
    rc, out, err = ops._run_fl(root, fl, args)
    if rc != 0:
        raise ops.Refused(502, ((err or out or 'AxonLoop command failed').strip())[-400:])
    try:
        return {'kind': kind, 'data': json.loads(out or 'null')}
    except ValueError:
        raise ops.Refused(502, 'AxonLoop returned non-JSON output.')


def _git(root, args, timeout=15):
    git = shutil.which('git')
    if not git:
        raise ops.Refused(503, 'git is not installed.')
    try:
        out = subprocess.run([git, '-C', root] + list(args), capture_output=True, text=True, encoding='utf8',
                             errors='replace', timeout=timeout, creationflags=ws._NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise ops.Refused(503, 'git timed out.')
    return out.returncode, out.stdout or '', out.stderr or ''


def _git_view(query):
    root, _ = _project_root(query)
    if not root:
        raise ops.Refused(409, 'This project has no folder path.')
    op = (query.get('op') or ['status'])[0]
    rc, _, _ = _git(root, ['rev-parse', '--is-inside-work-tree'])
    if rc != 0:
        return {'repo': False}
    if op == 'status':
        rc, out, err = _git(root, ['status', '--porcelain=v1', '-b'])
        lines = out.splitlines()
        branch = lines[0][3:] if lines and lines[0].startswith('## ') else ''
        files = [{'index': ln[0], 'worktree': ln[1], 'path': ln[3:]} for ln in lines[1:] if len(ln) > 3]
        return {'repo': True, 'branch': branch, 'files': files[:500], 'truncated': len(files) > 500}
    if op == 'log':
        rc, out, err = _git(root, ['log', '-n', str(GIT_LOG_N), '--date=iso',
                                   '--pretty=format:%h%x1f%an%x1f%ad%x1f%s'])
        rows = [ln.split('\x1f') for ln in out.splitlines() if ln]
        return {'repo': True, 'commits': [{'hash': r[0], 'author': r[1] if len(r) > 1 else '', 'date': r[2] if len(r) > 2 else '',
                                           'subject': r[3] if len(r) > 3 else ''} for r in rows if len(r) >= 2]}
    if op == 'diff':
        rel = (query.get('path') or [''])[0]
        base = Path(root).resolve()
        target = (base / rel).resolve()
        if not rel or base not in target.parents or '..' in Path(rel).parts or Path(rel).is_absolute():
            raise ops.Refused(400, 'path must be a file inside the project.')
        rc, out, err = _git(root, ['diff', '--no-ext-diff', '--no-color', '--', rel])
        if not out.strip():  # untracked or staged-only: show the working file against nothing
            rc, out, err = _git(root, ['diff', '--no-ext-diff', '--no-color', '--cached', '--', rel])
        return {'repo': True, 'path': rel, 'diff': out[:DIFF_MAX_BYTES], 'truncated': len(out) > DIFF_MAX_BYTES}
    raise ops.Refused(400, 'Unknown git view.')


def _runtime():
    found = shutil.which('claude')
    info = {'claude': {'found': bool(found), 'version': None, 'error': None}, 'codex': {'found': bool(shutil.which('codex'))},
            'capabilities': ws.state().get('capabilities', {})}
    if found:
        try:
            out = subprocess.run([found, '--version'], capture_output=True, text=True, encoding='utf8', errors='replace',
                                 timeout=10, creationflags=ws._NO_WINDOW)
            info['claude']['version'] = (out.stdout or out.stderr or '').strip()[:120] or None
            if out.returncode != 0:
                info['claude']['error'] = 'claude --version exited with code %d' % out.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            info['claude']['error'] = str(exc)[:200]
    return info


def _trash():
    root = ws.axonloop_home() / 'workspace-trash'
    if not root.is_dir():
        return {'items': []}
    items = []
    for d in sorted(root.iterdir(), reverse=True)[:200]:
        if d.is_dir():
            files = [f.name for f in d.iterdir() if f.is_file()]
            items.append({'name': d.name, 'files': files[:20], 'fileCount': len(files)})
    return {'items': items}


def _api(h, method, name, query):
    if method == 'POST' and name == 'bridge/ask':
        # Only the chat permission bridge calls this, with its per-run token (no workspace token exists in that process).
        try:
            body = ws._read_json(h)
            return h._json(200, chatbridge.ask(str(body.get('run') or ''), body.get('tool_name'), body.get('input')))
        except PermissionError as exc:
            return h._json(403, {'error': str(exc)})
    if not ws._authed(h):
        return h._json(403, {'error': 'Missing or invalid workspace token'})
    try:
        if method == 'POST' and name == 'question/answer':
            body = ws._read_json(h)
            return h._json(200, chatbridge.answer(str(body.get('qid') or ''), body.get('answers')))
        if method == 'GET' and name == 'questions':
            return h._json(200, {'questions': chatbridge.pending((query.get('id') or [''])[0])})
        if method == 'GET' and name == 'plan':
            return h._json(200, _plan(query))
        if method == 'GET' and name == 'git':
            return h._json(200, _git_view(query))
        if method == 'GET' and name == 'runtime':
            return h._json(200, _runtime())
        if method == 'GET' and name == 'trash':
            return h._json(200, _trash())
    except ops.Refused as exc:
        return h._json(exc.code, {'error': str(exc)})
    except LookupError as exc:
        return h._json(404, {'error': str(exc)})
    except ValueError as exc:
        return h._json(400, {'error': str(exc)})
    h.close_connection = True
    return h._json(404, {'error': 'Unknown endpoint: %s %s' % (method, name)})


def route(h, path):
    """Entry point from hub.Handler for /hub/new and /hub/new/..., after the host check."""
    rel = path[len('/hub/new'):]
    method = h.command
    if rel == '':
        return ws._redirect(h, '/hub/new/')
    if rel.startswith('/api/'):
        return _api(h, method, rel[len('/api/'):], parse_qs(urlsplit(h.path).query))
    if rel in ('/', '/index.html'):
        return _static(h, 'index.html')
    name = rel.lstrip('/')
    if name in NEW_FILES and method == 'GET':
        return _static(h, name)
    h.send_error(404)


def _static(h, name):
    body = (NEW_DIR / name).read_bytes()
    h.send_response(200)
    h.send_header('Content-Type', NEW_FILES[name])
    h.send_header('Content-Length', str(len(body)))
    h.send_header('Content-Security-Policy', ws.CSP)
    h.send_header('X-Content-Type-Options', 'nosniff')
    h.send_header('Cache-Control', 'no-cache')
    h.end_headers()
    h.wfile.write(body)
