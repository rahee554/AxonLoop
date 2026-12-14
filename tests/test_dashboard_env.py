"""0.7.25: the dashboard's Environment page: read-only report, owner actions, and no .env value ever in a response."""
import json, os, shutil, stat, tempfile, unittest
from pathlib import Path

import support
from axonloop.dashboard import envview

SECRET_EXAMPLE = 'example-value-9f3a1c'
SECRET_ENV = 'sk_live_REALSECRET_77aa'


def laravel(root):
    (root / 'artisan').write_text('<?php\n', encoding='utf-8')
    (root / 'composer.json').write_text(json.dumps({'require': {'laravel/framework': '^11.0'}}), encoding='utf-8')
    (root / '.env.example').write_text(f'APP_KEY=\nDB_HOST=127.0.0.1\nDB_PASSWORD={SECRET_EXAMPLE}\nSTRIPE_SECRET=\nMAIL_FROM=a@b.test\n', encoding='utf-8')
    (root / '.env').write_text(f'DB_HOST=127.0.0.1\nSTRIPE_SECRET={SECRET_ENV}\n', encoding='utf-8')


class EnvView(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='axonloop-tests-'))
        laravel(self.root)

    def tearDown(self):
        for p in self.root.rglob('*'):
            try: os.chmod(p, stat.S_IREAD | stat.S_IWRITE)
            except OSError: pass
        shutil.rmtree(self.root, ignore_errors=True)

    def test_show_reports_names_and_no_values(self):
        d = envview.show(self.root)
        text = json.dumps(d)
        self.assertNotIn(SECRET_ENV, text); self.assertNotIn(SECRET_EXAMPLE, text)
        e = d['env'][0]
        self.assertEqual((e['file'], e['exists'], e['example']), ('.env', True, True))
        self.assertEqual(sorted(e['missing']), ['APP_KEY', 'DB_PASSWORD', 'MAIL_FROM'])
        self.assertIn('laravel', d['stack'])
        self.assertTrue(d['playbook']); self.assertTrue(all('rx' not in p for p in d['playbook']))
        self.assertTrue(all('apply' not in s for s in d['speed']))
        self.assertFalse((self.root / '.env.example').read_text(encoding='utf-8').startswith('changed'))

    def test_show_changes_nothing_on_disk(self):
        before = (self.root / '.env').read_bytes()
        envview.show(self.root)
        self.assertEqual((self.root / '.env').read_bytes(), before)

    def test_sync_completes_the_file_and_keeps_existing_values(self):
        r = envview.act(self.root, 'sync')
        text = (self.root / '.env').read_text(encoding='utf-8')
        self.assertIn(f'STRIPE_SECRET={SECRET_ENV}', text)  # an existing value is never changed
        self.assertRegex(text, r'APP_KEY=base64:\S+')  # a Laravel app gets a generated key
        self.assertIn('MAIL_FROM=a@b.test', text)
        self.assertEqual(r['action'], 'sync'); self.assertEqual(r['env'][0]['missing'], [])
        self.assertNotIn(SECRET_ENV, json.dumps(r))
        again = envview.act(self.root, 'sync')
        self.assertEqual(again['done'], [])  # idempotent

    def test_unknown_action_is_refused(self):
        with self.assertRaises(ValueError):
            envview.act(self.root, 'rm-rf')

    def test_non_utf8_env_is_reported_not_raised(self):
        (self.root / '.env').write_bytes('APP_KEY=x\n'.encode('utf-16'))
        d = envview.show(self.root)
        self.assertIn('UTF-8', d['env'][0]['error'])
        r = envview.act(self.root, 'sync')
        self.assertTrue(r['done'] and 'error' in r['done'][0])

    def test_fix_and_speed_answer_with_an_error_not_a_dead_connection(self):
        (self.root / '.env').write_bytes('APP_KEY=x\n'.encode('utf-16'))
        with self.assertRaises(ValueError) as cm:
            envview.act(self.root, 'fix')
        self.assertIn('UTF-8', str(cm.exception))
        self.assertNotIn(SECRET_ENV, str(cm.exception))

    def test_speed_ids_must_be_strings(self):
        r = envview.act(self.root, 'speed', [1, {'x': 1}, None])
        self.assertEqual(r['action'], 'speed')


class EnvPageLive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / 'p'; self.root.mkdir()
        support.install(self.root)
        laravel(self.root)

    def tearDown(self):
        if getattr(self, 'dash', None):
            self.dash.stop()
        self.tmp.cleanup()

    def test_routes_and_assets(self):
        from test_dashboard_live_and_mcp import Dash
        self.dash = Dash(self.root)
        d = self.dash.get('/api/envcmds')
        self.assertNotIn(SECRET_ENV, json.dumps(d)); self.assertEqual(d['env'][0]['file'], '.env')
        r = self.dash.post('/api/envcmds', {'action': 'sync'})
        self.assertEqual(r['env'][0]['missing'], []); self.assertNotIn(SECRET_ENV, json.dumps(r))
        import urllib.error, urllib.request
        for bad in ({'action': 'nope'}, {}, {'action': ['sync']}):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                self.dash.post('/api/envcmds', bad)
            self.assertEqual(cm.exception.code, 400)
        req = urllib.request.Request(self.dash.url + '/api/envcmds', method='POST', data=b'{"action":"sync"}',
                                     headers={'Content-Type': 'application/json', 'Origin': self.dash.url})
        with self.assertRaises(urllib.error.HTTPError) as cm:  # no token: refused
            urllib.request.urlopen(req, timeout=30)
        self.assertEqual(cm.exception.code, 403)
        page = urllib.request.urlopen(self.dash.url + '/js/pages/environment.js', timeout=30).read().decode()
        self.assertIn('/api/envcmds', page)
        main = urllib.request.urlopen(self.dash.url + '/js/main.js', timeout=30).read().decode()
        self.assertIn("id: 'environment'", main)


if __name__ == '__main__':
    unittest.main()
