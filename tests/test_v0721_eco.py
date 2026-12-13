"""0.7.21: ecosystem detection (offline), ranking, tiny footprint."""
import json, shutil, sys, tempfile, time, unittest
from pathlib import Path
from support import install, fl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/axonloop/core'))
import ecolib


class Eco(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
        (cls.root / 'Cargo.toml').write_text('[package]\nname="x"\nversion="0.1.0"\n[dependencies]\nserde="1"\nlocal={path="../l"}\n[dev-dependencies]\ntokio={version="1"}\n', encoding='utf-8')
        (cls.root / 'src').mkdir(); (cls.root / 'src/main.rs').write_text('fn main(){}\n', encoding='utf-8')
        (cls.root / 'web').mkdir(); (cls.root / 'web/package.json').write_text(json.dumps({'dependencies': {'express': '^4'}, 'devDependencies': {'vite': '^5'}}), encoding='utf-8')
        (cls.root / 'web/app.js').write_text('1', encoding='utf-8')
        (cls.root / 'node_modules').mkdir(); (cls.root / 'node_modules/x.js').write_text('1', encoding='utf-8')
        install(cls.root, standard=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_detect_languages_and_dependencies_skip_vendor_and_local(self):
        d = ecolib.detect(self.root)
        self.assertEqual({x['name'] for x in d['languages']}, {'Rust', 'JavaScript'})
        names = {x['name'] for x in d['dependencies']}
        self.assertTrue({'serde', 'tokio', 'express', 'vite'} <= names)
        self.assertNotIn('local', names)  # a path crate has no public repository
        self.assertEqual(next(x['files'] for x in d['languages'] if x['name'] == 'JavaScript'), 1)  # node_modules ignored

    def test_rules_only_for_tools_that_exist(self):
        d = ecolib.detect(self.root)
        d['tools'] = {k: {'found': k == 'cargo'} for k in d['tools']}
        rules = ecolib.permission_rules(d)
        self.assertIn('Bash(cargo *)', rules); self.assertNotIn('Bash(npm *)', rules)

    def test_offline_scan_writes_one_small_ignored_file(self):
        r = fl(self.root, 'ecosystem', 'scan', '--offline'); self.assertEqual(r.returncode, 0, r.stderr)
        f = self.root / '.axonloop/runtime/ecosystem.json'
        self.assertTrue(f.is_file()); self.assertLess(f.stat().st_size, 60000)
        self.assertFalse((self.root / 'ecosystem.json').exists())
        fp = json.loads(fl(self.root, 'ecosystem', 'footprint').stdout)
        self.assertIn('.axonloop', {a['path'] for a in fp['areas']})

    def test_adjust_apply_adds_rules_that_survive(self):
        r = fl(self.root, 'ecosystem', 'adjust', '--apply'); self.assertEqual(r.returncode, 0, r.stderr)
        allow = json.loads((self.root / '.claude/settings.json').read_text(encoding='utf-8'))['permissions']['allow']
        self.assertIn('Bash(git status*)', allow)

    def test_score_prefers_fit_over_stars(self):
        now = time.time(); day = time.strftime('%Y-%m-%d', time.gmtime(now - 86400))
        kws = ['tenant', 'axum', 'database']
        fit = {'stargazers_count': 50, 'pushed_at': day + 'T00:00:00Z', 'description': 'tenant database layer for axum', 'topics': []}
        big = {'stargazers_count': 60000, 'pushed_at': day + 'T00:00:00Z', 'description': 'a list of things', 'topics': []}
        self.assertGreater(ecolib._score(fit, kws, now)[0], ecolib._score(big, kws, now)[0])
        kw = ecolib.keywords('Tenant pools for the tenant database, native Rust and Axum')
        self.assertEqual(kw[0], 'tenant'); self.assertNotIn('native', kw)

    def test_repo_url_parsing(self):
        self.assertEqual(ecolib._github('git+https://github.com/tokio-rs/axum.git'), 'tokio-rs/axum')
        self.assertEqual(ecolib._github('https://gitlab.com/a/b'), None)


if __name__ == '__main__':
    unittest.main()
