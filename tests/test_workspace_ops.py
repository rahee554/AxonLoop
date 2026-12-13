"""Workspace operations: rename alias, trash delete, runner/settings validation, Bash process matching.

Temp folders only (AXONLOOP_CLAUDE_DIR, AXONLOOP_HOME); no real process is listed, spawned or killed.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'src' / 'axonloop' / 'dashboard'))
import workspace  # noqa: E402
import workspace_ops  # noqa: E402
sys.path.insert(0, str(ROOT / 'tests'))
from test_workspace import FakeHandler, jl  # noqa: E402

SID = '11111111-2222-3333-4444-555555555555'
AID = 'aaaaaaa1'
PID = 'fl:c:/work/demo-app'


class OpsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axonloop-tests-wsops-'))
        self.saved = {k: os.environ.get(k) for k in ('AXONLOOP_CLAUDE_DIR', 'AXONLOOP_HOME')}
        os.environ['AXONLOOP_CLAUDE_DIR'] = str(self.tmp / 'claude')
        os.environ['AXONLOOP_HOME'] = str(self.tmp / 'home')
        workspace._cache.update(at=0.0, value=None)
        workspace._info.clear()
        workspace._registry.clear()
        self.real_fl = workspace.AXONLOOP_PROJECTS
        self.proj_root = self.tmp / 'proj'
        self.proj_root.mkdir()
        workspace.AXONLOOP_PROJECTS = lambda: [{'id': PID, 'name': 'demo-app', 'path': str(self.proj_root),
                                                 'source': 'axonloop', 'version': '0.7.19', 'online': False}]
        self.folder = self.tmp / 'claude' / 'projects' / 'C--Work-demo-app'
        self.folder.mkdir(parents=True)
        self.sess = self.folder / f'{SID}.jsonl'
        self.sess.write_text(jl(
            {'type': 'user', 'cwd': 'C:\\Work\\demo-app', 'message': {'content': 'Build the login page'}},
            {'type': 'assistant', 'timestamp': '2026-12-10T10:00:00Z', 'message': {'content': [
                {'type': 'tool_use', 'id': 't1', 'name': 'Bash', 'input': {'command': 'npm run dev --port 4321 password=hunter2'}}]}},
            {'type': 'ai-title', 'aiTitle': 'Login page build'},
        ), encoding='utf8')
        sub = self.folder / SID / 'subagents'
        sub.mkdir(parents=True)
        self.sub = sub / f'agent-{AID}.jsonl'
        self.sub.write_text(jl({'type': 'user', 'isSidechain': True, 'message': {'content': 'live'}}), encoding='utf8')
        (sub / f'agent-{AID}.meta.json').write_text(json.dumps({'agentType': 'Explore'}), encoding='utf8')
        self.age(self.sess)
        self.tid = workspace.transcript_id(self.sess)
        self.sub_tid = workspace.transcript_id(self.sub)

    def tearDown(self):
        workspace.AXONLOOP_PROJECTS = self.real_fl
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        workspace_ops._overview.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def age(self, path, seconds=3600):
        t = time.time() - seconds
        os.utime(path, (t, t))

    def post(self, name, body, token=True):
        h = FakeHandler('/hub/workspace/api/' + name, 'POST', workspace.TOKEN if token else None, body)
        workspace._api(h, 'POST', name, {})
        return h

    def get(self, name, query=None):
        h = FakeHandler('/hub/workspace/api/' + name, 'GET', workspace.TOKEN)
        workspace._api(h, 'GET', name, query or {})
        return h

    def session_item(self):
        value, _ = workspace.scan(time.time())
        return value['items'][0]['sessions'][0]

    # rename
    def test_rename_applies_alias_and_leaves_transcript_untouched(self):
        before = self.sess.read_bytes()
        h = self.post('transcript/rename', {'id': self.tid, 'title': '  My   login work  '})
        self.assertEqual(h.status, 200)
        item = self.session_item()
        self.assertEqual(item['title'], 'My   login work')
        self.assertEqual(item['claudeTitle'], 'Login page build')
        self.assertEqual(self.sess.read_bytes(), before)
        self.assertTrue((self.tmp / 'home' / 'workspace-names.json').is_file())
        self.post('transcript/rename', {'id': self.tid, 'title': ''})
        self.assertEqual(self.session_item()['title'], 'Login page build')

    def test_rename_limits_and_rejects_subagent(self):
        self.post('transcript/rename', {'id': self.tid, 'title': 'x' * 500})
        self.assertEqual(len(self.session_item()['title']), 120)
        self.assertEqual(self.post('transcript/rename', {'id': self.sub_tid, 'title': 'n'}).status, 400)
        self.assertEqual(self.post('transcript/rename', {'id': 'f' * 24, 'title': 'n'}).status, 404)
        self.assertEqual(self.post('transcript/rename', {'id': 'bad', 'title': 'n'}).status, 400)
        self.assertEqual(self.post('transcript/rename', {'id': self.tid, 'title': 'n'}, token=False).status, 403)

    # delete
    def test_delete_moves_to_trash(self):
        workspace.scan(time.time())
        h = self.post('transcript/delete', {'id': self.tid, 'confirm': True})
        self.assertEqual(h.status, 200, h.json)
        self.assertFalse(self.sess.exists())
        self.assertFalse((self.folder / SID).exists())
        trash = list((self.tmp / 'home' / 'workspace-trash').iterdir())
        self.assertEqual(len(trash), 1)
        self.assertTrue((trash[0] / f'{SID}.jsonl').is_file())
        self.assertTrue((trash[0] / SID / 'subagents' / f'agent-{AID}.jsonl').is_file())
        self.assertNotIn(self.tid, workspace._registry)

    def test_delete_refusals(self):
        workspace.scan(time.time())
        self.assertEqual(self.post('transcript/delete', {'id': self.tid}).status, 400)
        self.assertEqual(self.post('transcript/delete', {'id': self.tid, 'confirm': 'yes'}).status, 400)
        self.assertEqual(self.post('transcript/delete', {'id': self.sub_tid, 'confirm': True}).status, 400)
        self.age(self.sess, 5)
        h = self.post('transcript/delete', {'id': self.tid, 'confirm': True})
        self.assertEqual(h.status, 409)
        self.assertTrue(self.sess.exists())

    def test_delete_refused_while_chat_running(self):
        class Running:
            def poll(self):
                return None
        workspace.scan(time.time())
        workspace._chat_procs[self.tid] = Running()
        try:
            self.assertEqual(self.post('transcript/delete', {'id': self.tid, 'confirm': True}).status, 409)
        finally:
            workspace._chat_procs.pop(self.tid, None)
        self.assertTrue(self.sess.exists())

    # bash
    def test_scan_bash_items_have_index_and_no_raw(self):
        self.sess.touch()
        item = self.session_item()
        self.assertEqual([b['index'] for b in item['bash']], [0])
        self.assertNotIn('raw', item['bash'][0])
        self.assertIn('[REDACTED]', item['bash'][0]['command'])

    def test_hub_ancestors_are_never_candidates(self):
        rows = [{'ProcessId': 10, 'ParentProcessId': 1, 'Name': 'cmd.exe', 'CommandLine': 'cmd /c npm run dev'},
                {'ProcessId': 20, 'ParentProcessId': 10, 'Name': 'python.exe', 'CommandLine': 'python -m axonloop hub'},
                {'ProcessId': 30, 'ParentProcessId': 1, 'Name': 'node.exe', 'CommandLine': 'npm run dev'}]
        anc = workspace_ops._ancestors(rows, 20)
        self.assertEqual(anc, {20, 10, 1})
        got = workspace_ops.match_processes(rows, 'npm run dev', exclude=anc)
        self.assertEqual([c['pid'] for c in got], [30])  # cmd.exe launcher (10) is a hub ancestor and is skipped

    def test_match_processes_pure(self):
        cmd = 'npm run dev --port 4321 password=hunter2'
        rows = [
            {'ProcessId': 100, 'ParentProcessId': 4, 'Name': 'node.exe', 'CommandLine': 'bash -c "npm run dev --port 4321 password=hunter2"', 'CreationDate': '2026-12-10T10:00:00Z'},
            {'ProcessId': 101, 'ParentProcessId': 100, 'Name': 'node.exe', 'CommandLine': 'NPM  RUN dev --port 4321 password=hunter2', 'CreationDate': '2026-12-10T10:00:05Z'},
            {'ProcessId': 102, 'ParentProcessId': 1, 'Name': 'other.exe', 'CommandLine': 'something else', 'CreationDate': None},
            {'ProcessId': 103, 'ParentProcessId': 1, 'Name': 'none.exe', 'CommandLine': None},
            {'ProcessId': 999, 'ParentProcessId': 1, 'Name': 'me.exe', 'CommandLine': cmd},
        ]
        got = workspace_ops.match_processes(rows, cmd, exclude={999})
        self.assertEqual([c['pid'] for c in got], [101, 100])
        self.assertIn('[REDACTED]', got[0]['commandLine'])
        self.assertEqual(workspace_ops.match_processes(rows, 'ab'), [])
        many = [{'ProcessId': 1000 + i, 'Name': 'x', 'CommandLine': cmd} for i in range(50)]
        self.assertEqual(len(workspace_ops.match_processes(many, cmd)), 20)

    def test_kill_refused_for_pid_not_in_candidates(self):
        self.sess.touch()
        calls = []
        real_rows, real_run = workspace_ops._process_rows, workspace_ops.subprocess.run
        workspace_ops._process_rows = lambda: [{'ProcessId': 500, 'Name': 'node.exe', 'CommandLine': 'npm run dev --port 4321 password=hunter2'}]
        workspace_ops.subprocess.run = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError('must not run'))
        try:
            workspace.scan(time.time())
            h = self.post('bash/kill', {'id': self.tid, 'index': 0, 'pid': 777})
            self.assertEqual(h.status, 409)
            h = self.get('bash/processes', {'id': [self.tid], 'index': ['0']})
            self.assertEqual(h.status, 200)
            self.assertEqual([c['pid'] for c in h.json['candidates']], [500])
            self.assertEqual(self.get('bash/processes', {'id': [self.tid], 'index': ['9']}).status, 404)
            self.assertEqual(self.post('bash/kill', {'id': self.tid, 'index': 0, 'pid': 'x'}).status, 400)
        finally:
            workspace_ops._process_rows, workspace_ops.subprocess.run = real_rows, real_run
        self.assertEqual(calls, [])

    # project: runner / settings
    def test_runner_rejects_unknown_action_and_project(self):
        self.assertEqual(self.post('project/runner', {'projectId': PID, 'action': 'restart'}).status, 400)
        self.assertEqual(self.post('project/runner', {'projectId': 'nope', 'action': 'start'}).status, 404)
        self.assertEqual(self.post('project/runner', {'projectId': PID, 'action': 'start'}).status, 409)  # no .axonloop here

    def test_settings_unsupported_without_axonloop(self):
        h = self.get('project/settings', {'projectId': [PID]})
        self.assertEqual((h.status, h.json), (200, {'supported': False}))
        h = self.post('project/settings', {'projectId': PID, 'values': {'total': 3}})
        self.assertEqual((h.status, h.json), (200, {'supported': False}))
        h = self.get('project/overview', {'projectId': [PID]})
        self.assertEqual(h.json, {'plan': {'installed': False}, 'runner': {}, 'settings': {'supported': False}})

    def test_settings_validation_with_fake_cli(self):
        fl = self.proj_root / '.axonloop'
        fl.mkdir()
        (fl / 'fl.py').write_text('print("{}")', encoding='utf8')
        ran = []
        real = workspace_ops._run_fl
        workspace_ops._run_fl = lambda root, f, args, timeout=60: ran.append(args) or (0, '{}', '')
        try:
            for bad in ({'bogus': 1}, {'mode': 'dev'}, {'total': 'x'}, {'depth': 9}, {'total': True}):
                self.assertEqual(self.post('project/settings', {'projectId': PID, 'values': bad}).status, 400, bad)
            self.assertEqual([a for a in ran if '--apply' in a], [])
            h = self.post('project/settings', {'projectId': PID, 'values': {'total': 4, 'mode': 'standard'}})
            self.assertEqual(h.status, 200, h.json)
            self.assertIn(['configure', '--total', '4', '--mode', 'standard', '--apply'], ran)
            h = self.post('project/runner', {'projectId': PID, 'action': 'stop'})
            self.assertEqual(h.json['ok'], True)
            self.assertIn(['runner', 'stop'], ran)
        finally:
            workspace_ops._run_fl = real


if __name__ == '__main__':
    unittest.main()
