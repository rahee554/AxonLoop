"""Claude Workspace in the hub: sessions and agents come from Claude Code transcripts (no SDK).

Every test builds its own fake ~/.claude in a temp folder (AXONLOOP_CLAUDE_DIR), so the owner's real transcripts
are never read and nothing is written outside the temp folder.
"""
import sys
import io, json, os, shutil, socket, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'src' / 'axonloop' / 'dashboard'))
import workspace  # noqa: E402
import wsproto  # noqa: E402

SID = '11111111-2222-3333-4444-555555555555'
AID_LIVE = 'aaaaaaa1'
AID_DONE = 'aaaaaaa2'
SECRET = 'sk-abcdefghijklmnopqrstuvwxyz0123'


def jl(*objs):
    return ''.join(json.dumps(o) + '\n' for o in objs)


class FakeHandler:
    """Just enough of BaseHTTPRequestHandler for workspace.route()."""

    def __init__(self, path, command='GET', token=None, body=None):
        self.path, self.command = path, command
        self.headers = {'x-workspace-token': token} if token else {}
        if body is not None:
            raw = json.dumps(body).encode('utf8')
            self.headers['Content-Length'] = str(len(raw))
            self.rfile = io.BytesIO(raw)
        else:
            self.rfile = io.BytesIO(b'')
        self.wfile = io.BytesIO()
        self.status = None
        self.sent = {}
        self.json = None
        self.close_connection = False

    def send_response(self, code):
        self.status = code

    def send_header(self, k, v):
        self.sent[k] = v

    def end_headers(self):
        pass

    def send_error(self, code, *_):
        self.status = code

    def _json(self, code, data):
        self.status, self.json = code, data


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axonloop-tests-ws-'))
        self.claude = self.tmp / 'claude'
        self.old = os.environ.get('AXONLOOP_CLAUDE_DIR')
        os.environ['AXONLOOP_CLAUDE_DIR'] = str(self.claude)
        workspace._cache.update(at=0.0, value=None)
        workspace._info.clear()
        workspace._registry.clear()
        self.real_fl = workspace.AXONLOOP_PROJECTS
        workspace.AXONLOOP_PROJECTS = lambda: [{'id': 'fl:c:/work/demo-app', 'name': 'demo-app', 'path': 'C:\\Work\\demo-app',
                                                 'source': 'axonloop', 'version': '0.7.19', 'online': False}]
        self.now = time.time()
        self.folder = self.claude / 'projects' / 'C--Work-demo-app'
        self.folder.mkdir(parents=True)
        sess = self.folder / f'{SID}.jsonl'
        sess.write_text(jl(
            {'type': 'user', 'cwd': 'C:\\Work\\demo-app', 'message': {'content': '<system-reminder>x</system-reminder> Build the login page'}},
            {'type': 'assistant', 'timestamp': '2026-12-10T10:00:00Z', 'message': {'content': [
                {'type': 'text', 'text': f'Using key {SECRET} now'},
                {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'npm test'}}]}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'ok', 'is_error': False}]}},
            {'type': 'user', 'isSidechain': True, 'message': {'content': 'hidden sidechain'}},
            {'type': 'ai-title', 'aiTitle': 'Login page build'},
        ), encoding='utf8')
        sub = self.folder / SID / 'subagents'
        sub.mkdir(parents=True)
        (sub / f'agent-{AID_LIVE}.jsonl').write_text(jl({'type': 'user', 'isSidechain': True, 'message': {'content': 'live'}}), encoding='utf8')
        (sub / f'agent-{AID_LIVE}.meta.json').write_text(json.dumps({'agentType': 'Explore', 'description': 'Map routes'}), encoding='utf8')
        (sub / f'agent-{AID_DONE}.jsonl').write_text(jl({'type': 'user', 'isSidechain': True, 'message': {'content': 'done'}}), encoding='utf8')
        (sub / f'agent-{AID_DONE}.meta.json').write_text(json.dumps({'agentType': 'general', 'finished': True}), encoding='utf8')
        for p in [sess, sub / f'agent-{AID_LIVE}.jsonl', sub / f'agent-{AID_DONE}.jsonl']:
            os.utime(p, (self.now, self.now))

    def tearDown(self):
        workspace.AXONLOOP_PROJECTS = self.real_fl
        if self.old is None:
            os.environ.pop('AXONLOOP_CLAUDE_DIR', None)
        else:
            os.environ['AXONLOOP_CLAUDE_DIR'] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scan_reads_sessions_title_and_subagents(self):
        value, agents = workspace.scan(self.now)
        self.assertEqual(value['status'], 'ok')
        proj = value['items'][0]
        self.assertEqual(proj['folder'], 'C--Work-demo-app')
        self.assertEqual(proj['path'], 'C:\\Work\\demo-app')
        sess = proj['sessions'][0]
        self.assertEqual(sess['id'], SID)
        self.assertEqual(sess['title'], 'Login page build')
        self.assertEqual(sess['firstPrompt'], 'Build the login page')  # wrapper stripped
        self.assertEqual(sess['state'], 'active')
        self.assertEqual(sess['subagentCount'], 2)
        by_id = {s['agentId']: s for s in sess['subagents']}
        self.assertEqual(by_id[AID_LIVE]['type'], 'Explore')
        self.assertEqual(by_id[AID_LIVE]['description'], 'Map routes')
        self.assertNotIn(AID_DONE, by_id)  # finished subagents are not listed

    def test_quiet_subagent_waiting_on_a_tool_still_counts_as_running(self):
        sub = self.folder / SID / 'subagents'
        waiting = sub / 'agent-waitingaaa111.jsonl'
        waiting.write_text(jl({'type': 'assistant', 'agentId': 'waitingaaa111', 'isSidechain': True, 'message': {'model': 'claude-haiku-5-5', 'content': [
            {'type': 'tool_use', 'id': 'toolu_wait', 'name': 'Bash', 'input': {'command': 'sleep 300'}}]}}), encoding='utf8')
        (sub / 'agent-waitingaaa111.meta.json').write_text(json.dumps({'agentType': 'general-purpose', 'description': 'Wait 5 min',
                                                                      'model': 'haiku'}), encoding='utf8')
        old = self.now - 600  # ten minutes quiet: past the two-minute window, inside the 30-minute cap
        os.utime(waiting, (old, old))
        _, agents = workspace.scan(self.now)
        ids = [a['agentId'] for a in agents]
        self.assertIn('waitingaaa111', ids)
        match = next(a for a in agents if a['agentId'] == 'waitingaaa111')
        self.assertEqual(match['model'], 'haiku')
        # Once the call has a result the agent has gone on or finished, so it is no longer listed as running.
        waiting.write_text(jl({'type': 'assistant', 'isSidechain': True, 'message': {'content': [
            {'type': 'tool_use', 'id': 'toolu_wait', 'name': 'Bash', 'input': {}}]}},
            {'type': 'user', 'isSidechain': True, 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_wait', 'content': 'ok'}]}}), encoding='utf8')
        os.utime(waiting, (old, old))
        _, agents = workspace.scan(self.now + 1)
        self.assertNotIn('waitingaaa111', [a['agentId'] for a in agents])

    def test_axonloop_summary_runs_only_for_registered_projects(self):
        root = self.tmp / 'fl-proj'
        (root / '.axonloop').mkdir(parents=True)
        (root / '.axonloop' / 'fl.py').write_text(
            'import json\nprint(json.dumps({"counts": {"done": 1, "running": 2, "blocked": 0, "review": 0}, "ready": 3}))\n', encoding='utf8')
        real = workspace.AXONLOOP_PROJECTS
        workspace.AXONLOOP_PROJECTS = lambda: [{'id': 'fl:stub', 'name': 'stub', 'path': str(root), 'source': 'axonloop'}]
        try:
            value = workspace.axonloop_summary('fl:stub')
            self.assertTrue(value['installed'])
            self.assertEqual(value['counts']['running'], 2)
            self.assertEqual(value['ready'], 3)
            with self.assertRaises(LookupError):
                workspace.axonloop_summary('fl:not-registered')  # ids outside the registry never run anything
        finally:
            workspace.AXONLOOP_PROJECTS = real
            workspace._fl_summary.clear()

    def test_send_streams_text_deltas_then_done(self):
        old = self.now - 3600  # an idle session, so the send is allowed
        idle = self.folder / '22222222-3333-4444-5555-666666666666.jsonl'
        idle.write_text(jl({'type': 'user', 'cwd': str(self.tmp), 'message': {'content': 'hello'}}), encoding='utf8')
        os.utime(idle, (old, old))
        tid = workspace.transcript_id(idle)
        script = ('import json,sys\n'
                  'sys.stdin.read()\n'
                  'for part in ["Hel", "lo"]:\n'
                  '    print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": part}}}), flush=True)\n')
        real = workspace._claude_argv
        workspace._claude_argv = lambda sid: [sys.executable, '-c', script]
        try:
            workspace.send_message(tid, 'hi')
            proc = workspace._chat_procs[tid]
            proc.wait(10)
            time.sleep(0.2)
            events = workspace._chat_streams[tid]['events']
            deltas = ''.join(e['text'] for e in events if e['type'] == 'chat-delta')
            self.assertEqual(deltas, 'Hello')
            self.assertEqual(events[-1]['type'], 'chat-done')
            self.assertIsNone(events[-1]['error'])
        finally:
            workspace._claude_argv = real
            workspace._chat_streams.pop(tid, None)
            workspace._chat_procs.pop(tid, None)

    def test_usage_summary_counts_recent_tokens_only(self):
        from datetime import datetime, timezone
        now = time.time()
        recent = datetime.fromtimestamp(now - 600, timezone.utc).isoformat().replace('+00:00', 'Z')
        older = datetime.fromtimestamp(now - 3 * 3600 * 2, timezone.utc).isoformat().replace('+00:00', 'Z')
        f = self.folder / f'{SID}.jsonl'
        f.write_text(jl(
            {'type': 'assistant', 'timestamp': recent, 'message': {'id': 'msg_1', 'usage': {'input_tokens': 100, 'output_tokens': 50,
                                                                             'cache_creation_input_tokens': 10, 'cache_read_input_tokens': 999}}},
            {'type': 'assistant', 'timestamp': recent, 'message': {'id': 'msg_1', 'usage': {'input_tokens': 100, 'output_tokens': 50,
                                                                             'cache_creation_input_tokens': 10, 'cache_read_input_tokens': 999}}},  # streamed duplicate
            {'type': 'assistant', 'timestamp': older, 'message': {'id': 'msg_2', 'usage': {'input_tokens': 1000, 'output_tokens': 1000}}},
        ), encoding='utf8')
        workspace._usage.update(at=0.0, value=None)
        value = workspace.usage_summary(now)
        self.assertEqual(value['fiveHour'], 160)          # 100 + 50 + 10 within 5 h
        self.assertEqual(value['day'], 2160)              # plus the 6 h-old line, still inside 24 h
        self.assertEqual(value['cacheReads5h'], 999)
        self.assertTrue(value['estimate'])
        workspace._usage.update(at=0.0, value=None)

    def test_bash_commands_show_running_until_a_result_arrives(self):
        path = self.folder / f'{SID}.jsonl'
        path.write_text(jl(
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'toolu_a', 'name': 'Bash', 'input': {'command': 'npm test'}}]}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_a', 'content': 'ok'}]}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'toolu_b', 'name': 'Bash', 'input': {'command': 'sleep 300 --token sk-abcdefghijklmnopqrstu'}}]}},
        ), encoding='utf8')
        calls = workspace._bash_calls(str(path))
        self.assertEqual([c['state'] for c in calls], ['done', 'running'])
        self.assertEqual(calls[0]['command'], 'npm test')
        self.assertNotIn('sk-abcdefghijklmnopqrstu', calls[1]['command'])  # secrets are redacted

    def test_only_unfinished_recent_subagents_are_running_agents(self):
        _, agents = workspace.scan(self.now)
        self.assertEqual([a['agentId'] for a in agents], [AID_LIVE])
        self.assertEqual(agents[0]['state'], 'active')
        self.assertEqual(agents[0]['agentType'], 'Explore')

    def test_session_lists_only_running_subagents(self):
        value, _ = workspace.scan(self.now)
        sess = value['items'][0]['sessions'][0]
        listed = [s['agentId'] for s in sess['subagents']]
        self.assertEqual(listed, [AID_LIVE])          # the finished one is counted, not listed
        self.assertEqual(sess['subagentCount'], 2)

    def test_state_lists_axonloop_projects_as_workspace_projects(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        proj = boot.json['state']['projects'][0]
        self.assertEqual((proj['source'], proj['name']), ('axonloop', 'demo-app'))

    def test_idle_session_after_two_minutes(self):
        value, agents = workspace.scan(self.now + 600)
        self.assertEqual(value['items'][0]['sessions'][0]['state'], 'idle')
        self.assertEqual(agents, [])

    def test_missing_projects_folder_is_empty_not_error(self):
        os.environ['AXONLOOP_CLAUDE_DIR'] = str(self.tmp / 'nothing-here')
        value, agents = workspace.scan(self.now)
        self.assertEqual((value['status'], value['items'], agents), ('empty', [], []))

    def test_transcript_tail_redacts_skips_sidechain_and_pages(self):
        tid = workspace.transcript_id(self.folder / f'{SID}.jsonl')
        res = workspace.read_tail(tid, limit=10)
        texts = [m['text'] for m in res['messages']]
        self.assertIn('Build the login page', texts)
        self.assertNotIn('hidden sidechain', texts)
        joined = ' '.join(texts)
        self.assertNotIn(SECRET, joined)
        self.assertIn('[REDACTED]', joined)
        self.assertTrue(any(m.get('tool', {}).get('name') == 'Bash' for m in res['messages']))
        small = workspace.read_tail(tid, limit=2)
        # limit is soft by at most one transcript line (an assistant line can hold text + tool_use)
        self.assertLessEqual(len(small['messages']), 3)
        self.assertIsNotNone(small['nextCursor'])

    def test_transcript_id_must_be_known_and_well_formed(self):
        with self.assertRaises(ValueError):
            workspace.read_tail('../../etc/passwd')
        with self.assertRaises(LookupError):
            workspace.read_tail('0' * 24)

    def test_api_bootstrap_then_token_is_required(self):
        h = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(h, '/hub/workspace/api/bootstrap')
        self.assertEqual(h.status, 200)
        token = h.json['token']
        self.assertEqual(h.json['state']['discovered']['projects']['status'], 'ok')

        denied = FakeHandler('/hub/workspace/api/state')
        workspace.route(denied, '/hub/workspace/api/state')
        self.assertEqual(denied.status, 403)

        ok = FakeHandler('/hub/workspace/api/state', token=token)
        workspace.route(ok, '/hub/workspace/api/state')
        self.assertEqual(ok.status, 200)
        self.assertEqual(ok.json['capabilities']['sdk'], False)

    def test_api_history_comes_from_transcripts(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        h = FakeHandler('/hub/workspace/api/history?projectId=fl:c:/work/demo-app', token=boot.json['token'])
        workspace.route(h, '/hub/workspace/api/history')  # the hub passes the path without its query string
        self.assertEqual(h.status, 200)
        self.assertEqual(h.json[0]['id'], SID)

    def test_open_axonloop_project_returns_it_and_its_sessions(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        tok = boot.json['token']
        post = FakeHandler('/hub/workspace/api/projects', command='POST', token=tok, body={'path': 'C:\\Work\\demo-app'})
        workspace.route(post, '/hub/workspace/api/projects')
        self.assertEqual(post.status, 200)
        self.assertEqual(post.json['source'], 'axonloop')  # registered projects are returned, not duplicated
        hist = FakeHandler('/hub/workspace/api/history', token=tok)
        workspace.route(hist, '/hub/workspace/api/history')
        self.assertEqual(hist.status, 404)  # the fake project path is not a real folder in this test's history query
        hist = FakeHandler('/hub/workspace/api/history?projectId=' + post.json['id'], token=tok)
        workspace.route(hist, '/hub/workspace/api/history')
        self.assertEqual(hist.status, 200)
        self.assertEqual(hist.json[0]['id'], SID)

    def test_open_plain_folder_is_read_only_in_memory(self):
        folder = self.tmp / 'plain'
        folder.mkdir()
        proj = workspace.open_project(str(folder), 'plain one')
        self.assertEqual((proj['source'], proj['name']), ('path', 'plain one'))
        self.assertEqual(workspace.history_for_project(proj['id']), [])  # no transcripts for that folder
        with self.assertRaises(ValueError):
            workspace.open_project(str(self.tmp / 'missing'))
        workspace._added.clear()

    def test_files_list_and_preview_stay_inside_the_project(self):
        folder = self.tmp / 'proj'
        (folder / 'src').mkdir(parents=True)
        (folder / 'README.md').write_text('hello', encoding='utf8')
        (folder / 'bin.dat').write_bytes(b'\0\1\2')
        (self.tmp / 'secret.txt').write_text('outside', encoding='utf8')
        proj = workspace.open_project(str(folder), 'proj')
        listing = workspace.list_files(proj['id'], '')
        self.assertEqual([e['name'] for e in listing['entries']], ['src', 'bin.dat', 'README.md'])  # folders first, then A-Z
        self.assertTrue(listing['entries'][0]['directory'])
        self.assertEqual(workspace.list_files(proj['id'], 'README.md')['content'], 'hello')
        self.assertIn('binary', workspace.list_files(proj['id'], 'bin.dat')['content'])
        with self.assertRaises(PermissionError):
            workspace.list_files(proj['id'], '../secret.txt')
        with self.assertRaises(LookupError):
            workspace.list_files(proj['id'], 'nope')
        workspace._added.clear()

    def test_websocket_auth_subscribe_and_live_append(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        server, client = socket.socketpair()
        client.settimeout(10)
        h = FakeHandler('/hub/workspace/ws')
        h.headers = {'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Sec-WebSocket-Key': wsproto.new_key(),
                     'Sec-WebSocket-Version': '13', 'Host': '127.0.0.1:8766'}
        h.connection = server
        h.wfile = server.makefile('wb', buffering=0)
        worker = threading.Thread(target=workspace.ws_serve, args=(h,), daemon=True)
        worker.start()
        head = b''
        while b'\r\n\r\n' not in head:
            head += client.recv(1)
        self.assertIn(b'101 Switching Protocols', head)
        buf = bytearray()

        def recv_exact(n):
            while len(buf) < n:
                chunk = client.recv(n - len(buf))
                if not chunk:
                    raise EOFError
                buf.extend(chunk)
            out = bytes(buf[:n])
            del buf[:n]
            return out

        def send(obj):
            client.sendall(wsproto.encode_frame(wsproto.OP_TEXT, json.dumps(obj), mask=True))

        def recv_json():
            _, data, _ = wsproto.read_frame(recv_exact)
            return json.loads(data)

        send({'type': 'auth', 'token': boot.json['token']})
        self.assertEqual(recv_json()['type'], 'ready')
        path = self.folder / f'{SID}.jsonl'
        tid = workspace.transcript_id(path)
        send({'type': 'subscribe-transcript', 'id': tid, 'offset': os.path.getsize(path)})
        self.assertEqual(recv_json()['type'], 'transcript-subscribed')
        with open(path, 'a', encoding='utf8') as f:
            f.write(json.dumps({'type': 'user', 'message': {'content': 'a live line'}}) + '\n')
        packet = recv_json()
        self.assertEqual(packet['type'], 'transcript-append')
        self.assertIn('a live line', json.dumps(packet['messages']))
        client.sendall(wsproto.encode_frame(wsproto.OP_CLOSE, b'', mask=True))
        worker.join(5)
        self.assertFalse(worker.is_alive())
        client.close()
        server.close()

    def test_edit_tool_calls_carry_red_and_green_lines(self):
        diff = workspace._diff('Edit', {'file_path': 'a.py', 'old_string': 'x = 1\ny = 2', 'new_string': 'x = 3'})
        self.assertEqual([(l['op'], l['text']) for l in diff], [('-', 'x = 1'), ('-', 'y = 2'), ('+', 'x = 3')])
        self.assertEqual([l['op'] for l in workspace._diff('Write', {'content': 'new\nfile'})], ['+', '+'])
        self.assertIsNone(workspace._diff('Bash', {'command': 'ls'}))
        msgs = workspace.normalize({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Edit', 'input': {'old_string': 'a', 'new_string': 'b'}}]}}, 'session')
        self.assertEqual(msgs[0]['diff'][1], {'op': '+', 'text': 'b'})

    def test_websocket_pushes_changed_when_a_session_appears(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        server, client = socket.socketpair()
        client.settimeout(15)
        h = FakeHandler('/hub/workspace/ws')
        h.headers = {'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Sec-WebSocket-Key': wsproto.new_key(),
                     'Sec-WebSocket-Version': '13', 'Host': '127.0.0.1:8766'}
        h.connection = server
        h.wfile = server.makefile('wb', buffering=0)
        worker = threading.Thread(target=workspace.ws_serve, args=(h,), daemon=True)
        worker.start()
        head = b''
        while b'\r\n\r\n' not in head:
            head += client.recv(1)
        buf = bytearray()

        def recv_exact(n):
            while len(buf) < n:
                chunk = client.recv(n - len(buf))
                if not chunk:
                    raise EOFError
                buf.extend(chunk)
            out = bytes(buf[:n])
            del buf[:n]
            return out

        client.sendall(wsproto.encode_frame(wsproto.OP_TEXT, json.dumps({'type': 'auth', 'token': boot.json['token']}), mask=True))
        _, data, _ = wsproto.read_frame(recv_exact)
        self.assertEqual(json.loads(data)['type'], 'ready')
        time.sleep(workspace.CACHE_S + 0.5)  # first tick records the current list silently
        newer = self.folder / '11111111-2222-3333-4444-555555555555.jsonl'
        newer.write_text(jl({'type': 'user', 'cwd': 'C:\\Work\\demo-app', 'message': {'content': 'hi'}}), encoding='utf8')
        seen = None
        for _ in range(4):
            _, data, _ = wsproto.read_frame(recv_exact)
            msg = json.loads(data)
            if msg.get('type') == 'changed':
                seen = msg
                break
        self.assertIsNotNone(seen, 'server should push changed after a new session appears')
        client.sendall(wsproto.encode_frame(wsproto.OP_CLOSE, b'', mask=True))
        worker.join(5)
        client.close()
        server.close()

    def test_websocket_rejects_wrong_token(self):
        server, client = socket.socketpair()
        client.settimeout(10)
        h = FakeHandler('/hub/workspace/ws')
        h.headers = {'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Sec-WebSocket-Key': wsproto.new_key(),
                     'Sec-WebSocket-Version': '13'}
        h.connection = server
        h.wfile = server.makefile('wb', buffering=0)
        worker = threading.Thread(target=workspace.ws_serve, args=(h,), daemon=True)
        worker.start()
        head = b''
        while b'\r\n\r\n' not in head:
            head += client.recv(1)
        client.sendall(wsproto.encode_frame(wsproto.OP_TEXT, json.dumps({'type': 'auth', 'token': 'wrong'}), mask=True))
        def rx(n):
            out = b''
            while len(out) < n:
                chunk = client.recv(n - len(out))
                if not chunk:
                    raise EOFError
                out += chunk
            return out

        op, data, _ = wsproto.read_frame(rx)
        self.assertEqual(op, wsproto.OP_CLOSE)
        self.assertEqual(int.from_bytes(data[:2], 'big'), 4401)
        worker.join(5)
        client.close()
        server.close()

    def test_sdk_and_live_routes_answer_501(self):
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        tok = boot.json['token']
        for method, name in [('POST', 'message'), ('POST', 'terminals'), ('GET', 'events')]:
            h = FakeHandler(f'/hub/workspace/api/{name}', command=method, token=tok)
            workspace.route(h, f'/hub/workspace/api/{name}')
            self.assertEqual(h.status, 501, name)
            self.assertTrue(h.close_connection)

    def test_static_index_has_csp_and_redirect_without_slash(self):
        h = FakeHandler('/hub/workspace')
        workspace.route(h, '/hub/workspace')
        self.assertEqual(h.status, 302)
        h = FakeHandler('/hub/workspace/')
        workspace.route(h, '/hub/workspace/')
        self.assertEqual(h.status, 200)
        self.assertIn("script-src 'self'", h.sent['Content-Security-Policy'])
        self.assertIn(b'ws-base', h.wfile.getvalue())

    def test_send_refuses_active_session_subagent_and_empty_text(self):
        workspace.scan(self.now)
        sess_tid = workspace.transcript_id(str(self.folder / f'{SID}.jsonl'))
        sub_tid = workspace.transcript_id(str(self.folder / SID / 'subagents' / f'agent-{AID_LIVE}.jsonl'))
        self.assertEqual(workspace.send_message(sess_tid, 'hello')['queued'], 1)  # active: kept until it is idle
        workspace._queues.pop(sess_tid, None)
        with self.assertRaises(ValueError):                   # subagents are read-only
            workspace.send_message(sub_tid, 'hello')
        with self.assertRaises(ValueError):
            workspace.send_message(sess_tid, '   ')
        with self.assertRaises(LookupError):
            workspace.send_message('0' * 24, 'hello')

    def test_send_route_maps_refusals_to_http_codes(self):
        workspace.scan(self.now)
        sess_tid = workspace.transcript_id(str(self.folder / f'{SID}.jsonl'))
        boot = FakeHandler('/hub/workspace/api/bootstrap')
        workspace.route(boot, '/hub/workspace/api/bootstrap')
        token = boot.json['token']
        h = FakeHandler('/hub/workspace/api/transcript/send', command='POST', token=token,
                        body={'id': sess_tid, 'text': 'hello'})
        workspace.route(h, '/hub/workspace/api/transcript/send')
        self.assertEqual(h.status, 202)
        self.assertEqual(h.json['queued'], 1)
        workspace._queues.pop(sess_tid, None)
        bad = FakeHandler('/hub/workspace/api/transcript/send', command='POST', token=token,
                          body={'id': sess_tid, 'text': 'hello', 'mode': 'later'})
        workspace.route(bad, '/hub/workspace/api/transcript/send')
        self.assertEqual(bad.status, 400)

    def test_static_rejects_unknown_files(self):
        h = FakeHandler('/hub/workspace/../../secret')
        workspace.route(h, '/hub/workspace/../../secret')
        self.assertEqual(h.status, 404)


if __name__ == '__main__':
    unittest.main()
