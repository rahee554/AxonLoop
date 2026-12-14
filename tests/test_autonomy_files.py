"""Autonomous file work: fileops edits, .env handling without values, manifests, command analysis and the blocker playbook."""
import json, os, tempfile, unittest
from pathlib import Path
import support
from axonloop.core import blockers


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='axonloop-tests-files-', ignore_cleanup_errors=True)  # the session hook may still hold the folder
        self.root = Path(self.tmp.name) / 'p'
        self.root.mkdir()
        support.install(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def fl(self, *args, ok=True, stdin=None):
        r = support.fl(self.root, *args, stdin=stdin)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def js(self, *args, **kw):
        return json.loads(self.fl(*args, **kw).stdout)

    def put(self, rel, text, crlf=False):
        f = self.root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))
        return f


class FileOps(Base):
    def test_a_crlf_file_stays_crlf_and_dry_run_writes_nothing(self):
        f = self.put('a.txt', 'one\ntwo\nthree\n', crlf=True)
        r = self.fl('fileops', 'replace', 'a.txt', 'two', '2', '--dry-run')
        self.assertIn('-two', r.stdout); self.assertEqual(f.read_bytes(), b'one\r\ntwo\r\nthree\r\n')
        self.fl('fileops', 'replace', 'a.txt', 'two', '2')
        self.assertEqual(f.read_bytes(), b'one\r\n2\r\nthree\r\n')

    def test_counts_are_enforced(self):
        self.put('b.txt', 'x\nx\n')
        self.assertNotEqual(self.fl('fileops', 'replace', 'b.txt', 'x', 'y', ok=False).returncode, 0)
        self.fl('fileops', 'replace', 'b.txt', 'x', 'y', '--count', '2')
        self.assertEqual((self.root / 'b.txt').read_text(), 'y\ny\n')
        self.assertNotEqual(self.fl('fileops', 'regex', 'b.txt', r'zzz', 'q', ok=False).returncode, 0)

    def test_ensure_line_insert_and_toml_set(self):
        self.put('.gitignore', 'node_modules/\n')
        self.fl('fileops', 'ensure-line', '.gitignore', '.env'); self.fl('fileops', 'ensure-line', '.gitignore', '.env')
        self.assertEqual((self.root / '.gitignore').read_text().split('\n').count('.env'), 1)
        self.put('x.xml', '<php>\n</php>\n')
        self.fl('fileops', 'insert-before', 'x.xml', '</php>', '  <env name="A" value="1"/>')
        self.assertEqual((self.root / 'x.xml').read_text(), '<php>\n  <env name="A" value="1"/>\n</php>\n')
        self.fl('fileops', 'toml-set', '.cargo/config.toml', 'profile.dev', 'debug', '"line-tables-only"')
        self.put('.cargo/config.toml', '[build]\njobs = 4\n\n[profile.dev]\nopt-level = 1\n')
        self.fl('fileops', 'toml-set', '.cargo/config.toml', 'profile.dev', 'debug', '"line-tables-only"')
        self.fl('fileops', 'toml-set', '.cargo/config.toml', 'build', 'jobs', '8', '--if-absent')
        t = (self.root / '.cargo/config.toml').read_text()
        self.assertIn('[profile.dev]\nopt-level = 1\ndebug = "line-tables-only"', t); self.assertIn('jobs = 4', t)

    def test_batch_is_all_or_nothing(self):
        self.put('a.txt', 'a\n'); self.put('b.txt', 'b\n')
        spec = self.root / 'spec.json'
        spec.write_text(json.dumps([{'op': 'replace', 'path': 'a.txt', 'old': 'a', 'new': 'A'}, {'op': 'replace', 'path': 'b.txt', 'old': 'nope', 'new': 'B'}]))
        r = self.fl('fileops', 'batch', 'spec.json', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn('op 2', r.stderr + r.stdout)
        self.assertEqual((self.root / 'a.txt').read_text(), 'a\n')
        spec.write_text(json.dumps([{'op': 'replace', 'path': 'a.txt', 'old': 'a', 'new': 'A'}, {'op': 'ensure-line', 'path': 'b.txt', 'line': 'c'}]))
        self.fl('fileops', 'batch', 'spec.json')
        self.assertEqual((self.root / 'a.txt').read_text(), 'A\n'); self.assertEqual((self.root / 'b.txt').read_text(), 'b\nc\n')

    def test_secret_files_are_never_printed(self):
        self.put('.env', 'SECRET=hunter2\n')
        r = self.fl('fileops', 'read', '.env', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertNotIn('hunter2', r.stdout + r.stderr)
        for args in (('replace', '.env', 'hunter2', 'other', '--dry-run'), ('ensure-line', '.env', 'SECRET=hunter2'), ('write', '.env')):
            r = self.fl('fileops', *args, ok=False, stdin='x')  # no operation touches a secret file: it would be a way to test for a value
            self.assertNotEqual(r.returncode, 0); self.assertIn('envfile', r.stderr + r.stdout); self.assertNotIn('hunter2', r.stdout + r.stderr)


class EnvFile(Base):
    def laravel(self):
        self.put('artisan', '<?php\n')
        self.put('.env.example', '# app\nAPP_NAME=Demo\nAPP_KEY=\nDB_CONNECTION=sqlite\nSTRIPE_SECRET=\nREDIS_PASSWORD=null\n')

    def test_sync_creates_env_generates_app_key_and_never_prints_values(self):
        self.laravel()
        r = self.fl('envfile', 'sync')
        env = (self.root / '.env').read_text()
        self.assertIn('# app', env); self.assertRegex(env, r'APP_KEY=base64:\S{40,}')
        key = env.split('APP_KEY=')[1].split('\n')[0]
        self.assertNotIn(key, r.stdout)
        st = self.js('envfile', 'status')
        self.assertEqual(st['needs_value'], ['STRIPE_SECRET'])  # REDIS_PASSWORD=null is a real default, not a missing secret
        self.assertNotIn(key, json.dumps(st))

    def test_sync_adds_new_keys_and_never_changes_existing_values(self):
        self.laravel(); self.fl('envfile', 'sync')
        self.fl('envfile', 'set', 'APP_NAME', '--value', 'Mine')
        self.put('.env.example', (self.root / '.env.example').read_text() + 'NEW_FLAG=true\n')
        out = self.js('envfile', 'sync')
        self.assertEqual(out[0]['added'], ['NEW_FLAG'])
        env = (self.root / '.env').read_text()
        self.assertIn('APP_NAME=Mine', env); self.assertIn('NEW_FLAG=true', env)

    def test_an_empty_app_key_is_filled_in_a_laravel_app(self):
        self.laravel(); self.put('.env', 'APP_NAME=Demo\nAPP_KEY=\n')
        self.assertEqual(self.js('envfile', 'sync')[0]['generated'], ['APP_KEY'])
        self.assertRegex((self.root / '.env').read_text(), r'APP_KEY=base64:')

    def test_secret_keys_refuse_a_value_on_the_command_line(self):
        self.laravel(); self.fl('envfile', 'sync')
        self.assertNotEqual(self.fl('envfile', 'set', 'STRIPE_SECRET', '--value', 'sk_live_x', ok=False).returncode, 0)
        self.fl('envfile', 'set', 'STRIPE_SECRET', '--stdin', stdin='sk_test_123\n')
        self.assertIn('STRIPE_SECRET=sk_test_123', (self.root / '.env').read_text())
        self.assertEqual(self.js('envfile', 'status')['needs_value'], [])
        self.assertEqual(self.js('envfile', 'list')['keys']['STRIPE_SECRET'], 'set')
        self.fl('envfile', 'set', 'API_TOKEN', '--generate', 'hex32')
        self.assertRegex((self.root / '.env').read_text(), r'API_TOKEN=[0-9a-f]{64}')

    def test_need_adds_the_key_to_the_example_and_reports_the_owner_note(self):
        self.laravel(); self.fl('envfile', 'sync')
        out = self.js('envfile', 'need', 'MAILGUN_SECRET', '--note', 'outgoing mail')
        self.assertIn('MAILGUN_SECRET', (self.root / '.env.example').read_text()); self.assertIn('MAILGUN_SECRET=', (self.root / '.env').read_text())
        self.assertIn('MAILGUN_SECRET', out['needs_value']); self.assertIn('owner', out['owner_note'])

    def test_example_blanks_secrets_and_keeps_harmless_defaults(self):
        self.put('.env', 'APP_ENV=local\nDB_PASSWORD=pw\nAPI_KEY=abc\nDEBUG=true\nHOST=my.internal.example\n')
        self.fl('envfile', 'example')
        ex = (self.root / '.env.example').read_text()
        self.assertIn('APP_ENV=local', ex); self.assertIn('DEBUG=true', ex)
        for leaked in ('pw', 'abc', 'my.internal'):
            self.assertNotIn(leaked, ex)

    def test_crlf_env_stays_crlf(self):
        self.put('.env', 'A=1\nB=2\n', crlf=True)
        self.fl('envfile', 'set', 'B', '--value', '3')
        self.assertEqual((self.root / '.env').read_bytes(), b'A=1\r\nB=3\r\n')


class Manifest(Base):
    def test_create_check_compare(self):
        self.put('src/a.py', 'a\n'); self.put('src/b.py', 'b\n'); self.put('docs/x.md', 'x\n')
        self.fl('manifest', 'create', 'src', 'docs')
        self.assertEqual(self.js('manifest', 'check')['same'], True)
        self.put('src/a.py', 'a\n', crlf=True)  # only the line ending changed
        self.put('src/b.py', 'B\n'); self.put('src/new.py', 'n\n'); (self.root / 'docs/x.md').unlink()
        r = self.fl('manifest', 'check', '--within', 'src', ok=False)
        rep = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertEqual((rep['added'], rep['removed'], rep['changed'], rep['line_endings_only']), (['src/new.py'], ['docs/x.md'], ['src/b.py'], ['src/a.py']))
        self.assertEqual(rep['outside_scope'], ['docs/x.md'])
        self.assertEqual(self.fl('manifest', 'check', '--soft', ok=False).returncode, 0)

    def test_compare_two_folders_with_text_diff_and_no_secret_content(self):
        a, b = self.root / 'a', self.root / 'b'
        for d, v in ((a, '1'), (b, '2')):
            (d).mkdir(); (d / 'f.txt').write_text(f'v={v}\n'); (d / '.env').write_text(f'S={v}\n')
        r = self.fl('manifest', 'compare', 'a', 'b', '--text', ok=False)
        self.assertEqual(r.returncode, 1); self.assertIn('-v=1', r.stdout); self.assertNotIn('S=1', r.stdout); self.assertNotIn('S=2', r.stdout)


class Commands(Base):
    def laravel(self):
        self.put('artisan', '<?php\n'); self.put('composer.json', '{"require": {"laravel/framework": "^11"}, "require-dev": {"laravel/pint": "^1"}}')
        self.put('composer.lock', '{}'); self.put('.env.example', 'APP_KEY=\nDB_CONNECTION=sqlite\n')

    def test_detect_check_and_fix_for_laravel(self):
        self.laravel()
        listing = self.js('commands', 'list')
        ids = {c['id'] for c in listing['commands']}
        self.assertTrue({'install', 'test', 'lint', 'clear-cache'} <= ids)
        needs = {n['what'] for n in self.js('commands', 'check')['needed']}
        self.assertTrue(any('.env missing' in n for n in needs)); self.assertTrue(any('PHP dependencies' in n for n in needs))
        self.js('commands', 'fix')  # without --authorized it syncs .env but does not install
        self.assertTrue((self.root / '.env').is_file())
        self.assertTrue(any('PHP dependencies' in n['what'] for n in self.js('commands', 'check')['needed']))
        self.assertTrue(self.js('commands', 'run', 'install', ok=False)['needs_authorization'])

    def test_detect_rust_and_node(self):
        self.put('Cargo.toml', '[package]\nname="x"\nversion="0.1.0"\n'); self.put('web/package.json', '{"scripts": {"build": "x", "test": "y", "lint": "z"}}'); self.put('web/pnpm-lock.yaml', '')
        got = {(c['unit'], c['id']): c['argv'] for c in self.js('commands', 'list')['commands']}
        self.assertEqual(got[('.', 'check')][:2], ['cargo', 'check']); self.assertEqual(got[('web', 'build')], ['pnpm', 'run', 'build'])
        self.assertEqual(got[('web', 'install')][:2], ['pnpm', 'install'])

    def test_owner_override_and_run_diagnoses_a_failure(self):
        self.put('Cargo.toml', '[package]\nname="x"\nversion="0.1.0"\n')
        self.put('.axonloop/config/commands.json', json.dumps({'commands': {'check': ['python', '-c', 'import sys; print("Class \\"App\\\\X\\" not found"); sys.exit(1)']}}))
        r = self.js('commands', 'run', 'check', '--no-fix', ok=False)
        self.assertFalse(r['ok']); self.assertEqual(r['diagnosis'][0]['id'], 'php-class-not-found'); self.assertIn('Do not retry', r['next'])
        self.put('.axonloop/config/commands.json', json.dumps({'commands': {'check': ['python', '-c', 'print("fine")']}}))
        self.assertTrue(self.js('commands', 'run', 'check')['ok'])

    def test_run_masks_secret_values_in_the_output_tail(self):
        self.put('Cargo.toml', '[package]\nname="x"\nversion="0.1.0"\n')
        self.put('.axonloop/config/commands.json', json.dumps({'commands': {'check': ['python', '-c', 'print("API_TOKEN=abc123xyz"); import sys; sys.exit(1)']}}))
        r = self.js('commands', 'run', 'check', '--no-fix', ok=False)
        self.assertNotIn('abc123xyz', r['tail']); self.assertIn('API_TOKEN=***', r['tail'])

    def test_speed_suggests_safe_gitignore_and_applies_only_the_safe_ones(self):
        self.laravel(); (self.root / '.git').mkdir(); self.put('.gitignore', 'node_modules/\n')
        self.put('phpunit.xml', '<phpunit><php>\n</php></phpunit>\n')
        s = {x['id']: x for x in self.js('commands', 'speed')['suggestions']}
        self.assertEqual(s['gitignore']['risk'], 'safe'); self.assertEqual(s['sqlite-memory-tests']['risk'], 'tradeoff')
        self.assertIn({'op': 'ensure-line', 'path': '.gitignore', 'line': '.env'}, s['gitignore']['apply']['fileops'])
        self.js('commands', 'speed', '--apply')
        self.assertIn('.env', (self.root / '.gitignore').read_text().split('\n'))
        self.assertNotIn('sqlite', (self.root / 'phpunit.xml').read_text())  # a tradeoff is never applied unasked


class ReviewFindings(Base):
    """Defects an independent review found in the first version; each stays fixed."""

    def test_no_secret_file_is_printed_by_diff_read_or_move(self):
        self.put('.env', 'SECRET=hunter2\n'); self.put('a.txt', 'x\n'); self.put('prod.env', 'P=hunter3\n'); self.put('.envrc', 'export T=hunter4\n')
        for a, b in (('.env', 'a.txt'), ('a.txt', '.env')):
            out = self.fl('fileops', 'diff', a, b).stdout + self.fl('manifest', 'diff', a, b).stdout
            self.assertNotIn('hunter2', out)
        for n, v in (('prod.env', 'hunter3'), ('.envrc', 'hunter4')):
            r = self.fl('fileops', 'read', n, ok=False)
            self.assertNotEqual(r.returncode, 0); self.assertNotIn(v, r.stdout)
        self.assertNotEqual(self.fl('fileops', 'move', '.env', 'pub/env.txt', ok=False).returncode, 0)
        self.fl('envfile', 'set', 'FEATURE_FLAG', '--value', '1')  # makes a backup of .env
        backups = list((self.root / '.axonloop/backups/envfile').glob('*'))
        self.assertTrue(backups)
        r = self.fl('fileops', 'read', backups[0].relative_to(self.root).as_posix(), ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertNotIn('hunter2', r.stdout)

    def test_a_utf16_env_does_not_lose_the_session_context(self):
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['PHP']}))
        self.fl('project', 'onboard', prof)
        self.put('artisan', '<?php\n'); self.put('composer.json', '{}'); self.put('.env.example', 'APP_KEY=\n')
        (self.root / '.env').write_bytes('APP_KEY=\n'.encode('utf-16'))
        cfg = self.root / '.axonloop/config/environment.json'
        env = json.loads(cfg.read_text(encoding='utf-8')); env['mode'] = 'autonomous'; cfg.write_text(json.dumps(env), encoding='utf-8')
        r = self.fl('hook', 'lifecycle', stdin=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's9'}))
        self.assertIn('AxonLoop:', json.loads(r.stdout)['hookSpecificOutput']['additionalContext'])
        self.assertTrue(any('UTF-8' in n['what'] for n in self.js('commands', 'check')['needed']))

    def test_ordinary_output_is_not_mistaken_for_a_missing_credential(self):
        self.assertEqual(blockers.diagnose('PASS returns 403 Forbidden for guests'), [])
        self.assertEqual(blockers.diagnose('Unauthenticated users are redirected'), [])
        self.assertIn('credentials', [d['id'] for d in blockers.diagnose('Error: invalid API key supplied')])

    def test_output_masks_json_bearer_and_url_secrets(self):
        self.put('Cargo.toml', '[package]\nname="x"\nversion="0.1.0"\n')
        line = 'x {"password": "p4ss"} Authorization: Bearer abcdefghijkl1234 db=mysql://root:s3cr3t@localhost/app'
        self.put('.axonloop/config/commands.json', json.dumps({'commands': {'check': ['python', '-c', f'print({line!r}); import sys; sys.exit(1)']}}))
        tail = self.js('commands', 'run', 'check', '--no-fix', ok=False)['tail']
        for leaked in ('p4ss', 'abcdefghijkl1234', 's3cr3t'):
            self.assertNotIn(leaked, tail)

    def test_a_tool_named_in_prose_does_not_clear_a_blocker(self):
        with tempfile.TemporaryDirectory(prefix='axonloop-tests-prose-') as t:
            self.assertIsNone(blockers.cleared('the owner must approve git push access', 'external', Path(t)))
            self.assertIs(blockers.cleared('git is not installed', 'external', Path(t)), bool(blockers.tool_path('git')))

    def test_env_parsing_edge_cases(self):
        self.put('.env', 'EMPTY= # note\nQ="a\\"b"\n')
        self.assertEqual(self.js('envfile', 'list')['keys']['EMPTY'], 'empty')
        self.put('.env.example', 'EMPTY=\nQ="a\\"b"\nNEW="x y"\n')
        self.fl('envfile', 'sync')
        text = (self.root / '.env').read_text()
        self.assertIn('Q="a\\"b"', text); self.assertIn('NEW="x y"', text)
        self.assertNotEqual(self.fl('envfile', 'set', 'K', '--value', 'a\nB=2', ok=False).returncode, 0)
        self.fl('envfile', 'need', 'EXTRA_FLAG', '--note', 'line one\nINJECTED=1', '--default', 'x')
        self.assertNotIn('INJECTED', (self.root / '.env.example').read_text().split('EXTRA_FLAG')[0].split('\n')[-1] and '' or '')
        self.assertEqual(len([ln for ln in (self.root / '.env.example').read_text().split('\n') if ln.startswith('INJECTED')]), 0)

    def test_odd_inputs_do_not_crash_the_analysis(self):
        self.put('artisan', '<?php\n'); self.put('composer.json', '[1, 2]'); self.put('.env', 'DB_CONNECTION=mysql\nDB_PORT=abc\n'); self.put('.env.example', 'DB_CONNECTION=mysql\n')
        self.assertIn('commands', self.js('commands', 'check'))
        self.put('.cargo/config.toml', '[profile.dev] # dev\nopt-level = 1\n')
        self.fl('fileops', 'toml-set', '.cargo/config.toml', 'profile.dev', 'debug', '0')
        self.assertEqual((self.root / '.cargo/config.toml').read_text().count('[profile.dev]'), 1)
        self.assertNotEqual(self.fl('manifest', 'create', '..', ok=False).returncode, 0)
        (self.root / 'sub/.git').mkdir(parents=True)
        self.assertNotEqual(self.fl('fileops', 'write', 'sub/.git/config', stdin='x', ok=False).returncode, 0)


    def test_multiline_values_duplicates_and_optional_keys(self):
        pem = '-----BEGIN KEY-----\nSecretTailLineAAAA==\nMoreSecretBody\n-----END KEY-----'
        self.put('.env', f'PRIVATE_KEY="{pem}"\nDUP=1\nDUP=2\n#OLD_TOKEN=abc123\nAWS_SECRET_ACCESS_KEY=\nSTRIPE_SECRET=\n')
        st = self.js('envfile', 'status')
        self.assertNotIn('SecretTailLineAAAA', json.dumps(st)); self.assertNotIn('SecretTailLineAAAA==', json.dumps(self.js('envfile', 'list')))
        self.assertEqual(st['needs_value'], ['STRIPE_SECRET'])  # AWS_* is optional boilerplate; PRIVATE_KEY has a value
        self.fl('envfile', 'example')
        ex = (self.root / '.env.example').read_text()
        for leaked in ('SecretTail', 'MoreSecret', 'abc123'):
            self.assertNotIn(leaked, ex)
        self.assertIn('#OLD_TOKEN=', ex)
        self.fl('envfile', 'set', 'DUP', '--value', '9')
        self.assertEqual((self.root / '.env').read_text().count('DUP=9'), 2)
        self.fl('envfile', 'set', 'PRIVATE_KEY', '--stdin', stdin='short')
        text = (self.root / '.env').read_text()
        self.assertIn('PRIVATE_KEY=short', text); self.assertNotIn('SecretTail', text); self.assertNotIn('END KEY', text)

    def test_env_backups_with_any_env_name_are_secret(self):
        from axonloop.core import textfiles
        for n in ('20261214-120000-.env', '20261214-120000-.env.local', '20261214-120000-.envrc', '.axonloop/backups/envfile/x.txt'):
            self.assertTrue(textfiles.is_secret(n), n)
        for n in ('.env.example', 'environment.json', 'env.py', 'prod.env.example'):
            self.assertFalse(textfiles.is_secret(n), n)

    def test_a_missing_linker_is_not_cleared_by_cargo_being_installed(self):
        with tempfile.TemporaryDirectory(prefix='axonloop-tests-linker-') as t:
            self.assertIsNone(blockers.cleared('cargo build fails: link.exe not found. Install VS Build Tools', 'external', Path(t)))
        self.assertEqual(blockers.diagnose('FAIL: test invalid token is rejected'), [])

    def test_more_secret_shapes_are_masked_and_a_bad_port_does_not_crash(self):
        from axonloop.core import projcmds
        out = projcmds._mask("'password' => 'x y' [password] => hunter pass=abc DB_PASSWORD=\"has space\" tests passed: 12")
        for leaked in ('x y', 'hunter', 'abc', 'has space'):
            self.assertNotIn(leaked, out)
        self.assertIn('passed: 12', out)
        self.put('artisan', '<?php\n'); self.put('composer.json', '{}'); self.put('.env', 'DB_CONNECTION=mysql\nDB_PORT=\u00b2\n'); self.put('.env.example', 'DB_CONNECTION=mysql\n')
        self.assertIn('commands', self.js('commands', 'check'))


    def test_a_locked_file_leaves_no_temporary_copy(self):
        from unittest import mock
        from axonloop.core import textfiles
        f = self.put('.env', 'A=1\n')
        with mock.patch('os.replace', side_effect=PermissionError('locked')), self.assertRaises(SystemExit):
            textfiles.write_text(f, 'A=2\n', '\n', 'envfile', self.root)
        self.assertEqual(sorted(p.name for p in self.root.glob('.env*')), ['.env'])
        self.assertEqual(f.read_text(), 'A=1\n')


