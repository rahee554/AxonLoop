"""0.6.1: WebSocket live updates, MCP server, status/startable/tests/logs/lessons APIs, new plan commands."""
import base64, hashlib, json, os, select, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

sys.path.insert(0, str(support.ENGINE / 'dashboard'))
import wsproto

TASKS = [
    {'id': 'A-1', 'title': 'Build the parser', 'acceptance': ['parses'], 'files': ['src/parser/'], 'priority': 60},
    {'id': 'A-2', 'title': 'Build the printer', 'acceptance': ['prints'], 'files': ['src/printer/'], 'deps': ['A-1']},
    {'id': 'A-3', 'title': 'Write docs', 'acceptance': ['docs exist'], 'files': ['docs/']},
]


class WsClient:
    """Bare RFC 6455 client over a socket (what a browser does)."""

    def __init__(self, port, path, headers=None):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=20)
        key = wsproto.new_key()
        extra = ''.join(f'{k}: {v}\r\n' for k, v in (headers or {}).items())
        self.sock.sendall((f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                           f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n').encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        head, _, rest = buf.partition(b'\r\n\r\n')
        self.status = int(head.split(b' ', 2)[1]); self.head = head.decode('latin-1')
        self.accept_ok = wsproto.accept_key(key) in self.head
        self.reader = wsproto.Reader(self.sock); self.reader.buf = rest; self.queue = []

    def send(self, op, payload=b''):
        self.sock.sendall(wsproto.encode_frame(op, payload, mask=True))

    def recv(self, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            if self.queue:
                return self.queue.pop(0)
            self.queue.extend(self.reader.frames())
            if self.queue:
                continue
            if select.select([self.sock], [], [], 0.5)[0] and not self.reader.feed():
                return None
        raise TimeoutError('no websocket frame')

    def json(self, timeout=15):
        while True:
            op, data = self.recv(timeout)
            if op == wsproto.OP_TEXT:
                return json.loads(data)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Dash:
    """A project's dashboard server on a free port."""

    def __init__(self, root, env=None):
        self.root = root
        self.proc = subprocess.Popen([sys.executable, str(Path(root) / '.axonloop/fl.py'), 'dashboard', '--port', '0', '--no-browser'], cwd=root,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env or support.proj_env())
        self.url = self.proc.stdout.readline().strip().split()[-1]
        self.port = int(self.url.rsplit(':', 1)[1])
        self.token = self.get('/api/state')['token']

    def get(self, path):
        return json.loads(urllib.request.urlopen(self.url + path, timeout=60).read())

    def post(self, path, body):
        req = urllib.request.Request(self.url + path, method='POST', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json', 'Origin': self.url, 'X-Project-Token': self.token})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    def stop(self):
        # The launcher starts the real server as a child process that holds the project folder open (Windows would
        # refuse to delete it), so stop the whole tree, not only the launcher.
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(self.proc.pid)], capture_output=True, timeout=30)
        else:
            self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.proc.stdout.close(); self.proc.stderr.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        (self.root / 'tasks.json').write_text(json.dumps(TASKS)); self.fl('project', 'import', self.root / 'tasks.json')
        self.dashes = []

    def tearDown(self):
        for d in self.dashes:
            d.stop()
        self.tmp.cleanup()

    def fl(self, *args, ok=True):
        r = support.fl(self.root, *args)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def dash(self):
        d = Dash(self.root); self.dashes.append(d); return d


class WsProtocol(unittest.TestCase):
    def test_accept_key_matches_rfc_example(self):
        self.assertEqual(wsproto.accept_key('dGhlIHNhbXBsZSBub25jZQ=='), 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=')

    def test_frames_round_trip_masked_and_unmasked(self):
        for n in (0, 5, 125, 126, 70000):
            for mask in (False, True):
                data = bytes(range(256)) * (n // 256) + bytes(range(n % 256))
                raw = wsproto.encode_frame(wsproto.OP_TEXT, data, mask=mask)
                buf = bytearray(raw)
                def take(k):
                    if len(buf) < k: raise EOFError
                    out = bytes(buf[:k]); del buf[:k]; return out
                op, got, fin = wsproto.read_frame(take)
                self.assertEqual((op, got, fin), (wsproto.OP_TEXT, data, True))

    def test_reader_handles_split_and_fragmented_messages(self):
        a = wsproto.encode_frame(wsproto.OP_TEXT, 'hel', mask=True, fin=False)
        b = wsproto.encode_frame(wsproto.OP_CONT, 'lo', mask=True)
        ping = wsproto.encode_frame(wsproto.OP_PING, b'x', mask=True)
        r = wsproto.Reader(None); out = []
        stream = a + ping + b
        for i in range(0, len(stream), 3):  # arrives three bytes at a time
            r.buf += stream[i:i + 3]; out.extend(r.frames())
        self.assertEqual(out, [(wsproto.OP_PING, b'x'), (wsproto.OP_TEXT, b'hello')])


class WsLive(Base):
    def test_snapshot_delta_resume_ping_and_origin(self):
        d = self.dash()
        ws = WsClient(d.port, '/api/ws')
        self.assertEqual(ws.status, 101); self.assertTrue(ws.accept_ok)
        snap = ws.json()
        self.assertEqual(snap['type'], 'snapshot'); self.assertEqual(len(snap['state']['tasks']), 3)
        ws.send(wsproto.OP_PING, b'hi'); self.assertEqual(ws.recv(), (wsproto.OP_PONG, b'hi'))
        ws.send(wsproto.OP_TEXT, json.dumps({'type': 'ping'})); self.assertEqual(ws.json()['type'], 'pong')
        self.fl('project', 'priority', 'A-3', 90)
        delta = ws.json(20)
        self.assertEqual(delta['type'], 'delta'); self.assertEqual(delta['seq'], snap['seq'] + 1)
        self.assertEqual([t['id'] for t in delta['tasks']['upsert']], ['A-3']); self.assertEqual(delta['tasks']['upsert'][0]['priority'], 90)
        self.assertLess(len(json.dumps(delta)), len(json.dumps(snap)) / 3)  # small, not a snapshot
        ws.close()
        self.fl('project', 'priority', 'A-3', 10)
        time.sleep(2.5)
        back = WsClient(d.port, f"/api/ws?since={delta['seq']}&epoch={snap['epoch']}")
        hello = back.json(); self.assertEqual(hello['type'], 'hello'); self.assertTrue(hello['resumed'])
        missed = back.json(); self.assertEqual(missed['type'], 'delta'); self.assertEqual(missed['seq'], delta['seq'] + 1)
        back.close()
        stale = WsClient(d.port, '/api/ws?since=1&epoch=' + snap['epoch'])
        self.assertEqual(stale.json()['type'], 'snapshot'); stale.close()
        bad = WsClient(d.port, '/api/ws', {'Origin': 'http://evil.example'})
        self.assertEqual(bad.status, 403); bad.close()
        plain = urllib.request.Request(d.url + '/api/ws')
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(plain, timeout=10)
        self.assertEqual(cm.exception.code, 400)

    def test_hub_proxies_websocket(self):
        d = self.dash()
        key = hashlib.sha1(str(self.root.resolve()).casefold().encode()).hexdigest()[:10]
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        hub = subprocess.Popen([sys.executable, str(support.ENGINE / 'dashboard/hub.py'), '--port', str(port), '--no-browser'], cwd=self.root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=support.proj_env())
        try:
            hub.stdout.readline()
            ws = WsClient(port, f'/p/{key}/api/ws')
            self.assertEqual(ws.status, 101)
            snap = ws.json(30); self.assertEqual(snap['type'], 'snapshot'); self.assertEqual(len(snap['state']['tasks']), 3)
            self.fl('project', 'priority', 'A-3', 77)
            self.assertEqual(ws.json(20)['type'], 'delta'); ws.close()
        finally:
            hub.terminate(); hub.wait(10); hub.stdout.close(); hub.stderr.close()


class Mcp(Base):
    def session(self, calls):
        msgs = [{'jsonrpc': '2.0', 'id': 0, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized'}]
        for i, (name, args) in enumerate(calls, 1):
            msgs.append({'jsonrpc': '2.0', 'id': i, 'method': 'tools/call', 'params': {'name': name, 'arguments': args}})
        r = subprocess.run([sys.executable, str(self.root / '.axonloop/fl.py'), 'mcp'], cwd=self.root, env=support.proj_env(), input=''.join(json.dumps(m) + '\n' for m in msgs),
                           capture_output=True, text=True, timeout=180)
        replies = {m['id']: m for m in map(json.loads, r.stdout.splitlines())}
        return replies

    def call(self, name, args=None):
        rep = self.session([(name, args or {})])[1]['result']
        return rep['isError'], json.loads(rep['content'][0]['text']) if not rep['isError'] else rep['content'][0]['text']

    def test_initialize_and_tools_list(self):
        r = subprocess.run([sys.executable, str(self.root / '.axonloop/fl.py'), 'mcp'], cwd=self.root, env=support.proj_env(), capture_output=True, text=True, timeout=60,
                           input='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05"}}\n{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
                                 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}\nnot json\n{"jsonrpc":"2.0","id":3,"method":"nope"}\n')
        out = [json.loads(l) for l in r.stdout.splitlines()]
        self.assertEqual(out[0]['result']['protocolVersion'], '2024-11-05'); self.assertEqual(out[0]['result']['serverInfo']['name'], 'axonloop')
        names = {t['name'] for t in out[1]['result']['tools']}
        want = {'plan_goal', 'split_task', 'estimate', 'critical_path', 'forecast', 'prioritize', 'merge_duplicates', 'rephase', 'assign', 'review_backlog', 'triage_findings',
                'resolve_blockers', 'recover_stale', 'doctor_fix', 'health', 'risks', 'bottlenecks', 'velocity', 'drift', 'report', 'search', 'research_note', 'runner', 'ask',
                'answer', 'task_start', 'task_finish', 'learn_add', 'learn_list', 'learn_summary', 'learn_distill'}
        self.assertEqual(want - names, set())
        self.assertTrue(all(t['inputSchema']['type'] == 'object' for t in out[1]['result']['tools']))
        self.assertEqual(out[2]['error']['code'], -32700); self.assertEqual(out[3]['error']['code'], -32601)
        self.assertEqual(len(out), 4)  # the notification got no reply

    def test_tool_calls_read_write_and_errors(self):
        err, h = self.call('health'); self.assertFalse(err); self.assertEqual(h['ready'], 2)
        err, est = self.call('estimate'); self.assertFalse(err); self.assertGreater(est['remaining_hours'], 0)
        err, cp = self.call('critical_path'); self.assertEqual([r['id'] for r in cp['path']], ['A-1', 'A-2'])
        # a write goes through project.py: validation errors come back as tool errors, success lands in the plan
        err, msg = self.call('plan_goal', {'goal': 'Ship it', 'tasks': [{'id': 'B-1', 'title': 'No acceptance', 'files': ['x']}]}); self.assertTrue(err)
        err, res = self.call('plan_goal', {'goal': 'Ship the release', 'tasks': [{'id': 'B-1', 'title': 'Cut release', 'acceptance': ['tagged'], 'files': ['release/'], 'deps': ['A-2']}]})
        self.assertFalse(err); self.assertEqual(res['ids'], ['B-1'])
        self.assertIn('B-1', self.fl('project', 'list').stdout)
        self.assertIn('Goal: Ship the release', (self.root / '.axonloop/project/plan.json').read_text(encoding='utf-8'))
        r = self.session([('task_start', {'id': 'A-1', 'owner': 'w1'}), ('search', {'query': 'parser'}), ('learn_add', {'text': 'Parser needs fixtures', 'category': 'testing'})])
        start = json.loads(r[1]['result']['content'][0]['text']); self.assertEqual(len(start['lease']), 32)
        found = json.loads(r[2]['result']['content'][0]['text']); self.assertTrue(found['plan']); self.assertIn('code', found)
        self.assertIn('added', json.loads(r[3]['result']['content'][0]['text']))
        fin = self.session([('task_finish', {'id': 'A-1', 'lease': start['lease'], 'evidence': 'unit tests pass'})])[1]['result']
        self.assertFalse(fin['isError']); self.assertIn('"status": "review"', fin['content'][0]['text'].replace('":"', '": "'))
        bad = self.session([('task_finish', {'id': 'A-1'})])[1]
        self.assertEqual(bad['error']['code'], -32602)  # missing lease
        unknown = self.session([('no_such_tool', {})])[1]; self.assertEqual(unknown['error']['code'], -32602)

    def test_organize_tools_use_the_plan_commands(self):
        err, p = self.call('prioritize', {'apply': True}); self.assertFalse(err); self.assertIn('A-1', p['changes'])
        self.assertEqual(json.loads(self.fl('project', 'show', 'A-1').stdout)['priority'], p['changes']['A-1']['new'])
        err, _ = self.call('assign', {'assignments': [{'id': 'A-3', 'model': 'haiku'}]}); self.assertFalse(err)
        err, _ = self.call('rephase', {'moves': [{'id': 'A-3', 'phase': 'docs'}]}); self.assertFalse(err)
        t = json.loads(self.fl('project', 'show', 'A-3').stdout); self.assertEqual((t['model'], t['phase']), ('haiku', 'docs'))
        err, s = self.call('split_task', {'id': 'A-1', 'parts': [{'id': 'A-1a', 'title': 'Lexer', 'acceptance': ['lexes'], 'files': ['src/lexer/']}, {'id': 'A-1b', 'title': 'Grammar', 'acceptance': ['parses'], 'files': ['src/grammar/']}]})
        self.assertFalse(err); self.assertEqual(s['parts'], ['A-1a', 'A-1b'])
        self.assertEqual(sorted(json.loads(self.fl('project', 'show', 'A-2').stdout)['deps']), ['A-1a', 'A-1b'])
        self.assertEqual(json.loads(self.fl('project', 'show', 'A-1').stdout)['status'], 'cancelled')
        dup = self.root / 'dup.json'; dup.write_text(json.dumps([{'id': 'A-9', 'title': 'Write more docs', 'acceptance': ['x'], 'files': ['docs/'], 'allow_duplicate': True, 'why': 'test'}]))
        self.fl('project', 'import', dup)
        err, m = self.call('merge_duplicates', {'pairs': [['A-3', 'A-9']], 'apply': True}); self.assertEqual(m['merged'], [['A-3', 'A-9']])
        self.assertEqual(json.loads(self.fl('project', 'show', 'A-9').stdout)['status'], 'cancelled')
        self.assertEqual(self.fl('project', 'merge', 'A-3', 'A-3', ok=False).returncode, 1)

    def test_lessons_tools(self):
        err, _ = self.call('learn_add', {'text': 'x', 'category': 'bogus'}); self.assertTrue(err)
        for text, cat in (('Prefer short commits', 'owner-style'), ('Flaky test needs a retry', 'testing'), ('Flaky test needs a retry', 'testing')):
            self.call('learn_add', {'text': text, 'category': cat})
        err, listed = self.call('learn_list', {'category': 'testing'}); self.assertEqual([x['text'] for x in listed], ['Flaky test needs a retry'])
        err, summ = self.call('learn_summary', {'refresh': True})
        self.assertEqual(summ['categories']['testing']['count'], 1); self.assertEqual(summ['categories']['owner-style']['count'], 1)
        self.assertEqual(summ['categories']['testing']['lines'], ['Flaky test needs a retry']); self.assertEqual(summ['categories']['errors']['count'], 0)
        err, dist = self.call('learn_distill', {'min': 2}); self.assertEqual(list(dist['candidates']), ['testing'])


class Apis(Base):
    def test_status_endpoint(self):
        self.assertTrue((self.root / '.mcp.json').is_file())
        self.assertIn('axonloop', json.loads((self.root / '.claude/settings.json').read_text())['enabledMcpjsonServers'])
        st = self.dash().get('/api/status')
        self.assertTrue(st['mcp']['registered']); self.assertTrue(st['mcp']['probe']['ok'], st['mcp']['probe']); self.assertGreaterEqual(st['mcp']['probe']['tools'], 30)
        self.assertTrue(st['claude']['hooks']); self.assertIn(st['claude']['settings_mode'], ('normal', 'autonomous')); self.assertIn('agents', st['claude'])
        self.assertIn('found', st['codex']); self.assertEqual(st['engine']['version'], support.VERSION)
        self.assertIn('update_available', st['engine']); self.assertIn('running', st['runner'])

    def test_startable_lists_ready_tasks_only(self):
        d = self.dash(); sv = d.get('/api/startable')
        self.assertEqual([t['id'] for t in sv['tasks']], ['A-1', 'A-3']); self.assertEqual(sv['next'], 'A-1'); self.assertTrue(all(t['startable'] for t in sv['tasks']))
        self.assertEqual([t['id'] for t in d.get('/api/state')['startable']], ['A-1', 'A-3'])
        lease = json.loads(self.fl('project', 'claim', 'A-1', 'w').stdout)['lease']
        self.fl('project', 'submit', 'A-1', lease, 'done')
        self.assertEqual([t['id'] for t in d.get('/api/startable')['tasks']], ['A-2', 'A-3'])  # A-2 builds on A-1, which waits for review: reviews are due last
        with self.assertRaises(urllib.error.HTTPError) as cm:  # the per-task Start uses runner focus: unknown tasks are refused, standard mode refuses a run
            d.post('/api/runner', {'action': 'start', 'focus': ['NOPE']})
        self.assertEqual(cm.exception.code, 400)

    def test_tests_api_runs_stores_and_shows_output(self):
        d = self.dash()
        self.assertIsNone(d.get('/api/tests/runs')['command']['argv'])
        with self.assertRaises(urllib.error.HTTPError): d.post('/api/tests/run', {})
        d.post('/api/tests/command', {'command': 'python -c "print(42)"'})
        self.assertEqual(json.loads((self.root / '.axonloop/config/environment.json').read_text())['testing']['command'][-1], 'print(42)')
        run = d.post('/api/tests/run', {})
        with self.assertRaises(urllib.error.HTTPError): d.post('/api/tests/run', {})  # one at a time
        for _ in range(60):
            runs = d.get('/api/tests/runs')['runs']
            if runs[0]['status'] != 'running': break
            time.sleep(0.5)
        self.assertEqual(runs[0]['id'], run['id']); self.assertEqual(runs[0]['status'], 'pass'); self.assertEqual(runs[0]['exit_code'], 0)
        self.assertIn('42', d.get(f"/api/tests/runs/{run['id']}")['output'])
        d.post('/api/tests/command', {'command': 'python -c "import sys;print(\'boom\');sys.exit(3)"'})
        bad = d.post('/api/tests/run', {})
        for _ in range(60):
            if d.get('/api/tests/runs')['runs'][0]['status'] != 'running': break
            time.sleep(0.5)
        got = d.get(f"/api/tests/runs/{bad['id']}"); self.assertEqual((got['run']['status'], got['run']['exit_code']), ('fail', 3)); self.assertIn('boom', got['output'])
        self.assertEqual(len(d.get('/api/tests/runs')['runs']), 2)
        for evil in ('../x', 'T-1', ''):
            with self.assertRaises(urllib.error.HTTPError): d.get('/api/tests/runs/' + evil)

    def test_logs_api_tails_and_filters(self):
        support.fl(self.root, 'hook', 'lifecycle', stdin=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's-logs'}))
        support.fl(self.root, 'hook', 'lifecycle', stdin=json.dumps({'hook_event_name': 'SessionEnd', 'session_id': 's-logs'}))
        run = self.root / '.axonloop/runtime/runner'; run.mkdir(parents=True, exist_ok=True)
        (run / 'run-20260101-000000.log').write_text('plain line one\n{"type":"result","subtype":"success","num_turns":3,"total_cost_usd":0.5}\nplain line three\n')
        d = self.dash()
        src = {x['id']: x for x in d.get('/api/logs')['sources']}
        self.assertEqual(set(src), {'runner', 'maintenance', 'hooks'}); self.assertTrue(src['hooks']['files']); self.assertTrue(src['runner']['files'])
        h = d.get('/api/logs/hooks?tail=50'); self.assertTrue(any('SessionStart' in l for l in h['lines'])); self.assertTrue(any('SessionEnd' in l for l in h['lines']))
        f = d.get('/api/logs/hooks?q=sessionend'); self.assertEqual(len(f['lines']), 1); self.assertEqual(f['matched'], 1)
        self.assertEqual(len(d.get('/api/logs/hooks?tail=1')['lines']), 1)
        r = d.get('/api/logs/runner'); self.assertIn('[result] success turns=3 cost=$0.50', r['lines'])
        self.assertEqual(d.get('/api/logs/maintenance')['lines'], []) if not src['maintenance']['files'] else None
        for bad in ('/api/logs/other', '/api/logs/runner?file=../../x'):
            with self.assertRaises(urllib.error.HTTPError): d.get(bad)


class Lessons(Base):
    def learn(self, *args, ok=True):
        r = self.fl('learn', *args, ok=ok)
        return json.loads(r.stdout) if ok else r

    def test_category_required_and_validated(self):
        self.assertNotEqual(self.fl('learn', 'add', 'No category here', ok=False).returncode, 0)
        self.assertNotEqual(self.fl('learn', 'add', 'Bad one', '--category', 'misc', ok=False).returncode, 0)
        self.assertIn('added', self.learn('add', 'Use cargo check in edit loops', '--category', 'tooling', '--tags', 'rust'))
        same = self.learn('add', 'use cargo check in edit loops.', '--category', 'tooling'); self.assertIn('updated', same)
        other = self.learn('add', 'Use cargo check in edit loops', '--category', 'performance'); self.assertIn('added', other)  # same text, other category: separate lesson

    def test_list_filter_summary_distill_by_category(self):
        for text, cat in (('Owner wants small PRs', 'owner-style'), ('Owner wants small PRs', 'owner-style'), ('Cache the parser output', 'performance'), ('Parser tests need fixtures', 'testing'),
                          ('Root cause: stale lock file', 'errors'), ('Files live under src/', 'structure')):
            self.learn('add', text, '--category', cat, '--tags', cat)
        self.assertEqual([x['category'] for x in self.learn('list', '--category', 'testing')], ['testing'])
        self.assertEqual(len(self.learn('list', '--limit', '20')), 5)
        s = self.learn('summary', '--refresh')
        self.assertEqual(s['total'], 5); self.assertEqual(sorted(s['categories']), sorted(['workflow', 'owner-style', 'project', 'structure', 'errors', 'testing', 'performance', 'tooling']))
        o = s['categories']['owner-style']; self.assertEqual((o['count'], o['trend'], o['new_7d']), (1, 'new', 1)); self.assertEqual(o['lines'], ['Owner wants small PRs'])
        self.assertEqual((s['categories']['workflow']['count'], s['categories']['workflow']['lines'], s['categories']['workflow']['trend']), (0, [], 'none'))
        self.assertTrue((self.root / '.axonloop/project/lessons-summary.json').is_file())
        dist = self.learn('distill', '--category', 'owner-style'); self.assertEqual(list(dist['candidates']), ['owner-style'])
        self.assertEqual(self.learn('distill', '--category', 'testing', '--min', '2')['candidates'], {})
        lid = self.learn('list', '--category', 'errors')[0]['id']
        self.assertGreater(self.learn('confirm', lid)[lid], 0.6); self.assertLess(self.learn('refute', lid)[lid], 0.6)
        self.learn('delete', lid); self.assertEqual(self.learn('list', '--category', 'errors'), [])
        self.assertEqual(self.learn('summary', '--refresh')['categories']['errors']['count'], 0)

    def test_auto_capture_from_owner_blockers_and_failed_tests(self):
        self.fl('project', 'decision', 'Always squash merge', '--by', 'owner'); self.fl('project', 'decision', 'agent note', '--by', 'agent')
        lease = json.loads(self.fl('project', 'claim', 'A-3', 'w').stdout)['lease']
        self.fl('project', 'block', 'A-3', lease, 'needs prod key', '--kind', 'credentials')
        self.fl('project', 'unblock', 'A-3', 'owner supplied key')
        self.fl('project', 'ask', 'Which db?', '--option', 'sqlite', '--option', 'postgres', '--recommend', '0', '--task', 'A-1')
        self.fl('project', 'answer', 'Q-0001', '--choice', '1', '--by', 'owner')
        by = {}
        for x in self.learn('list', '--limit', '50'): by.setdefault(x['category'], []).append(x['text'])
        self.assertEqual(len(by['owner-style']), 2); self.assertIn('Owner decision: Always squash merge', by['owner-style'])
        self.assertTrue(any('Which db?' in t and 'postgres' in t for t in by['owner-style']))
        self.assertEqual(len(by['errors']), 1); self.assertIn('needs prod key', by['errors'][0]); self.assertIn('owner supplied key', by['errors'][0])
        reg = self.root / 'test.json'
        reg.write_text(json.dumps({'id': 'T-1', 'tasks': ['A-1'], 'argv': [sys.executable, '-c', 'raise SystemExit(1)'], 'paths': ['tasks.json']}))
        self.fl('quality', 'register', reg); self.fl('quality', 'run', 'T-1', ok=False)
        self.assertTrue(any('Test T-1 fail' in x['text'] for x in self.learn('list', '--category', 'testing')))

    def test_lessons_in_state_and_api_actions(self):
        d = self.dash()
        self.assertEqual(d.get('/api/state')['lessons']['items'], [])
        ws = WsClient(d.port, '/api/ws'); snap = ws.json()
        d.post('/api/lessons/add', {'text': 'Dashboard lesson', 'category': 'workflow'})
        delta = ws.json(20); self.assertEqual(delta['type'], 'delta'); self.assertEqual(delta['set']['lessons']['items'][0]['text'], 'Dashboard lesson')
        ws.close()
        st = d.get('/api/state')['lessons']; lid = st['items'][0]['id']
        self.assertEqual(st['summary']['categories']['workflow']['count'], 1); self.assertIn('performance', st['categories'])
        d.post('/api/lessons/confirm', {'id': lid}); self.assertGreater(d.get('/api/state')['lessons']['items'][0]['confidence'], 0.6)
        with self.assertRaises(urllib.error.HTTPError): d.post('/api/lessons/add', {'text': 'x', 'category': 'nope'})
        d.post('/api/lessons/delete', {'id': lid}); self.assertEqual(d.get('/api/state')['lessons']['items'], [])

    def test_maintenance_prunes_lessons(self):
        self.learn('add', 'Short lived', '--category', 'project', '--days', '0')
        self.fl('maintenance')
        self.assertEqual(json.loads((self.root / '.axonloop/project/lessons.json').read_text())['lessons'], {})


class PlanCommands(Base):
    def test_priorities_rephase_assign_split_merge(self):
        f = self.root / 'p.json'; f.write_text(json.dumps({'A-3': 80, 'A-2': 10})); self.fl('project', 'priorities', f)
        self.assertEqual(json.loads(self.fl('project', 'show', 'A-3').stdout)['priority'], 80)
        f.write_text(json.dumps({'A-3': 101})); self.assertEqual(self.fl('project', 'priorities', f, ok=False).returncode, 1)
        self.fl('project', 'assign', 'A-3', 'opus'); self.assertEqual(self.fl('project', 'assign', 'A-3', 'gpt', ok=False).returncode, 1)
        lease = json.loads(self.fl('project', 'claim', 'A-1', 'w').stdout)['lease']; self.assertTrue(lease)
        self.assertEqual(self.fl('project', 'split', 'A-1', f, ok=False).returncode, 1)  # running tasks cannot be split
        self.assertIn('"valid": true', self.fl('project', 'validate').stdout)


class SetupHealing(unittest.TestCase):
    def test_fresh_setup_install_doctor_engine_removed_resetup(self):
        import shutil
        with tempfile.TemporaryDirectory() as t:
            home = Path(t) / 'home'; root = Path(t) / 'proj'; root.mkdir()
            denv, penv = support.dev_env(AXONLOOP_HOME=str(home)), support.proj_env(home)
            out = json.loads(support.dev('setup', env=denv).stdout)
            self.assertEqual(out['installed'], [support.VERSION]); self.assertFalse(out['on_path']); self.assertIn('--path', out['next'])
            support.install(root, home=home)
            doc = json.loads(support.fl(root, 'doctor', env=penv).stdout)
            self.assertTrue(doc['ok'], doc['problems'])
            self.assertTrue(all(p.get('fix') for p in doc['problems'] if p['level'] != 'info' or p['check'] in ('path', 'trust')), doc['problems'])
            self.assertIn('axonloop setup --path', [p for p in doc['problems'] if p['check'] == 'path'][0]['fix'])
            shutil.rmtree(home / 'engines')  # the engine disappears
            r = support.fl(root, 'doctor', env=penv)
            self.assertNotEqual(r.returncode, 0); self.assertIn('no engine', r.stderr); self.assertIn('axonloop setup', r.stderr); self.assertIn('fl.py vendor', r.stderr)
            support.dev('setup', env=denv)
            r = support.fl(root, 'doctor', env=penv)
            self.assertTrue(json.loads(r.stdout)['ok'], r.stdout + r.stderr)
            # a project with an old pin finds the new engine and is told how to update
            (root / '.axonloop/VERSION').write_text('9.0.1\n')
            r = support.fl(root, 'version', env=penv)
            self.assertNotEqual(r.returncode, 0); self.assertIn('no engine', r.stderr)  # other major: no silent guess
            (root / '.axonloop/VERSION').write_text(f"{support.VERSION.split('.')[0]}.0.1\n")
            r = support.fl(root, 'version', env=penv)
            self.assertEqual(r.returncode, 0, r.stderr); self.assertIn('update apply', r.stderr)
            doc = json.loads(support.fl(root, 'doctor', env=penv).stdout)
            self.assertIn('engine-pin', [p['check'] for p in doc['problems']])

    def test_install_guide_ships_with_projects_and_matches(self):
        a = (support.REPO / 'docs/INSTALL.md').read_text(encoding='utf-8'); b = (support.ENGINE / 'docs/protocols/install.md').read_text(encoding='utf-8')
        self.assertEqual(a, b)
        for section in ('## A. Global setup', '## B. Add AxonLoop', '## C. Migrating', '## D. Troubleshooting'):
            self.assertIn(section, a)


class Registration(unittest.TestCase):
    def test_register_mcp_keeps_other_servers(self):
        sys.path.insert(0, str(support.ENGINE / 'core'))
        import harness
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / '.mcp.json'; f.write_text(json.dumps({'mcpServers': {'other': {'command': 'x'}}}))
            self.assertEqual(harness.register_mcp(t), 'added'); self.assertEqual(harness.register_mcp(t), 'unchanged')
            servers = json.loads(f.read_text())['mcpServers']; self.assertEqual(set(servers), {'other', 'axonloop'})
            f.write_text('{broken'); self.assertEqual(harness.register_mcp(t), 'invalid'); self.assertEqual(f.read_text(), '{broken')


if __name__ == '__main__':
    unittest.main()
