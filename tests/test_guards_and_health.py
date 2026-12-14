"""v0.3 behaviour: duplicate guard, review-backlog gate, health views, doctor, shell guard, registry, agent CLI."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
ROOT = support.REPO
from axonloop.integrations.claude.hooks import bash_guard


def task(i, title=None, deps=(), files=None):
    return {'id': f'FL-{i:03d}', 'title': title or f'Task number {i}', 'acceptance': ['works'],
            'files': files or [f'src/f{i}.py'], 'deps': list(deps)}


class V03(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='axonloop-tests-'); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        self.env = support.proj_env(support.new_home(Path(self.tmp.name) / 'home'))
        self.sh('.axonloop/scripts/install.py', str(self.root), '--apply', '--standard', cwd=ROOT)

    def tearDown(self): self.tmp.cleanup()

    def sh(self, script, *args, cwd=None, ok=True):
        if cwd == ROOT:  # 0.5: install.py from the source; 0.6: `python -m axonloop install`
            r = support.dev(*support.translate(script), *args, env=support.dev_env(AXONLOOP_HOME=self.env['AXONLOOP_HOME']), check=False)
            self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr); return r.stdout + r.stderr
        cwd = cwd or self.root
        r = subprocess.run([sys.executable, str(cwd / '.axonloop/axonloop.py'), *support.translate(script), *args], cwd=cwd, capture_output=True, text=True, timeout=30, env=self.env)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr); return r.stdout + r.stderr

    def p(self, *args, ok=True): return self.sh('.axonloop/scripts/project.py', *args, ok=ok)

    def importing(self, tasks, ok=True):
        f = self.root / 'tasks.json'; f.write_text(json.dumps(tasks)); return self.p('import', str(f), ok=ok)

    def answer(self, *args): return json.loads(self.sh('.axonloop/scripts/answer.py', *args))

    def test_duplicate_titles_rejected_unless_explicit(self):
        self.importing([task(1, 'Add login page')])
        out = self.importing([task(2, 'add  LOGIN page!')], ok=False)
        self.assertIn('duplicates FL-001', out)
        self.importing([{**task(3, 'Add login page'), 'allow_duplicate': True}])
        self.assertEqual(self.answer('health')['duplicates'], [['FL-001', 'FL-003']])

    def test_health_search_and_critical_path(self):
        self.importing([task(1, 'Schema'), task(2, 'API', deps=['FL-001']), task(3, 'UI', deps=['FL-002']), task(4, 'Docs')])
        h = self.answer('health')
        self.assertEqual(h['critical_path'], ['FL-001', 'FL-002', 'FL-003'])
        self.assertEqual(h['bottlenecks'][0]['id'], 'FL-001')
        self.assertEqual([x['id'] for x in self.answer('search', 'api')], ['FL-002'])

    def test_review_backlog_blocks_new_claims(self):
        envf = self.root / '.axonloop/config/environment.json'
        cfg = json.loads(envf.read_text()); cfg['health']['max_review_backlog'] = 0; cfg['health']['enforce_review_limit'] = True; envf.write_text(json.dumps(cfg))
        self.importing([task(1), task(2)])
        lease = json.loads(self.p('claim', 'FL-001', 'agent-a'))['lease']
        self.p('submit', 'FL-001', lease, 'ran tests')
        self.assertIn('Review backlog', self.p('claim', 'FL-002', 'agent-b', ok=False))
        t = json.loads(self.p('show', 'FL-001'))
        self.assertTrue(t['created'] and t['started_at'] and t['submitted_at'])

    def test_doctor_flags_common_setup_mistakes(self):
        (self.root / 'bool').write_text('')
        (self.root / 'AGENTS.md').write_text('Owner rule 2026-12-04: use C:\\Users\\someone\\.ssh\\key\n' + 'x' * 20000)
        st = self.root / '.claude/settings.json'; s = json.loads(st.read_text())
        s['permissions']['allow'].append('Bash(*)'); s['hooks']['Bogus'] = []; st.write_text(json.dumps(s))
        (self.root / '.claude/agents/critic-security.md').write_text('---\nname: critic-security\ndescription: "x"\nmodel: sonnet\ntools: Read, Edit\n---\n')
        checks = {p['check'] for p in json.loads(self.sh('.axonloop/scripts/doctor.py'))['problems']}
        for c in ('root-clutter', 'instruction-size', 'instruction-drift', 'portability', 'permissions', 'hooks', 'agent-tools'):
            self.assertIn(c, checks)

    def test_bash_guard(self):
        self.assertTrue(bash_guard.check('echo step -> ExecPlan'))
        self.assertTrue(bash_guard.check('cd C:' + chr(92) + 'Users' + chr(92) + 'me'))
        self.assertFalse(bash_guard.check('echo "x -> bool" > out.txt 2>/dev/null'))
        r = subprocess.run([sys.executable, str(support.ENGINE / 'integrations/claude/hooks/bash_guard.py')],
                           input=json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'echo a > journal'}}), capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)['hookSpecificOutput']['permissionDecision'], 'ask')

    def test_agent_cli_and_registry(self):
        self.sh('.axonloop/scripts/agents.py', 'start', '--runtime', 'codex', '--session', 's1', '--agent', 'a1', '--type', 'backend-engineer')
        a = self.answer('agents')
        self.assertEqual((a[0]['session_id'], a[0]['status']), ('codex:s1', 'running'))
        self.sh('.axonloop/scripts/agents.py', 'start', '--runtime', 'codex', '--session', 'bad id', '--agent', 'a', ok=False)
        old_home = os.environ.get('AXONLOOP_HOME')
        os.environ['AXONLOOP_HOME'] = self.env['AXONLOOP_HOME']
        try:
            import importlib; from axonloop.core import registry; importlib.reload(registry)
            registry.register(self.root, 'demo', 'http://127.0.0.1:9')
            self.assertEqual([p['name'] for p in registry.projects(self.root)], ['demo'])
        finally:  # later tests (hub, engines) read AXONLOOP_HOME
            if old_home is None:
                os.environ.pop('AXONLOOP_HOME', None)
            else:
                os.environ['AXONLOOP_HOME'] = old_home


if __name__ == '__main__':
    unittest.main()
