"""R-11 hook latency, stage 2: the per-tool-call hook has a minimal entry, never exits with code 2, and the profiles do not spawn it needlessly."""
import builtins, json, os, subprocess, sys, tempfile, unittest
from unittest import mock

import support
from axonloop import hookfast

class HookFast(unittest.TestCase):
    def run_entry(self, entry):
        """Run `hook lifecycle` through an entry file in a folder that is not an AxonLoop project; report what got imported."""
        folder = tempfile.mkdtemp(prefix='axonloop-tests-hook-')
        code = ("import json, runpy, sys\n"
                f"sys.argv = [{str(entry)!r}, 'hook', 'lifecycle']\ncode = 0\n"
                f"try:\n    runpy.run_path({str(entry)!r}, run_name='__main__')\nexcept SystemExit as e:\n    code = e.code\n"
                "print(json.dumps({'cli': 'axonloop.cli' in sys.modules, 'fast': 'axonloop.hookfast' in sys.modules, 'code': code or 0}))\n")
        env = {**os.environ, 'PYTHONPATH': str(support.SRC), 'CLAUDE_PROJECT_DIR': folder}
        r = subprocess.run([sys.executable, '-c', code], input='{}', capture_output=True, text=True, cwd=folder, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_dev_entry_skips_the_cli(self):
        out = self.run_entry(support.ENGINE / '__main__.py')
        self.assertTrue(out['fast'])
        self.assertFalse(out['cli'], 'the hot hook must not import axonloop.cli')
        self.assertEqual(out['code'], 0)

    def test_other_commands_still_use_the_cli(self):
        r = subprocess.run([sys.executable, str(support.ENGINE / '__main__.py'), 'version'], capture_output=True, text=True,
                           env={**os.environ, 'PYTHONPATH': str(support.SRC)}, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_crash_never_exits_with_code_2_or_fails_the_session(self):
        hook = 'axonloop.integrations.claude.hooks.lifecycle'
        with mock.patch.dict(sys.modules, {hook: None}):  # importing it raises ImportError
            self.assertEqual(hookfast.lifecycle(), 0)
        real_import = builtins.__import__
        for raised in (SystemExit(2), SystemExit(None), RuntimeError('boom'), KeyboardInterrupt()):
            def fake_import(name, *a, _raised=raised, **k):
                if name == hook:
                    raise _raised
                return real_import(name, *a, **k)
            with mock.patch.dict(sys.modules, {hook: None}, clear=False), mock.patch('builtins.__import__', fake_import):
                sys.modules.pop(hook, None)
                self.assertEqual(hookfast.lifecycle(), 0, repr(raised))

    def test_the_guard_keeps_the_full_path(self):
        launcher = (support.ENGINE / 'launcher/axonloop.py').read_text(encoding='utf-8')
        self.assertIn("['hook', 'lifecycle']", launcher)
        self.assertNotIn("'bash-guard'", launcher)  # the guard fails closed: it stays on the normal CLI path

    def test_profiles_do_not_spawn_the_hook_for_every_pre_tool_call(self):
        for name in ('standard', 'dev'):
            hooks = json.loads((support.ENGINE / f'integrations/claude/profiles/{name}.json').read_text(encoding='utf-8'))['hooks']
            lifecycle = [g for g in hooks['PreToolUse'] if any('lifecycle' in h['command'] for h in g['hooks'])]
            self.assertEqual([g.get('matcher') for g in lifecycle], ['Agent|Task'], name)  # only sub-agent spawns need it before the call
            self.assertIn('PostToolUse', hooks)  # liveness is recorded after each call


if __name__ == '__main__':
    unittest.main()
