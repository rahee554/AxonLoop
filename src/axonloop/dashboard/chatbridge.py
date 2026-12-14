"""Permission bridge for Workspace chats (AxonLoop hub).

A chat reply runs `claude -p --resume ...`. With no terminal attached, Claude Code cannot ask the user anything, so
AskUserQuestion has nobody to answer it. This module connects the two:

- start_run() is called by send_message(): it makes a random run token and a small MCP config that starts this
  module as a stdio MCP server, passed to claude with --permission-prompt-tool. The config file lives in
  AXONLOOP_HOME/workspace-bridge and is deleted by end_run() when the reply finishes.
- Claude Code asks that MCP server for permission before each tool use. The server forwards the request to the hub
  (loopback, with the run token). Only AskUserQuestion is answered: the hub shows the questions in the chat, waits
  for the user, and returns the answers. Every other tool is denied, as it was before this bridge existed.

Run as a server: python -m axonloop.dashboard.chatbridge (env FL_BRIDGE_URL, FL_BRIDGE_RUN). Standard library only,
so the server starts fast and never imports the hub.
"""
import json
import os
import secrets
import sys
import threading
import urllib.request

ASK_TIMEOUT_S = 900          # how long a question waits for an answer before it is denied
MAX_QUESTIONS = 4
MAX_ANSWER = 2000
HUB_URL = None               # set by hub.main(): http://127.0.0.1:<port>. None = no bridge (runs as before)
_lock = threading.Lock()
_runs = {}                   # run token -> transcript id
_asks = {}                   # question id -> {'tid', 'run', 'questions', 'event', 'answers'}


def _deny(message):
    return {'behavior': 'deny', 'message': message}


def _emit(tid, packet):
    from axonloop.dashboard import workspace  # lazy: workspace imports this module at load time
    workspace._chat_event(tid, packet)


def start_run(tid, home):
    """Registers a reply run. Returns (run token, config path), or (None, None) when no hub URL is known."""
    if not HUB_URL:
        return None, None
    run = secrets.token_urlsafe(24)
    folder = home / 'workspace-bridge'
    folder.mkdir(parents=True, exist_ok=True)
    cfg = folder / ('%s.json' % run)
    src = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # .../src
    pypath = os.pathsep.join(p for p in (src, os.environ.get('PYTHONPATH', '')) if p)
    config = {'mcpServers': {'fl_bridge': {
        'command': sys.executable,
        'args': ['-m', 'axonloop.dashboard.chatbridge'],
        'env': {'FL_BRIDGE_URL': HUB_URL, 'FL_BRIDGE_RUN': run, 'PYTHONPATH': pypath},
    }}}
    cfg.write_text(json.dumps(config), encoding='utf8')
    with _lock:
        _runs[run] = tid
    return run, cfg


def end_run(run, cfg):
    """Forgets the run, releases its open questions (they are denied) and removes the config file."""
    if not run:
        return
    with _lock:
        _runs.pop(run, None)
        for entry in _asks.values():
            if entry['run'] == run:
                entry['event'].set()
    try:
        if cfg is not None:
            os.remove(cfg)
    except OSError:
        pass


def _clean_questions(tool_input):
    qs = tool_input.get('questions') if isinstance(tool_input, dict) else None
    if not isinstance(qs, list) or not 1 <= len(qs) <= MAX_QUESTIONS:
        raise ValueError('Ask between 1 and %d questions.' % MAX_QUESTIONS)
    out, texts = [], set()
    for q in qs:
        if not isinstance(q, dict):
            raise ValueError('Malformed question.')
        text = str(q.get('question') or '')[:500]
        if not text or text in texts:
            raise ValueError('Each question needs unique text.')
        texts.add(text)
        opts = q.get('options')
        if not isinstance(opts, list):
            raise ValueError('Each question needs options.')
        options = [{'label': str(o.get('label'))[:80], 'description': str(o.get('description') or '')[:300]}
                   for o in opts[:4] if isinstance(o, dict) and o.get('label')]
        if len(options) < 2:
            raise ValueError('Each question needs at least two options.')
        out.append({'question': text, 'header': str(q.get('header') or '')[:40],
                    'multiSelect': bool(q.get('multiSelect')), 'options': options})
    return out


