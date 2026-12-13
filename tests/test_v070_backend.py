"""0.7.0 dashboard endpoints: runner log/chat/message, MCP status, update info, settings (validation, auth)."""
import json, subprocess, sys, tempfile, unittest, urllib.error, urllib.request
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run


class Backend070(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        r = support.fl(self.root, 'project', 'onboard', prof); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.dash = subprocess.Popen([sys.executable, str(self.root / '.axonloop/fl.py'), 'dashboard', '--port', '0', '--no-browser'], cwd=self.root,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=support.proj_env())
        self.url = self.dash.stdout.readline().strip().split()[-1]
        self.token = self.get('/api/state')['token']
        self.rt = self.root / '.axonloop/runtime/runner'

    def tearDown(self):
        self.dash.terminate()
        try:
            self.dash.wait(10)
        except subprocess.TimeoutExpired:
            self.dash.kill()
        self.dash.stdout.close(); self.dash.stderr.close()
        self.tmp.cleanup()

    def get(self, path):
        return json.loads(urllib.request.urlopen(self.url + path, timeout=60).read())

    def req(self, path, body, origin=None, token=None):
        data = json.dumps(body).encode() if body is not None else b'{}'
        r = urllib.request.Request(self.url + path, method='POST', data=data, headers={
            'Content-Type': 'application/json', 'Origin': origin or self.url, 'X-Project-Token': self.token if token is None else token})
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def status(self, path):
        try:
            urllib.request.urlopen(self.url + path, timeout=60).read(); return 200
        except urllib.error.HTTPError as e:
            return e.code

    def test_post_auth(self):
        for path in ('/api/runner/message', '/api/settings', '/api/runner/stop', '/api/update/apply'):
            self.assertEqual(self.req(path, {'text': 'x'}, origin='https://example.com')[0], 403, path)
            self.assertEqual(self.req(path, {'text': 'x'}, token='bad')[0], 403, path)

    def test_runner_status_and_log(self):
        self.assertIn('running', self.get('/api/runner'))
        self.assertEqual(self.status('/api/runner/log'), 400)  # no log yet
        self.rt.mkdir(parents=True, exist_ok=True)
        log = self.rt / 'run-1.log'; log.write_text('\n'.join(f'line{i}' for i in range(50)), encoding='utf-8')
        (self.rt / 'runner.json').write_text(json.dumps({'log': str(log)}))
        self.assertEqual(self.get('/api/runner/log?lines=3')['lines'], ['line47', 'line48', 'line49'])
        self.assertEqual(len(self.get('/api/runner/log?lines=99999')['lines']), 50)
        self.assertEqual(self.status('/api/runner/log?lines=abc'), 400)
        outside = Path(self.tmp.name) / 'outside.log'; outside.write_text('secret')
        (self.rt / 'runner.json').write_text(json.dumps({'log': str(outside)}))
        self.assertEqual(self.status('/api/runner/log'), 400)

    def test_message_validation_and_chat(self):
        for bad in ({}, {'text': ''}, {'text': '   '}, {'text': 5}, {'text': 'a' * 4001}, {'text': 'bad\x07char'}, {'text': 'tab\there'}):
            self.assertEqual(self.req('/api/runner/message', bad)[0], 400, bad)
        code, out = self.req('/api/runner/message', {'text': 'hello\nworld'})
        self.assertEqual(code, 200); self.assertTrue(out['id'])
        code2, out2 = self.req('/api/runner/message', {'text': 'a' * 4000})
        self.assertEqual(code2, 200); self.assertNotEqual(out['id'], out2['id'])
        inbox = [json.loads(l) for l in (self.rt / 'inbox.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([m['text'] for m in inbox][0], 'hello\nworld'); self.assertIn('ts', inbox[0])
        chat = self.get('/api/runner/chat')['messages']
        self.assertEqual([c['role'] for c in chat], ['user', 'user']); self.assertEqual(set(chat[0]), {'role', 'text', 'ts'})

    def test_inbox_delivery_once(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/axonloop/core'))
        import runnerchat
        a = runnerchat.add_message(self.rt, 'first'); runnerchat.add_message(self.rt, 'second')
        self.assertEqual(len(runnerchat.pending(self.rt)), 2)
        self.assertIn('Messages from the owner (answer them in your reply)', runnerchat.prompt_block(runnerchat.pending(self.rt)))
        runnerchat.mark_delivered(self.rt, [a['id']])
        self.assertEqual([m['text'] for m in runnerchat.pending(self.rt)], ['second'])
        log = self.rt / 'l.log'
        log.write_text(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'done it'}]}}) + '\n', encoding='utf-8')
        runnerchat.add_agent_reply(self.rt, log, 1, 0)
        self.assertEqual(runnerchat.chat(self.rt)[-1]['role'], 'agent'); self.assertEqual(runnerchat.chat(self.rt)[-1]['text'], 'done it')

    def test_mcp_status(self):
        mcp = self.root / '.mcp.json'; mcp.unlink(missing_ok=True)
        self.assertEqual(self.get('/api/mcp/status')['servers'][0]['status'], 'unknown')
        mcp.write_text(json.dumps({'mcpServers': {'other': {'command': 'x'}}}))
        self.assertEqual(self.get('/api/mcp/status')['servers'][0]['status'], 'disconnected')
        mcp.write_text(json.dumps({'mcpServers': {'axonloop': {'command': 'no-such-binary-xyz'}}}))
        self.assertEqual(self.get('/api/mcp/status')['servers'][0]['status'], 'disconnected')
        mcp.write_text(json.dumps({'mcpServers': {'axonloop': {'command': sys.executable}}}))
        s = self.get('/api/mcp/status')['servers'][0]
        self.assertEqual((s['name'], s['status']), ('axonloop', 'connected'))

    def test_update_info_shape(self):
        u = self.get('/api/update')
        self.assertEqual(set(u), {'available', 'current', 'latest'}); self.assertIsInstance(u['available'], bool)

    def test_settings_validation(self):
        d = self.get('/api/settings')
        self.assertEqual(set(d), {'remote_control', 'auto_update', 'runner_runtime', 'runner_model', 'runner_effort', 'concurrency'})
        self.assertEqual(d['runner_model'], 'haiku')
        for bad in ({'nope': 1}, {'remote_control': 'yes'}, {'auto_update': 1}, {'runner_runtime': 'gpt'}, {'runner_model': 'gpt-9'}, {'concurrency': 0},
                    {'concurrency': 6}, {'concurrency': True}, {'concurrency': '2'}, {'concurrency': 2, 'extra': 1}):
            self.assertEqual(self.req('/api/settings', bad)[0], 400, bad)
        code, out = self.req('/api/settings', {'remote_control': True, 'runner_runtime': 'codex', 'concurrency': 5})
        self.assertEqual(code, 200); self.assertEqual((out['remote_control'], out['runner_runtime'], out['concurrency']), (True, 'codex', 5))
        self.assertEqual(self.get('/api/settings')['concurrency'], 5)
        self.assertTrue((self.root / '.axonloop/settings.json').is_file())


if __name__ == '__main__':
    unittest.main()
