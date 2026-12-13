"""0.7.20: failed reviews send work back, setup steps can be skipped, install keeps the project's own agents and starts in full autonomy."""
import json, shutil, tempfile, unittest
from pathlib import Path
from support import install, fl, proj_env

PROFILE = {'name': 'P', 'scope': 'A project used to test the review and setup behaviour of AxonLoop in a temporary folder.', 'stack': ['python'],
           'acceptance': ['works'], 'test_strategy': 'unittest'}


def gate_env():
    e = proj_env(); e.pop('AXONLOOP_SETUP_GATE', None); return e


class V0720(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='fl-v0720-'))
        (cls.root / '.claude/agents').mkdir(parents=True)
        cls.mine = '---\nname: coordinator\ndescription: my own coordinator\n---\nMine.\n'
        (cls.root / '.claude/agents/coordinator.md').write_text(cls.mine, encoding='utf-8')
        install(cls.root, standard=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_existing_agent_is_kept_and_ours_staged(self):
        self.assertEqual((self.root / '.claude/agents/coordinator.md').read_text(encoding='utf-8'), self.mine)
        self.assertTrue((self.root / '.axonloop/merge/.claude/agents/coordinator.md').is_file())

    def test_install_starts_in_full_autonomy(self):
        env = json.loads((self.root / '.axonloop/config/environment.json').read_text(encoding='utf-8'))
        self.assertEqual(env['mode'], 'autonomous')
        self.assertTrue(env['runner']['bypass_permissions'])
        perms = json.loads((self.root / '.claude/settings.json').read_text(encoding='utf-8'))['permissions']
        self.assertEqual(perms['defaultMode'], 'bypassPermissions')
        self.assertIn('AskUserQuestion', perms['deny'])

    def test_mode_roundtrip_through_configure(self):
        r = fl(self.root, 'configure', '--mode', 'standard', '--bypass', 'off', '--apply')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.root / '.claude/settings.json').read_text(encoding='utf-8'))['permissions']['defaultMode'], 'default')
        r = fl(self.root, 'configure', '--full', '--apply')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.root / '.claude/settings.json').read_text(encoding='utf-8'))['permissions']['defaultMode'], 'bypassPermissions')

    def test_failed_review_goes_back_then_blocks(self):
        tasks = self.root / 'tasks.json'
        tasks.write_text(json.dumps([{'id': 'R1', 'title': 'Review loop', 'why': 'x', 'acceptance': ['works'], 'files': ['r.txt'], 'model': 'sonnet'}]), encoding='utf-8')
        self.assertEqual(fl(self.root, 'project', 'import', str(tasks)).returncode, 0)
        status = ''
        for i in range(3):
            lease = json.loads(fl(self.root, 'project', 'claim', 'R1', 'worker').stdout)['lease']
            self.assertEqual(fl(self.root, 'project', 'submit', 'R1', lease, 'did it').returncode, 0)
            r = fl(self.root, 'project', 'review', 'R1', 'critic', 'fail', 'wrong at r.txt:1')
            self.assertEqual(r.returncode, 0, r.stderr)
            status = json.loads(fl(self.root, 'project', 'show', 'R1').stdout)['status']
            self.assertEqual(status, 'blocked' if i == 2 else 'planned')
        blk = json.loads(fl(self.root, 'project', 'show', 'R1').stdout)['blockers'][-1]
        self.assertEqual(blk['kind'], 'owner-decision')

    def test_skip_step_needs_reason_and_only_optional_steps(self):
        r = fl(self.root, 'project-setup', 'skip', 'plan', 'not needed for this project at all really', env=gate_env())
        self.assertNotEqual(r.returncode, 0)
        r = fl(self.root, 'project-setup', 'skip', 'research', 'short', env=gate_env())
        self.assertNotEqual(r.returncode, 0)
        r = fl(self.root, 'project-setup', 'skip', 'research', 'static site with no framework or dependencies to research', env=gate_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        st = json.loads(fl(self.root, 'project-setup', 'status', env=gate_env()).stdout)
        self.assertTrue(next(s for s in st['steps'] if s['step'] == 'research').get('skipped'))

    def test_fileops_stays_inside_project(self):
        r = fl(self.root, 'fileops', 'write', 'notes/a.txt', stdin='hello')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.root / 'notes/a.txt').read_text(encoding='utf-8'), 'hello')
        r = fl(self.root, 'fileops', 'replace', 'notes/a.txt', 'hello', 'bye')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.root / 'notes/a.txt').read_text(encoding='utf-8'), 'bye')
        self.assertNotEqual(fl(self.root, 'fileops', 'write', '../outside.txt', stdin='x').returncode, 0)
        self.assertNotEqual(fl(self.root, 'fileops', 'write', '.git/config', stdin='x').returncode, 0)

    def test_project_commands_outside_a_project_explain_instead_of_crashing(self):
        from support import dev
        d = Path(tempfile.mkdtemp(prefix='fl-noproj-'))
        try:
            r = dev('maintenance', cwd=d, check=False)
            self.assertEqual(r.returncode, 2)
            self.assertIn('Not inside an AxonLoop project', r.stderr)
            self.assertNotIn('Traceback', r.stderr)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_mode_and_recommend_commands(self):
        r = fl(self.root, 'mode', 'autonomous')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)['settings_default_mode'], 'bypassPermissions')
        r = fl(self.root, 'recommend', '--apply')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('recommendations', json.loads(r.stdout))

    def test_dependents_of_a_task_in_review_may_start(self):
        tasks = self.root / 'tasks2.json'
        tasks.write_text(json.dumps([{'id': 'D1', 'title': 'first', 'why': 'x', 'acceptance': ['a'], 'files': ['d1.txt'], 'model': 'sonnet'},
                                     {'id': 'D2', 'title': 'second', 'why': 'x', 'acceptance': ['a'], 'files': ['d2.txt'], 'model': 'sonnet', 'deps': ['D1']}]), encoding='utf-8')
        self.assertEqual(fl(self.root, 'project', 'import', str(tasks)).returncode, 0)
        lease = json.loads(fl(self.root, 'project', 'claim', 'D1', 'w').stdout)['lease']
        self.assertEqual(fl(self.root, 'project', 'submit', 'D1', lease, 'built it').returncode, 0)
        r = fl(self.root, 'project', 'claim', 'D2', 'w2')
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == '__main__':
    unittest.main()
