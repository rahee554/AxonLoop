"""Runner session: stream-json parsing, stdin message format, model setting. No claude process is started."""
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'axonloop' / 'core'))
import runnerchat, runnersession as rs

INIT = '{"type":"system","subtype":"init","session_id":"abc-123","model":"claude-haiku"}'
TEXT = '{"type":"assistant","message":{"content":[{"type":"text","text":" Starting work. "}]}}'
TOOL = '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Bash","input":{"command":"python .axonloop/fl.py answer next"}}]}}'
SUB = '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Agent","input":{"description":"T-1 add login","prompt":"..."}}]}}'
NESTED = '{"type":"assistant","parent_tool_use_id":"x","message":{"content":[{"type":"text","text":"inner"}]}}'
RESULT = '{"type":"result","subtype":"success","is_error":false,"result":"done"}'


class ParseTests(unittest.TestCase):
    def recs(self, line):
        return rs.parse_line(line, 5.0)[1]

    def test_mapping(self):
        self.assertEqual(self.recs(INIT)[0]['role'], 'system')
        self.assertEqual(self.recs(TEXT), [{'role': 'agent', 'text': 'Starting work.', 'ts': 5.0}])
        t = self.recs(TOOL)[0]
        self.assertEqual((t['role'], t['tool'], t['text']), ('tool', 'Bash', 'python .axonloop/fl.py answer next'))
        s = self.recs(SUB)[0]
        self.assertEqual((s['role'], s['text']), ('subagent', 'T-1 add login'))
        self.assertEqual(self.recs(RESULT)[0]['role'], 'system')
        self.assertEqual(self.recs(NESTED), [])
        self.assertEqual(rs.parse_line('not json')[1], [])

    def test_session_id_and_chat(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for l in (INIT, TEXT, TOOL):
                for r in self.recs(l):
                    runnerchat._append(d / 'transcript.jsonl', r)
            runnerchat.add_message(d, 'hello')
            msgs = rs.transcript_chat(d, 300)
            self.assertEqual(sorted(m['role'] for m in msgs), ['agent', 'system', 'tool', 'user'])
            self.assertEqual(len(rs.transcript_chat(d, 2)), 2)
            rs.write_session(d, session_id='abc-123', pid=None, model='haiku')
            self.assertEqual(rs.read_session(d)['session_id'], 'abc-123')
            self.assertEqual(rs.info(d, lambda p: True)['alive'], False)


class StdinTests(unittest.TestCase):
    def test_user_event(self):
        line = rs.user_event('hi "there"\nnext')
        self.assertTrue(line.endswith('\n')); self.assertEqual(line.count('\n'), 1)
        self.assertEqual(json.loads(line), {'type': 'user', 'message': {'role': 'user', 'content': 'hi "there"\nnext'}})

    def test_command(self):
        c = rs.build_command('claude', 'sonnet', 'sid-1')
        self.assertEqual(c[:8], ['claude', '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--setting-sources'])
        self.assertIn('project,local', c)
        self.assertEqual(c[c.index('--model') + 1], 'sonnet'); self.assertEqual(c[c.index('--resume') + 1], 'sid-1')
        self.assertNotIn('--resume', rs.build_command('claude'))


class ModelTests(unittest.TestCase):
    def test_validate_and_read(self):
        self.assertTrue(all(rs.validate_model(m) for m in ('haiku', 'sonnet', 'opus')))
        self.assertFalse(any(rs.validate_model(m) for m in ('gpt', '', None, 'Haiku')))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(rs.read_model(d), 'haiku')
            (Path(d) / 'settings.json').write_text('{"runner_model":"opus"}'); self.assertEqual(rs.read_model(d), 'opus')
            (Path(d) / 'settings.json').write_text('{"runner_model":"bogus"}'); self.assertEqual(rs.read_model(d), 'haiku')


if __name__ == '__main__':
    unittest.main()