class ThirdReviewFindings(Base):
    def test_an_empty_value_is_not_an_opening_quote(self):
        self.put('artisan', '<?php\n'); self.put('.env.example', 'APP_KEY=\nDB_PASSWORD=\nAPP_NAME=Laravel\nAPP_ENV=local\n')
        self.put('.env', "APP_KEY=\nDB_PASSWORD=\nAPP_NAME='My App'\nAPP_ENV=local\n")
        out = self.js('envfile', 'sync')[0]
        self.assertEqual(out['added'], ['APP_KEY']); self.assertEqual(out['generated'], ['APP_KEY'])  # APP_KEY existed but empty: filled, nothing duplicated
        text = (self.root / '.env').read_text()
        self.assertEqual(text.count('APP_NAME'), 1); self.assertIn("APP_NAME='My App'", text); self.assertRegex(text, r'APP_KEY=base64:')
        self.assertEqual(self.js('envfile', 'status')['needs_value'], ['DB_PASSWORD'])

    def test_an_unclosed_quote_does_not_swallow_or_stall(self):
        import time
        self.put('.env', 'A="never closed\n' + ''.join(f'K{i}=v{i}\n' for i in range(3000)))
        t = time.monotonic()
        keys = self.js('envfile', 'list')['keys']
        self.assertLess(time.monotonic() - t, 10); self.assertIn('K2999', keys)

    def test_fileops_will_not_copy_a_secret_or_read_outside_the_project(self):
        self.put('.env', 'S=hunter2\n')
        self.assertNotEqual(self.fl('fileops', 'write', 'notes.txt', '--from', '.env', ok=False).returncode, 0)
        self.assertFalse((self.root / 'notes.txt').exists())
        outside = Path(self.tmp.name) / 'outside.txt'; outside.write_text('x')
        self.assertNotEqual(self.fl('fileops', 'write', 'notes.txt', '--from', str(outside), ok=False).returncode, 0)
        self.assertNotEqual(self.fl('envfile', 'example', '--out', '.env', ok=False).returncode, 0)
        self.assertEqual((self.root / '.env').read_text(), 'S=hunter2\n')

    def test_autopilot_survives_an_unreadable_env(self):
        from unittest import mock
        from axonloop.core import autopilot
        (self.root / '.env').write_bytes('STRIPE_SECRET=\n'.encode('utf-16')); (self.root / '.env.example').write_text('STRIPE_SECRET=\n')
        with mock.patch('axonloop.paths.ROOT', self.root):
            self.assertFalse(autopilot._self_cleared({'kind': 'credentials', 'reason': 'needs STRIPE_SECRET'}))

    def test_more_url_and_header_secrets_are_masked(self):
        from axonloop.core import projcmds
        out = projcmds._mask('redis://:pw0rd@host/0 x-api-key=abcd1234 api-key: zzzz9999')
        for leaked in ('pw0rd', 'abcd1234', 'zzzz9999'):
            self.assertNotIn(leaked, out)


