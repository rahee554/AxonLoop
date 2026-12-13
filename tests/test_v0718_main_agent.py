"""0.7.18 main agent: runner model and effort (defaults haiku + low) reach the claude command and the settings API."""
import json, shutil, tempfile, unittest
from pathlib import Path
from support import ENGINE

import sys
sys.path[:0] = [str(ENGINE / 'core')]
import runnersession as rs


class MainAgent(unittest.TestCase):
    def test_defaults_are_haiku_and_low(self):
        d = Path(tempfile.mkdtemp(prefix='fl-main-'))
        try:
            self.assertEqual(rs.read_model(d), 'haiku')
            self.assertEqual(rs.read_effort(d), 'low')
            (d / 'settings.json').write_text(json.dumps({'runner_model': 'bogus', 'runner_effort': 'max'}), encoding='utf-8')
            self.assertEqual(rs.read_model(d), 'haiku')
            self.assertEqual(rs.read_effort(d), 'low')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_command_carries_model_and_effort(self):
        cmd = rs.build_command('claude', 'haiku', None, False, 'low')
        self.assertEqual(cmd[cmd.index('--model') + 1], 'haiku')
        self.assertEqual(cmd[cmd.index('--effort') + 1], 'low')
        self.assertNotIn('--effort', rs.build_command('claude', 'sonnet', None, False, 'bogus'))

    def test_settings_api_accepts_effort(self):
        sys.path[:0] = [str(ENGINE / 'dashboard')]
        import api070
        d = Path(tempfile.mkdtemp(prefix='fl-main-set-'))
        try:
            self.assertEqual(api070.write_settings(d, {'runner_effort': 'medium'})['runner_effort'], 'medium')
            with self.assertRaises(ValueError):
                api070.write_settings(d, {'runner_effort': 'max'})
            self.assertEqual(api070.read_settings(d)['runner_model'], 'haiku')
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
