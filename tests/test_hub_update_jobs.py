"""0.7.11 hub update jobs: named steps, a live log, saved job JSON, run per project in the background."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from support import install, proj_env, HOME, VERSION

CODE = r'''
import sys, json, time
eng = sys.argv[1]; root = sys.argv[2]
sys.path.insert(0, eng)
from axonloop.core import registry; from axonloop.dashboard import hubhome; import hashlib
from pathlib import Path
registry.register(root, "jobtest")
key_of = lambda r: hashlib.sha1(str(Path(r).resolve()).casefold().encode()).hexdigest()[:10]
k = key_of(root)
print(json.dumps(hubhome.start_update([k], False, False, None, key_of)), file=sys.stderr)
for _ in range(600):
    j = hubhome._jobs.get(k)
    if j and j["state"] != "running": break
    time.sleep(0.5)
print(json.dumps({"detail": hubhome.job_detail(k, None, key_of), "overview": [p for p in hubhome.overview(None, key_of)["projects"] if p["key"] == k]}))
'''


class HubJobs(unittest.TestCase):
    def test_update_job_runs_steps_and_logs(self):
        root = Path(tempfile.mkdtemp(prefix='fl-hubjob-'))
        try:
            install(root)
            engine = HOME / 'engines' / VERSION
            r = subprocess.run([sys.executable, '-c', CODE, str(engine), str(root)], env=proj_env(), capture_output=True, text=True, timeout=900)
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            j = out['detail']['job']
            self.assertIn(j['state'], ('done', 'done with problems'), out['detail']['log'][-30:])
            names = {s['name']: s['state'] for s in j['steps']}
            self.assertEqual(names['apply'], 'done')
            self.assertEqual(names['setup'], 'done')
            self.assertEqual(names['agent'], 'skipped')
            self.assertTrue(any('==== Apply the update' in l for l in out['detail']['log']))
            self.assertTrue(list((root / '.axonloop/runtime/update/hub-jobs').glob('*.json')))
            self.assertEqual(out['overview'][0]['job']['id'], j['id'])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