class ReworkCap(Base):
    def test_the_third_failed_review_asks_a_question_the_supervisor_can_answer(self):
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}))
        self.fl('project', 'onboard', prof)
        (self.root / 't.json').write_text(json.dumps([{'id': 'X-1', 'title': 'Thing', 'why': 'w', 'phase': 'build', 'deps': [], 'files': ['src'], 'acceptance': ['done'], 'model': 'sonnet', 'risk': 'normal', 'priority': 50}]))
        self.fl('project', 'import', 't.json')
        for n in range(3):
            lease = self.js('project', 'claim', 'X-1', 'agent-a')['lease']
            self.fl('project', 'submit', 'X-1', lease, 'did it, see src/a.py:1')
            self.fl('project', 'review', 'X-1', 'rev-1', 'fail', f'round {n}: src/a.py:1 is wrong')
        task = self.js('project', 'show', 'X-1')
        self.assertEqual(task['status'], 'blocked'); self.assertEqual(task['blockers'][-1]['kind'], 'owner-decision')
        out = self.js('project', 'answer', 'Q-0001', '--recommended', '--by', 'supervisor')
        self.assertEqual(out['unblocked'], ['X-1']); self.assertEqual(out['question']['asked_by'], 'engine')
        self.assertIn('one more round', out['question']['options'][0]); self.assertEqual(self.js('project', 'show', 'X-1')['status'], 'planned')


