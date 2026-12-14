"""The chat permission bridge: only AskUserQuestion is answered, answers are validated, runs are scoped, and the MCP
stdio server speaks enough MCP for claude's --permission-prompt-tool.

No Claude process is started and no network is used except a loopback MCP child test. Temp folders only.
"""
import os
from unittest import mock
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from axonloop.dashboard import chatbridge  # noqa: E402
from axonloop.dashboard import workspace  # noqa: E402

QUESTIONS = {'questions': [{'question': 'Which colour?', 'header': 'Colour', 'multiSelect': False,
                            'options': [{'label': 'Red', 'description': 'warm'}, {'label': 'Blue', 'description': 'cool'}]}]}


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axonloop-tests-bridge-'))
        self.old_url = chatbridge.HUB_URL
        self.old_home = os.environ.get('AXONLOOP_HOME')
        os.environ['AXONLOOP_HOME'] = str(self.tmp / 'home')
        chatbridge.HUB_URL = 'http://127.0.0.1:9'  # any non-empty value turns the bridge on; nothing is contacted

    def tearDown(self):
        chatbridge.HUB_URL = self.old_url
        if self.old_home is None:
            os.environ.pop('AXONLOOP_HOME', None)
        else:
            os.environ['AXONLOOP_HOME'] = self.old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_hub_url_means_no_bridge(self):
        chatbridge.HUB_URL = None
        self.assertEqual(chatbridge.start_run('t1', self.tmp), (None, None))

    def test_config_is_written_and_removed(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        self.assertTrue(cfg.is_file())
        data = json.loads(cfg.read_text(encoding='utf8'))
        self.assertEqual(data['mcpServers']['fl_bridge']['env']['FL_BRIDGE_RUN'], run)
        chatbridge.end_run(run, cfg)
        self.assertFalse(cfg.exists())

    def test_unknown_run_is_refused(self):
        with self.assertRaises(PermissionError):
            chatbridge.ask('no-such-run', 'AskUserQuestion', QUESTIONS)

    def test_other_tools_are_allowed_with_full_rights_and_denied_in_safe_mode(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        try:
            decision = chatbridge.ask(run, 'Bash', {'command': 'echo x'})
            self.assertEqual(decision['behavior'], 'allow')  # the GUI has full rights by default
            self.assertEqual(chatbridge.pending('t1'), [])
            with mock.patch.dict(os.environ, {'AXONLOOP_CHAT_SAFE': '1'}):
                self.assertEqual(chatbridge.ask(run, 'Bash', {'command': 'rm -rf x'})['behavior'], 'deny')
        finally:
            chatbridge.end_run(run, cfg)

    def test_question_round_trip_returns_answers(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        result = {}
        worker = threading.Thread(target=lambda: result.update(d=chatbridge.ask(run, 'AskUserQuestion', QUESTIONS)))
        worker.start()
        try:
            qid = None
            for _ in range(200):
                waiting = chatbridge.pending('t1')
                if waiting:
                    qid = waiting[0]['qid']
                    break
                time.sleep(0.01)
            self.assertIsNotNone(qid)
            self.assertEqual(chatbridge.answer(qid, {'Which colour?': 'Blue'}), {'ok': True})
            worker.join(5)
            self.assertEqual(result['d']['behavior'], 'allow')
            self.assertEqual(result['d']['updatedInput']['answers'], {'Which colour?': 'Blue'})
            self.assertEqual(chatbridge.pending('t1'), [])
        finally:
            chatbridge.end_run(run, cfg)
            worker.join(5)

    def test_answers_must_cover_every_question(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        worker = threading.Thread(target=lambda: chatbridge.ask(run, 'AskUserQuestion', QUESTIONS))
        worker.start()
        try:
            for _ in range(200):
                if chatbridge.pending('t1'):
                    break
                time.sleep(0.01)
            qid = chatbridge.pending('t1')[0]['qid']
            with self.assertRaises(ValueError):
                chatbridge.answer(qid, {})
            with self.assertRaises(ValueError):
                chatbridge.answer(qid, {'Which colour?': '   '})
            with self.assertRaises(ValueError):
                chatbridge.answer(qid, 'not an object')
            with self.assertRaises(LookupError):
                chatbridge.answer('no-such-question', {'Which colour?': 'Red'})
            chatbridge.answer(qid, {'Which colour?': 'Red'})
            worker.join(5)
        finally:
            chatbridge.end_run(run, cfg)
            worker.join(5)

    def test_ending_a_run_denies_its_open_question(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        result = {}
        worker = threading.Thread(target=lambda: result.update(d=chatbridge.ask(run, 'AskUserQuestion', QUESTIONS)))
        worker.start()
        for _ in range(200):
            if chatbridge.pending('t1'):
                break
            time.sleep(0.01)
        chatbridge.end_run(run, cfg)
        worker.join(5)
        self.assertEqual(result['d']['behavior'], 'deny')

    def test_malformed_questions_are_denied(self):
        run, cfg = chatbridge.start_run('t1', self.tmp / 'home')
        try:
            bad = {'questions': [{'question': 'Only one option?', 'options': [{'label': 'Yes'}]}]}
            self.assertEqual(chatbridge.ask(run, 'AskUserQuestion', bad)['behavior'], 'deny')
            self.assertEqual(chatbridge.ask(run, 'AskUserQuestion', {'questions': []})['behavior'], 'deny')
        finally:
            chatbridge.end_run(run, cfg)

    def test_mcp_server_handshake_and_deny_without_hub(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        env.pop('FL_BRIDGE_URL', None)
        msgs = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26'}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
             'params': {'name': 'ask', 'arguments': {'tool_name': 'AskUserQuestion', 'input': QUESTIONS}}},
        ]
        out = subprocess.run([sys.executable, '-m', 'axonloop.dashboard.chatbridge'],
                             input='\n'.join(json.dumps(m) for m in msgs) + '\n', capture_output=True, text=True,
                             env=env, timeout=60)
        replies = [json.loads(line) for line in out.stdout.splitlines() if line.strip()]
        self.assertEqual([r['id'] for r in replies], [1, 2, 3])
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-03-26')
        self.assertEqual(replies[1]['result']['tools'][0]['name'], 'ask')
        decision = json.loads(replies[2]['result']['content'][0]['text'])
        self.assertEqual(decision['behavior'], 'deny')


class BridgeOverHttpTest(unittest.TestCase):
    """The real path without Claude: MCP child process -> loopback HTTP to the hub -> answer endpoint -> MCP reply."""

    def setUp(self):
        import urllib.request
        from axonloop.dashboard import hub
        self.tmp = Path(tempfile.mkdtemp(prefix='axonloop-tests-bridge-http-'))
        self.old_home = os.environ.get('AXONLOOP_HOME')
        os.environ['AXONLOOP_HOME'] = str(self.tmp / 'home')
        self.srv = hub.Hub(('127.0.0.1', 0), hub.Handler)
        self.srv.current = self.tmp
        self.old_url = chatbridge.HUB_URL
        chatbridge.HUB_URL = 'http://127.0.0.1:%d' % self.srv.server_port
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.urlreq = urllib.request

    def tearDown(self):
        chatbridge.HUB_URL = self.old_url
        self.srv.shutdown()
        self.srv.server_close()
        if self.old_home is None:
            os.environ.pop('AXONLOOP_HOME', None)
        else:
            os.environ['AXONLOOP_HOME'] = self.old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _post(self, path, body):
        req = self.urlreq.Request(chatbridge.HUB_URL + path, data=json.dumps(body).encode('utf8'), method='POST',
                                  headers={'Content-Type': 'application/json', 'x-workspace-token': workspace.TOKEN})
        opener = self.urlreq.build_opener(self.urlreq.ProxyHandler({}))
        with opener.open(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode('utf8'))

    def test_question_answered_over_http_reaches_mcp_client(self):
        run, cfg = chatbridge.start_run('t-http', self.tmp / 'home')
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), FL_BRIDGE_URL=chatbridge.HUB_URL, FL_BRIDGE_RUN=run)
        child = subprocess.Popen([sys.executable, '-m', 'axonloop.dashboard.chatbridge'], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True, env=env)
        try:
            call = {'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call',
                    'params': {'name': 'ask', 'arguments': {'tool_name': 'AskUserQuestion', 'input': QUESTIONS,
                                                            'tool_use_id': 'tu1'}}}
            child.stdin.write(json.dumps(call) + '\n')
            child.stdin.flush()
            qid = None
            for _ in range(500):
                waiting = chatbridge.pending('t-http')
                if waiting:
                    qid = waiting[0]['qid']
                    break
                time.sleep(0.02)
            self.assertIsNotNone(qid, 'the question never reached the hub')
            status, body = self._post('/hub/new/api/question/answer', {'qid': qid, 'answers': {'Which colour?': 'Red'}})
            self.assertEqual((status, body), (200, {'ok': True}))
            reply = json.loads(child.stdout.readline())
            self.assertEqual(reply['id'], 7)
            decision = json.loads(reply['result']['content'][0]['text'])
            self.assertEqual(decision['behavior'], 'allow')
            self.assertEqual(decision['updatedInput']['answers'], {'Which colour?': 'Red'})
        finally:
            child.stdin.close()
            child.wait(timeout=20)
            child.stdout.close()
            chatbridge.end_run(run, cfg)

    def test_unauthenticated_answer_is_refused(self):
        req = self.urlreq.Request(chatbridge.HUB_URL + '/hub/new/api/question/answer',
                                  data=b'{"qid":"x","answers":{}}', method='POST',
                                  headers={'Content-Type': 'application/json'})
        opener = self.urlreq.build_opener(self.urlreq.ProxyHandler({}))
        with self.assertRaises(Exception) as ctx:
            opener.open(req, timeout=10)
        self.assertIn('403', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
