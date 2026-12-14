"""v0.4 behaviour: scope-based agent install, autonomous grants, no-prompt settings, Stop continuation, migrate-import."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
ROOT = support.REPO


class V04(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='axonloop-tests-'); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        (self.root / 'Cargo.toml').write_text('[package]\nname="x"\n')
        (self.root / 'templates').mkdir()
        self.env = support.proj_env(support.new_home(Path(self.tmp.name) / 'home'))
        self.env.pop('AXONLOOP_MODE', None)
        self.install = self.sh('.axonloop/scripts/install.py', str(self.root), '--apply', '--standard', cwd=ROOT)

    def tearDown(self): self.tmp.cleanup()

    def sh(self, script, *args, cwd=None, ok=True, stdin=None):
        if cwd == ROOT:  # 0.5: install.py from the source; 0.6: `python -m axonloop install`
            r = support.dev(*support.translate(script), *args, env=support.dev_env(AXONLOOP_HOME=self.env['AXONLOOP_HOME']), check=False)
            self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr); return r.stdout + r.stderr
        cwd = cwd or self.root
        r = subprocess.run([sys.executable, str(cwd / '.axonloop/axonloop.py'), *support.translate(script), *args], cwd=cwd, capture_output=True, text=True, timeout=60, env=self.env, input=stdin)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr); return r.stdout + r.stderr

    def p(self, *args, ok=True): return self.sh('.axonloop/scripts/project.py', *args, ok=ok)

    def onboard(self):
        prof = self.root / 'profile.json'
        prof.write_text(json.dumps({'name': 'X', 'scope': 'demo', 'stack': ['Rust']})); self.p('onboard', str(prof))

    def test_installs_only_matching_agents(self):
        agents = {p.stem for p in (self.root / '.claude/agents').iterdir()}
        skills = {p.name for p in (self.root / '.claude/skills').iterdir()}
        self.assertIn('coordinator', agents); self.assertIn('performance-engineer', agents); self.assertIn('frontend-engineer', agents)
        self.assertNotIn('data-engineer', agents); self.assertNotIn('integration-engineer', agents)
        self.assertIn('rust-workflow', skills); self.assertNotIn('laravel-workflow', skills); self.assertNotIn('go-workflow', skills)
        self.assertIn('"rust"', self.install)

    def test_autonomous_requires_grants_and_never_asks(self):
        out = self.sh('.axonloop/scripts/configure.py', '--mode', 'autonomous', '--apply', ok=False)
        self.assertIn('grant', out)
        self.sh('.axonloop/scripts/autonomy.py', 'request')
        self.assertTrue((self.root / '.axonloop/project/autonomy-request.md').is_file())
        self.sh('.axonloop/scripts/autonomy.py', 'grant', 'edit', 'shell', 'agents', 'git-commit')
        self.sh('.axonloop/scripts/configure.py', '--mode', 'autonomous', '--apply')
        st = json.loads((self.root / '.claude/settings.json').read_text())
        perm = st['permissions']
        self.assertEqual(perm['ask'], []); self.assertIn('Bash', perm['allow'])
        self.assertIn('Bash(git push --force*)', perm['deny']); self.assertIn('Bash(git push *)', perm['deny'])
        self.assertNotIn('Bash(git commit *)', perm['deny'])
        self.assertEqual(st['env']['AXONLOOP_MODE'], 'autonomous')
        doc = json.loads(self.sh('.axonloop/scripts/doctor.py'))
        self.assertFalse([x for x in doc['problems'] if x['check'] == 'autonomy'], doc['problems'])
        # PermissionRequest is refused, never left waiting
        hook = '.axonloop/integrations/claude/hooks/lifecycle.py'
        out = self.sh(hook, stdin=json.dumps({'hook_event_name': 'PermissionRequest', 'session_id': 's1', 'tool_name': 'Bash'}))
        self.assertIn('"behavior": "deny"', out)
        # back to standard: blanket allows removed
        self.sh('.axonloop/scripts/configure.py', '--mode', 'standard', '--apply')
        self.assertNotIn('Bash', json.loads((self.root / '.claude/settings.json').read_text())['permissions']['allow'])

    def test_stop_continues_while_work_remains_then_lets_go(self):
        self.onboard()
        f = self.root / 't.json'
        f.write_text(json.dumps([{'id': 'FL-001', 'title': 'One', 'acceptance': ['ok'], 'files': ['a.rs'], 'deps': []}])); self.p('import', str(f))
        self.sh('.axonloop/scripts/autonomy.py', 'grant', '--all')
        self.sh('.axonloop/scripts/configure.py', '--mode', 'autonomous', '--apply')
        hook = '.axonloop/integrations/claude/hooks/lifecycle.py'
        stop = json.dumps({'hook_event_name': 'Stop', 'session_id': 's1'})
        self.assertIn('"decision": "block"', self.sh(hook, stdin=stop))
        self.assertIn('"decision": "block"', self.sh(hook, stdin=stop))
        self.assertIn('"decision": "block"', self.sh(hook, stdin=stop))
        self.assertNotIn('"decision"', self.sh(hook, stdin=stop))  # no progress after 3 pushes: allowed to stop

    def test_two_projects_never_share_a_dashboard_port(self):
        import socket, time, urllib.request
        other = Path(self.tmp.name) / 'q'; other.mkdir()
        self.sh('.axonloop/scripts/install.py', str(other), '--apply', '--standard', cwd=ROOT)
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        procs, urls = [], []
        try:
            for root in (self.root, other):
                pr = subprocess.Popen([sys.executable, '.axonloop/axonloop.py', 'dashboard', '--port', str(port), '--no-browser'], cwd=root,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
                procs.append(pr); urls.append(pr.stdout.readline().strip().split()[-1])
            self.assertNotEqual(urls[0], urls[1])
            for root, url in zip((self.root, other), urls):
                got = json.loads(urllib.request.urlopen(url + '/api/identity', timeout=5).read())['root']
                self.assertEqual(Path(got).resolve(), root.resolve())
            listed = json.loads(self.sh('.axonloop/scripts/projects.py'))
            self.assertEqual(sorted(x['url'] for x in listed if x['online']), sorted(urls))
        finally:
            for pr in procs: pr.terminate(); pr.wait(10); pr.stdout.close(); pr.stderr.close()

    def test_update_keeps_edits_and_applies_the_rest(self):
        import shutil
        info = json.loads((self.root / '.axonloop/source.json').read_text())
        self.assertEqual(Path(info['source']).resolve(), ROOT.resolve())
        self.assertIn('.axonloop/axonloop.py', json.loads((self.root / '.axonloop/installed.json').read_text())['files'])
        # a newer engine: copy of this one with a bumped version and two changed protocols, installed by its own `setup`
        src = Path(self.tmp.name) / 'newer' / 'axonloop'
        shutil.copytree(support.ENGINE, src, ignore=shutil.ignore_patterns('__pycache__'))
        (src / 'VERSION').write_text('99.0.0\n')
        for rel in ('docs/protocols/git.md', 'docs/protocols/plan.md'):
            (src / rel).write_text((src / rel).read_text(encoding='utf-8') + '\nnew upstream line\n', encoding='utf-8')
        boot = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
        subprocess.run([sys.executable, '-c', boot, str(src.parent), 'setup', '--prune'], env=self.env, check=True, capture_output=True)
        mine = self.root / '.axonloop/docs/protocols/plan.md'
        mine.write_text(mine.read_text(encoding='utf-8') + '\nproject edit\n', encoding='utf-8')
        chk = json.loads(self.sh('.axonloop/scripts/update.py', 'check', '--force'))
        self.assertTrue(chk['available']); self.assertEqual(chk['latest'], '99.0.0')
        dry = json.loads(self.sh('.axonloop/scripts/update.py', 'apply', '--dry-run'))
        self.assertTrue(dry['dry_run']); self.assertEqual((self.root / '.axonloop/VERSION').read_text().strip(), support.VERSION)
        out = json.loads(self.sh('.axonloop/scripts/update.py', 'apply', '--to', '99.0.0'))
        self.assertIn('.axonloop/docs/protocols/git.md', out['updated'])
        self.assertIn('.axonloop/docs/protocols/plan.md', out['kept_edited'])
        self.assertIn('project edit', mine.read_text(encoding='utf-8'))
        self.assertTrue((self.root / '.axonloop/runtime/update/.axonloop/docs/protocols/plan.md').is_file())
        self.assertEqual((self.root / '.axonloop/VERSION').read_text().strip(), '99.0.0')
        self.assertTrue(out['settings_regenerated'])
        self.assertIn('99.0.0', self.sh('.axonloop/scripts/version.py'))
        self.assertFalse(json.loads(self.sh('.axonloop/scripts/update.py', 'check', '--force'))['available'])

    def test_hub_serves_every_project_on_one_port(self):
        import socket, urllib.request, hashlib
        other = Path(self.tmp.name) / 'q'; other.mkdir()
        self.sh('.axonloop/scripts/install.py', str(other), '--apply', '--standard', cwd=ROOT)
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        for root in (self.root, other):  # register both, as `dashboard.py` would
            subprocess.run([sys.executable, '-c', 'import sys;sys.path.insert(0,sys.argv[1]);from axonloop.core import registry;registry.register(".", "p")', str(support.SRC)], cwd=root, env=self.env, check=True)
        hub = subprocess.Popen([sys.executable, str(support.ENGINE / 'dashboard/hub.py'), '--port', str(port), '--no-browser'], cwd=self.root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        try:
            hub.stdout.readline()
            base = f'http://127.0.0.1:{port}'
            for root in (self.root, other):
                key = hashlib.sha1(str(root.resolve()).casefold().encode()).hexdigest()[:10]
                st = json.loads(urllib.request.urlopen(f'{base}/p/{key}/api/state', timeout=30).read())
                self.assertEqual(Path(st['root']).resolve(), root.resolve())
                html = urllib.request.urlopen(f'{base}/p/{key}/', timeout=10).read().decode()
                self.assertIn('<html', html.lower())
                req = urllib.request.Request(f'{base}/p/{key}/api/profile', method='POST', data=json.dumps({'name': 'Renamed ' + root.name, 'scope': 's'}).encode(),
                                             headers={'Content-Type': 'application/json', 'Origin': base, 'X-Project-Token': st['token']})
                self.assertEqual(urllib.request.urlopen(req, timeout=10).status, 200)
            listed = json.loads(urllib.request.urlopen(base + '/hub/projects', timeout=10).read())
            self.assertEqual(len([x for x in listed if x['online']]), 2)
        finally:
            hub.terminate(); hub.wait(10); hub.stdout.close(); hub.stderr.close()
            for root in (self.root, other):
                info = root / '.axonloop/runtime/dashboard.json'
                if info.exists():
                    pid = json.loads(info.read_text())['pid']
                    subprocess.run(['taskkill', '/PID', str(pid), '/F'] if os.name == 'nt' else ['kill', str(pid)], capture_output=True)

    def test_runner_needs_autonomy_and_dashboard_actions_work(self):
        import urllib.request
        self.onboard()
        out = self.sh('.axonloop/scripts/runner.py', 'start', ok=False)
        self.assertIn('autonomous mode', out)
        self.assertFalse(json.loads(self.sh('.axonloop/scripts/runner.py', 'status'))['running'])
        f = self.root / 't.json'
        f.write_text(json.dumps([{'id': 'FL-001', 'title': 'One', 'acceptance': ['ok'], 'files': ['a.rs'], 'deps': []}])); self.p('import', str(f))
        lease = json.loads(self.p('claim', 'FL-001', 'tester'))['lease']
        self.p('block', 'FL-001', lease, 'needs owner price list', '--kind', 'owner-decision')
        pr = subprocess.Popen([sys.executable, '.axonloop/axonloop.py', 'dashboard', '--port', '0', '--no-browser'], cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        try:
            url = pr.stdout.readline().strip().split()[-1]
            st = json.loads(urllib.request.urlopen(url + '/api/state', timeout=20).read())
            self.assertIn('clis', st['runner']); self.assertFalse(st['runner']['running'])
            def post(path, body, ok=True):
                req = urllib.request.Request(url + path, method='POST', data=json.dumps(body).encode(),
                                             headers={'Content-Type': 'application/json', 'Origin': url, 'X-Project-Token': st['token']})
                try:
                    return json.loads(urllib.request.urlopen(req, timeout=30).read())
                except urllib.error.HTTPError as exc:
                    self.assertFalse(ok, exc.read()); return None
            import urllib.error
            post('/api/runner', {'action': 'start'}, ok=False)  # standard mode: refused, nothing launched
            post('/api/decision', {'text': 'Prices: use the draft list'})
            post('/api/unblock', {'id': 'FL-001', 'resolution': 'owner gave prices', 'decision': 'Use draft prices'})
            st = json.loads(urllib.request.urlopen(url + '/api/state', timeout=20).read())
            self.assertNotEqual([t for t in st['tasks'] if t['id'] == 'FL-001'][0]['status'], 'blocked')
            self.assertTrue(any('draft' in d['text'] for d in st['decisions']))
        finally:
            pr.terminate(); pr.wait(10); pr.stdout.close(); pr.stderr.close()

    def test_migrate_import_relaxes_done_on_unfinished(self):
        f = self.root / 'm.json'
        f.write_text(json.dumps({'tasks': [
            {'id': 'FL-001', 'title': 'Base', 'acceptance': ['ok'], 'files': ['a'], 'deps': [], 'status': 'review'},
            {'id': 'FL-002', 'title': 'Top', 'acceptance': ['ok'], 'files': ['b'], 'deps': ['FL-001'], 'status': 'done'}],
            'decisions': [{'text': 'kept'}]}))
        self.p('migrate-import', str(f), ok=False)
        out = json.loads(self.p('migrate-import', str(f), '--approved'))
        self.assertEqual(out['relaxed_deps'], [['FL-002', ['FL-001']]])
        self.assertIn('"valid": true', self.p('validate'))


if __name__ == '__main__':
    unittest.main()