class Playbook(unittest.TestCase):
    def test_known_failures_are_diagnosed(self):
        cases = {'No application encryption key has been specified.': 'laravel-app-key', 'error: linker `link.exe` not found': 'rust-linker',
                 'Blocking waiting for file lock on build directory': 'rust-lock-wait', "ModuleNotFoundError: No module named 'yaml'": 'python-module',
                 'Error: listen EADDRINUSE: address already in use :::3000': 'port-in-use', 'SQLSTATE[HY000] [2002] Connection refused': 'db-down',
                 'npm ERR! code ERESOLVE': 'npm-resolve', "'php' is not recognized as an internal or external command": 'missing-tool'}
        for text, want in cases.items():
            self.assertIn(want, [d['id'] for d in blockers.diagnose(text)], text)
        self.assertEqual(blockers.diagnose('everything is fine'), [])
        d = blockers.diagnose('SQLSTATE[HY000] [2002] Connection refused')[0]
        self.assertFalse(d.get('auto')); self.assertTrue(blockers.diagnose('error: linker `link.exe` not found')[0]['owner'])

    def test_a_credentials_blocker_clears_when_the_key_gets_a_value(self):
        with tempfile.TemporaryDirectory(prefix='axonloop-tests-cleared-') as t:
            root = Path(t)
            (root / '.env.example').write_text('STRIPE_SECRET=\n'); (root / '.env').write_text('STRIPE_SECRET=\n')
            reason = 'payments need STRIPE_SECRET from the owner'
            self.assertIs(blockers.cleared(reason, 'credentials', root), False)
            (root / '.env').write_text('STRIPE_SECRET=sk_test_1\n')
            self.assertIs(blockers.cleared(reason, 'credentials', root), True)
            self.assertIsNone(blockers.cleared('the owner must decide', 'credentials', root))