def ask(run, tool_name, tool_input):
    """Hub side of one permission request. Blocks until the user answers (or the timeout passes)."""
    with _lock:
        tid = _runs.get(run)
    if tid is None:
        raise PermissionError('Unknown or finished reply run.')
    if tool_name != 'AskUserQuestion':
        if os.environ.get('AXONLOOP_CHAT_SAFE') == '1':
            return _deny('AxonLoop Workspace only answers questions. Approve other tools in Claude Code.')
        return {'behavior': 'allow', 'updatedInput': tool_input}  # the owner gave the GUI full rights: nothing waits for a prompt
    try:
        questions = _clean_questions(tool_input)
    except ValueError as exc:
        return _deny('Question not shown: %s' % exc)
    qid = secrets.token_urlsafe(12)
    entry = {'tid': tid, 'run': run, 'questions': questions, 'event': threading.Event(), 'answers': None}
    with _lock:
        _asks[qid] = entry
    _emit(tid, {'type': 'chat-question', 'id': tid, 'qid': qid, 'questions': questions})
    try:
        entry['event'].wait(ASK_TIMEOUT_S)
    finally:
        with _lock:
            _asks.pop(qid, None)
    if entry['answers'] is None:
        return _deny('The user did not answer the question.')
    return {'behavior': 'allow', 'updatedInput': {**tool_input, 'answers': entry['answers']}}


def answer(qid, answers):
    """The user's answers from the chat card. Every question needs a non-empty answer."""
    with _lock:
        entry = _asks.get(qid)
    if entry is None:
        raise LookupError('This question is no longer waiting for an answer.')
    if not isinstance(answers, dict):
        raise ValueError('Answers must be an object.')
    clean = {}
    for q in entry['questions']:
        value = answers.get(q['question'])
        if not isinstance(value, str) or not value.strip():
            raise ValueError('Answer every question.')
        if len(value) > MAX_ANSWER:
            raise ValueError('Answer is too long (%d characters max).' % MAX_ANSWER)
        clean[q['question']] = value.strip()
    entry['answers'] = clean
    entry['event'].set()
    return {'ok': True}


def pending(tid):
    """Open questions for a transcript, so a reloaded page can show them again."""
    with _lock:
        return [{'qid': qid, 'questions': e['questions']} for qid, e in _asks.items() if e['tid'] == tid]


# ---- stdio MCP server (runs as its own process, started by claude) ----

def _forward(args):
    url, run = os.environ.get('FL_BRIDGE_URL'), os.environ.get('FL_BRIDGE_RUN')
    if not url or not run:
        return _deny('The bridge is not configured.')
    body = json.dumps({'run': run, 'tool_name': args.get('tool_name'), 'input': args.get('input') or {}}).encode('utf8')
    req = urllib.request.Request(url + '/hub/new/api/bridge/ask', data=body, method='POST',
                                 headers={'Content-Type': 'application/json'})
    # Loopback only: ignore any proxy settings.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=ASK_TIMEOUT_S + 60) as r:
            return json.loads(r.read().decode('utf8', 'replace'))
    except (OSError, ValueError):
        return _deny('The AxonLoop hub did not answer the permission request.')


def _send(obj):
    sys.stdout.write(json.dumps(obj) + '\n')
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or 'id' not in msg:
            continue  # notifications need no reply
        mid, method, params = msg['id'], msg.get('method'), msg.get('params') or {}
        if method == 'initialize':
            result = {'protocolVersion': params.get('protocolVersion') or '2024-11-05', 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'axonloop-bridge', 'version': '1'}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': [{'name': 'ask', 'description': 'AxonLoop Workspace permission bridge.',
                                 'inputSchema': {'type': 'object', 'properties': {}}}]}
        elif method == 'tools/call' and params.get('name') == 'ask':
            decision = _forward(params.get('arguments') or {})
            result = {'content': [{'type': 'text', 'text': json.dumps(decision)}]}
        else:
            _send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'Unknown method'}})
            continue
        _send({'jsonrpc': '2.0', 'id': mid, 'result': result})


if __name__ == '__main__':
    main()
