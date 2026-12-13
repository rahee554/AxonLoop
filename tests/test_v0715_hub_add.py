"""0.7.15 hub: add a project (install + register as a job), start-agent validation, Claude Code session discovery."""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from support import proj_env, HOME, VERSION

CODE = r'''
import sys, json, time, hashlib, os
eng = sys.argv[1]; root = sys.argv[2]; claude = sys.argv[3]
os.environ['CLAUDE_CONFIG_DIR'] = claude; os.environ['AXONLOOP_DISCOVER_ALL'] = '1'
sys.path[:0] = [eng + "/axonloop/dashboard", eng + "/axonloop/core", eng]
import hubhome
from pathlib import Path
key_of = lambda r: hashlib.sha1(str(Path(r).resolve()).casefold().encode()).hexdigest()[:10]
out = {'disc_before': [d['path'] for d in hubhome.discover(True)]}
out['no_install'] = hubhome.add_project(root, False, False, key_of)
out['bad'] = hubhome.add_project(root + '/missing', True, False, key_of)
r = hubhome.add_project(root, True, False, key_of); out['started'] = r
k = key_of(root)
for _ in range(600):
    j = hubhome._jobs.get(k)
    if j and j['state'] != 'running': break
    time.sleep(0.5)
out['job'] = hubhome._public(hubhome._jobs[k])
out['agent_empty'] = hubhome.start_agent(k, '  ', 'edits', None, key_of)
out['agent_unknown'] = hubhome.start_agent('nope', 'x', 'edits', None, key_of)
out['disc_after'] = [d['path'] for d in hubhome.discover(True)]
print(json.dumps(out))
'''


class HubAdd(unittest.TestCase):
    def test_add_project_installs_registers_and_validates(self):
        base = Path(tempfile.mkdtemp(prefix='fl-hubadd-'))
        try:
            root = base / 'newproj'; root.mkdir(); (root / 'README.md').write_text('x')
            claude = base / 'claude'; s = claude / 'projects' / 'enc'; s.mkdir(parents=True)
            (s / 'a.jsonl').write_text(json.dumps({'type': 'user', 'cwd': str(root)}) + '\n', encoding='utf-8')
            engine = HOME / 'engines' / VERSION
            r = subprocess.run([sys.executable, '-c', CODE, str(engine), str(root), str(claude)], env=proj_env(), capture_output=True, text=True, timeout=900)
            self.assertEqual(r.returncode, 0, r.stderr[-3000:])
            o = json.loads(r.stdout)
            self.assertIn(str(root.resolve()), o['disc_before'])
            self.assertIn('error', o['no_install']); self.assertIn('error', o['bad'])
            self.assertEqual(o['job']['state'], 'done', o['job'])
            self.assertTrue((root / '.axonloop/fl.py').is_file())
            reg = json.loads((HOME / 'projects.json').read_text(encoding='utf-8'))
            self.assertIn(str(root.resolve()).casefold(), {str(Path(k).resolve()).casefold() for k in reg})
            self.assertNotIn(str(root.resolve()), o['disc_after'])  # registered projects are no longer suggested
            self.assertIn('error', o['agent_empty']); self.assertIn('error', o['agent_unknown'])
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