class AutopilotSelfClear(unittest.TestCase):
    def test_autopilot_lifts_a_credentials_blocker_once_the_key_has_a_value(self):
        from unittest import mock
        from axonloop.core import autopilot
        with tempfile.TemporaryDirectory(prefix='axonloop-tests-selfclear-') as t:
            root = Path(t)
            (root / '.env.example').write_text('MAIL_SECRET=\n'); (root / '.env').write_text('MAIL_SECRET=\n')
            task = {'id': 'T-1', 'status': 'blocked', 'deps': [], 'blockers': [{'kind': 'credentials', 'reason': 'sending mail needs MAIL_SECRET'}]}
            s = {'tasks': {'T-1': task}, 'questions': {}}
            with mock.patch('axonloop.paths.ROOT', root):
                self.assertFalse(autopilot._clearable(s, task))
                (root / '.env').write_text('MAIL_SECRET=real-value\n')
                self.assertTrue(autopilot._clearable(s, task))
                task['blockers'][0]['reason'] = 'the owner must approve the budget'  # nothing checkable: stays for the owner
                self.assertFalse(autopilot._clearable(s, task))


class SessionStart(Base):
    def test_autonomous_session_start_syncs_env_and_reports_names_only(self):
        prof = self.root / 'profile.json'; prof.write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['PHP']}))
        self.fl('project', 'onboard', prof)
        self.put('artisan', '<?php\n'); self.put('composer.json', '{}'); self.put('.env.example', 'APP_KEY=\nSTRIPE_SECRET=\n')
        cfg = self.root / '.axonloop/config/environment.json'
        env = json.loads(cfg.read_text(encoding='utf-8')); env['mode'] = 'autonomous'; cfg.write_text(json.dumps(env), encoding='utf-8')
        r = self.fl('hook', 'lifecycle', stdin=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's1'}))
        ctx = json.loads(r.stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn('.env created', ctx); self.assertIn('STRIPE_SECRET', ctx); self.assertIn('generated:APP_KEY', ctx)
        key = (self.root / '.env').read_text().split('APP_KEY=')[1].split('\n')[0]
        self.assertTrue(key.startswith('base64:')); self.assertNotIn(key, ctx)
        env['mode'] = 'standard'; cfg.write_text(json.dumps(env), encoding='utf-8'); (self.root / '.env').unlink()
        self.fl('hook', 'lifecycle', stdin=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's2'}))
        self.assertFalse((self.root / '.env').exists())  # standard mode does not touch .env by itself


if __name__ == '__main__':
    unittest.main()
