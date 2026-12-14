"""FL-066 automatic engine updates, fully offline: a local bare git repo is the origin; AXONLOOP_HOME and projects are temp folders.

Origins hold a copy of this working tree's src/axonloop with VERSION edited (9.1.0, 9.1.1, 9.2.0 ...), one annotated tag per version.
The engine 9.1.0 is installed once by `setup` from a clone of the origin (so source.json records channel git and the origin as repo);
every test copies that home and a project pinned to 9.1.0, then runs `axonloop.py update ...` like the session-start hook does.
"""
import json, os, shutil, stat, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run

# the 'axonloop-tests-' prefix makes the home a test home: the setup-gate bypass and the hub guards recognise it
BASE = Path(tempfile.mkdtemp(prefix='axonloop-tests-autoupdate-'))
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'core.autocrlf=false']
STUB_DOCTOR = 'import sys\nprint(\'{"ok": false}\')\nsys.exit(1)\n'
ORIGINS = {
    'patch': [('v9.1.0', '9.1.0'), ('v9.1.1', '9.1.1')],
    'minor': [('v9.1.0', '9.1.0'), ('v9.2.0', '9.2.0')],
    'both': [('v9.1.0', '9.1.0'), ('v9.1.1', '9.1.1'), ('v9.2.0', '9.2.0')],
    'mismatch': [('v9.1.0', '9.1.0'), ('v9.1.1', '9.1.7')],
    'baddoctor': [('v9.1.0', '9.1.0'), ('v9.1.1', '9.1.1', STUB_DOCTOR)],
    # tags that are not strict vX.Y.Z carry newer-looking versions: none of them may be installed
    'junk': [('v9.1.0', '9.1.0'), ('v9.1.9-rc1', '9.1.9'), ('9.1.8', '9.1.8'), ('v9.3', '9.3.0'), ('v9.4.0.1', '9.4.0'), ('vnext', '9.5.0'), ('v9.1.1', '9.1.1')],
}
_origins = {}


def git(*args, cwd=None):
    r = subprocess.run([*GIT, *map(str, args)], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, ' '.join(map(str, args)) + '\n' + r.stdout + r.stderr
    return r.stdout.strip()


def origin(name):
    """Bare repo whose commits are copies of src/axonloop with the VERSION of each tag."""
    if name in _origins:
        return _origins[name]
    work = BASE / (name + '-work'); bare = BASE / (name + '.git')
    shutil.copytree(support.ENGINE, work / 'src/axonloop', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (work / 'pyproject.toml').write_text('[project]\nname = "axonloop"\n', encoding='utf-8')
    git('init', '-q', '-b', 'main', cwd=work)
    for tag, version, *stub in ORIGINS[name]:
        (work / 'src/axonloop/VERSION').write_text(version + '\n', encoding='utf-8')
        if stub:
            (work / 'src/axonloop/scripts/doctor.py').write_text(stub[0], encoding='utf-8')
        git('add', '-A', cwd=work); git('commit', '-q', '-m', tag, cwd=work); git('tag', '-a', '-m', tag, tag, cwd=work)
    git('clone', '-q', '--bare', work, bare)
    _origins[name] = bare
    return bare


def clean_env(home, **extra):
    e = support.proj_env(home=home)
    for k in ('CI', 'AXONLOOP_NO_AUTO_UPDATE', 'AXONLOOP_PROJECT', 'CLAUDE_PROJECT_DIR'):
        e.pop(k, None)
    return {**e, **extra}


def setUpModule():
    global HOME0, PROJ0
    HOME0 = BASE / 'home0'; PROJ0 = BASE / 'proj0'
    clone = BASE / 'clone910'
    git('clone', '-q', '--branch', 'v9.1.0', origin('both'), clone)
    env = clean_env(HOME0, PYTHONPATH=str(clone / 'src'))
    for args in (['setup'], ['install', str(PROJ0), '--apply', '--standard']):
        if args[0] == 'install':
            PROJ0.mkdir()
        r = subprocess.run([sys.executable, '-m', 'axonloop', *args], cwd=clone, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    info = json.loads((HOME0 / 'engines/9.1.0/source.json').read_text(encoding='utf-8'))
    assert info['channel'] == 'git' and info['repo'] and len(info['tag_sha']) == 40, info
    info['source'] = str(BASE / 'no-such-checkout')  # setup's checkout is gone: updates must go through the recorded repo
    (HOME0 / 'engines/9.1.0/source.json').write_text(json.dumps(info), encoding='utf-8')
    shutil.rmtree(clone, ignore_errors=True)
    assert (PROJ0 / '.axonloop/VERSION').read_text(encoding='utf-8').strip() == '9.1.0'


def tearDownModule():
    def onerr(fn, p, _):
        os.chmod(p, 0o700); fn(p)
    shutil.rmtree(BASE, onerror=onerr)


class AutoUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='t-', dir=BASE))
        self.home = self.tmp / 'home'; self.root = self.tmp / 'proj'
        shutil.copytree(HOME0, self.home); shutil.copytree(PROJ0, self.root)
        (self.home / 'projects.json').write_text(json.dumps({str(self.root.resolve()): {'name': 'p', 'seen': 1}}), encoding='utf-8')
        self.use('patch')

    def use(self, name, repo=None):
        """Point the installed engine's recorded repo at an origin (or at a path that does not exist)."""
        for f in (self.home / 'engines').glob('*/source.json'):  # every installed engine records it (auto-installed ones too)
            d = json.loads(f.read_text(encoding='utf-8')); d['repo'] = str(repo or origin(name)); f.write_text(json.dumps(d), encoding='utf-8')

    def env(self, **extra):
        return clean_env(self.home, **extra)

    def fl(self, *args, env=None, check=True):
        r = support.fl(self.root, *args, env=env or self.env(), timeout=300)
        if check:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def auto(self, *args, env=None):
        r = self.fl('update', 'auto-run', *args, env=env)
        return json.loads(r.stdout)

    def pin(self):
        return (self.root / '.axonloop/VERSION').read_text(encoding='utf-8').strip()

    def cache(self):
        return json.loads((self.root / '.axonloop/runtime/update.json').read_text(encoding='utf-8'))

    def engines(self):
        return sorted(p.parents[1].name for p in (self.home / 'engines').glob('*/axonloop/cli.py'))

    def current(self):
        return (self.home / 'engines/current.txt').read_text(encoding='utf-8').strip()

    def assertNothingLeft(self, version):
        self.assertFalse((self.home / 'engines' / version).exists())
        self.assertFalse((self.home / 'cache/staging' / version).exists())
        self.assertEqual([p.name for p in (self.home / 'engines').glob('.tmp-*')], [])

    # ---- policy ----

    def test_patch_installs_repins_and_remembers_previous(self):
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertTrue(out['repin']['repinned'])
        self.assertEqual(self.pin(), '9.1.1'); self.assertEqual(self.engines(), ['9.1.0', '9.1.1'])
        self.assertEqual(self.current(), '9.1.1')  # same minor: the global command follows
        c = self.cache()
        self.assertEqual(c['previous'], '9.1.0'); self.assertFalse(c['available']); self.assertFalse(c['offline'])
        info = json.loads((self.home / 'engines/9.1.1/source.json').read_text(encoding='utf-8'))
        self.assertEqual((info['channel'], info['version'], info['auto_installed']), ('git', '9.1.1', True)); self.assertEqual(len(info['tag_sha']), 40)
        self.assertEqual(info['repo'], str(origin('patch')))
        self.assertFalse((self.home / 'cache/staging/9.1.1').exists())
        self.assertEqual(json.loads(self.fl('version').stdout)['engine'], '9.1.1')

    def test_minor_is_installed_but_waits_for_the_owner(self):
        self.use('minor')
        out = self.auto()
        self.assertEqual(out['installed'], ['9.2.0']); self.assertNotIn('repin', out); self.assertTrue(out['needs_consent'])
        self.assertEqual(self.pin(), '9.1.0'); self.assertEqual(self.current(), '9.1.0')
        c = self.cache()
        self.assertTrue(c['available'] and c['needs_consent']); self.assertEqual(c['latest'], '9.2.0')
        st = json.loads(self.fl('update', 'status').stdout)
        self.assertEqual((st['mode'], st['channel'], st['pinned']), ('patch', 'git', '9.1.0')); self.assertIn('9.2.0', st['installed'])
        self.fl('update', 'apply', '--to', '9.2.0')  # the owner's decision
        self.assertEqual(self.pin(), '9.2.0'); self.assertEqual(self.cache()['previous'], '9.1.0')

    def test_patch_and_minor_together(self):
        self.use('both')
        out = self.auto()
        self.assertEqual(sorted(out['installed']), ['9.1.1', '9.2.0'])
        self.assertEqual((self.pin(), self.current()), ('9.1.1', '9.1.1'))  # the patch moved, the minor did not
        self.assertTrue(self.cache()['needs_consent'])

    def test_install_mode_keeps_the_pin(self):
        self.fl('update', 'auto', 'install')
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertNotIn('repin', out)
        self.assertEqual(self.pin(), '9.1.0'); self.assertTrue(self.cache()['available'])

    def test_opt_outs_change_nothing(self):
        before = self.engines()
        self.assertEqual(json.loads(self.fl('update', 'auto', 'off').stdout)['effective'], 'off')
        cfg = json.loads((self.root / '.axonloop/config/environment.json').read_text(encoding='utf-8')); self.assertEqual(cfg['update'], {'auto': 'off'})
        self.assertIn('update.auto', self.auto()['skipped'])
        self.fl('update', 'auto', 'patch')
        self.assertIn('AXONLOOP_NO_AUTO_UPDATE', self.auto(env=self.env(AXONLOOP_NO_AUTO_UPDATE='1'))['skipped'])
        self.assertIn('CI', self.auto(env=self.env(CI='true'))['skipped'])
        (self.home / 'config.json').write_text(json.dumps({'auto_update': False}), encoding='utf-8')
        self.assertIn('config.json', self.auto()['skipped'])
        self.assertEqual((self.engines(), self.pin()), (before, '9.1.0'))
        self.assertFalse((self.root / '.axonloop/runtime/update.json').exists())
        self.assertNotEqual(self.fl('update', 'auto', 'sometimes', check=False).returncode, 0)

    def test_vendored_and_dev_engines_never_update(self):
        self.fl('vendor')
        out = self.auto(); self.assertIn('vendored', out['skipped']); self.assertEqual(self.engines(), ['9.1.0'])
        shutil.rmtree(self.root / '.axonloop/engine')
        (self.root / 'src/axonloop').mkdir(parents=True); (self.root / 'src/axonloop/cli.py').write_text('', encoding='utf-8')  # looks like the AxonLoop repo
        out = self.auto(); self.assertIn('source checkout', out['skipped']); self.assertEqual((self.engines(), self.pin()), (['9.1.0'], '9.1.0'))

    def test_live_lease_defers_the_repin_until_it_is_released(self):
        (self.root / 'profile.json').write_text(json.dumps({'name': 'T', 'scope': 'demo', 'stack': ['Python']}), encoding='utf-8')
        self.fl('project', 'onboard', self.root / 'profile.json')
        (self.root / 'tasks.json').write_text(json.dumps([{'id': 'A-1', 'title': 'Build', 'acceptance': ['done'], 'files': ['src/']}]), encoding='utf-8')
        self.fl('project', 'import', self.root / 'tasks.json')
        lease = json.loads(self.fl('project', 'claim', 'A-1', 'w1').stdout)['lease']
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertEqual(out['pending_repin'], '9.1.1'); self.assertIn('A-1', out['pending_reason'])
        self.assertEqual(self.pin(), '9.1.0'); self.assertEqual(self.cache()['pending_repin'], '9.1.1')
        self.fl('project', 'release', 'A-1', lease, 'done for now')
        out = self.auto()  # cache is fresh, but a waiting re-pin is retried without network
        self.assertTrue(out['cached']); self.assertTrue(out['repin']['repinned'])
        self.assertEqual(self.pin(), '9.1.1'); self.assertIsNone(self.cache()['pending_repin'])

    def test_active_runner_defers_the_repin(self):
        (self.root / '.axonloop/runtime/runner').mkdir(parents=True, exist_ok=True)
        (self.root / '.axonloop/runtime/runner/runner.json').write_text(json.dumps({'supervisor_pid': os.getpid()}), encoding='utf-8')
        out = self.auto()
        self.assertEqual(out['pending_repin'], '9.1.1'); self.assertIn('runner', out['pending_reason']); self.assertEqual(self.pin(), '9.1.0')

    def test_lock_contention_and_stale_lock(self):
        lock = self.home / 'update.lock'; lock.write_text('{}', encoding='utf-8')
        out = self.auto()
        self.assertTrue(out['locked']); self.assertEqual((self.engines(), self.pin()), (['9.1.0'], '9.1.0'))
        self.assertFalse((self.root / '.axonloop/runtime/update.json').exists())  # not counted as a check: retried next session
        old = time.time() - 31 * 60; os.utime(lock, (old, old))
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertFalse(lock.exists())

    # ---- offline, cache, rejection ----

    def test_offline_is_recorded_exits_zero_and_retries_after_an_hour(self):
        self.use('patch', repo=BASE / 'missing.git')
        out = self.auto()
        self.assertTrue(out['offline']); self.assertTrue(self.cache()['offline']); self.assertEqual((self.engines(), self.pin()), (['9.1.0'], '9.1.0'))
        self.use('patch')
        self.assertTrue(self.auto()['cached'])  # still inside the hour
        c = self.cache(); c['epoch'] = time.time() - 2 * 3600; (self.root / '.axonloop/runtime/update.json').write_text(json.dumps(c), encoding='utf-8')
        out = self.auto()  # an hour later, not a day later
        self.assertEqual(out['installed'], ['9.1.1']); self.assertFalse(self.cache()['offline'])

    def test_daily_cache_makes_no_git_call(self):
        first = self.auto(); self.assertEqual(first['installed'], ['9.1.1'])
        self.use('patch', repo=BASE / 'missing.git')  # a second check would now report offline
        second = self.auto()
        self.assertTrue(second['cached']); self.assertFalse(second['offline']); self.assertFalse(self.cache()['offline'])
        self.assertFalse(self.auto('--force').get('installed'))  # --force asks again: unreachable now
        self.assertTrue(self.cache()['offline'])

    def test_version_mismatch_is_rejected_and_leaves_nothing(self):
        self.use('mismatch')
        out = self.auto()
        self.assertIn('9.1.1', out['rejected']); self.assertIn('VERSION', out['rejected']['9.1.1'])
        self.assertEqual((self.engines(), self.pin()), (['9.1.0'], '9.1.0'))
        for v in ('9.1.1', '9.1.7'):
            self.assertNothingLeft(v)
        self.assertEqual(list((self.home / 'cache/staging').glob('*')), [])
        self.assertIn('9.1.1', json.loads((self.home / 'update-state.json').read_text(encoding='utf-8'))['rejected'])

    def test_non_strict_tags_are_ignored(self):
        self.use('junk')
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertEqual(self.engines(), ['9.1.0', '9.1.1'])
        self.assertEqual(self.cache()['latest'], '9.1.1'); self.assertFalse(self.cache()['needs_consent'])

    def test_update_check_reads_the_engine_source_json(self):
        """Regression: latest_from read the project's .axonloop/source.json instead of engines/<VERSION>/source.json."""
        self.use('both')
        (self.root / '.axonloop/source.json').write_text(json.dumps({'repo': str(BASE / 'missing.git'), 'source': None}), encoding='utf-8')
        out = json.loads(self.fl('update', 'check', '--force').stdout)
        self.assertEqual(out['latest'], '9.2.0'); self.assertTrue(out['available'])

    # ---- rollback ----

    def test_rollback_returns_to_previous_and_blocks_the_version(self):
        self.auto(); self.assertEqual(self.pin(), '9.1.1')
        out = json.loads(self.fl('update', 'rollback').stdout)
        self.assertEqual((out['from'], out['to']), ('9.1.1', '9.1.0')); self.assertEqual(self.pin(), '9.1.0')
        self.assertIn('9.1.1', self.cache()['blocked_versions'])
        self.auto('--force'); self.assertEqual(self.pin(), '9.1.0')  # the owner's rollback is not undone by the next check
        self.assertEqual(self.fl('update', 'rollback', check=False).returncode, 0)  # previous is now 9.1.1 (the version we left)

    def test_rollback_without_history_fails_cleanly(self):
        r = self.fl('update', 'rollback', check=False)
        self.assertEqual(r.returncode, 1); self.assertFalse(json.loads(r.stdout)['ok'])

    def test_failing_doctor_after_repin_rolls_back_and_blocks(self):
        self.use('baddoctor')
        out = self.auto()
        self.assertEqual(out['installed'], ['9.1.1']); self.assertTrue(out['repin']['rolled_back']); self.assertFalse(out['repin']['repinned'])
        self.assertEqual(self.pin(), '9.1.0'); self.assertIn('9.1.1', self.cache()['blocked_versions'])
        self.assertIn('9.1.1', self.engines())  # stays installed, just not chosen
        self.auto('--force'); self.assertEqual(self.pin(), '9.1.0')

    # ---- prune and wiring ----

    def test_prune_keeps_the_rollback_target_for_14_days(self):
        self.auto()  # pin 9.1.1, previous 9.1.0
        env = support.dev_env(AXONLOOP_HOME=str(self.home))
        out = json.loads(support.dev('setup', '--prune', env=env).stdout)
        kept = {k['version']: k['reasons'] for k in out['kept']}
        self.assertIn('9.1.0', kept); self.assertTrue(any('rollback' in r for r in kept['9.1.0']))
        c = self.cache(); c['previous_at'] = time.time() - 15 * 86400; (self.root / '.axonloop/runtime/update.json').write_text(json.dumps(c), encoding='utf-8')
        out = json.loads(support.dev('setup', '--prune', env=env).stdout)
        self.assertIn('9.1.0', out['pruned'])

    def test_prune_removes_an_old_engine_with_a_read_only_file(self):
        self.auto()  # pin 9.1.1, previous 9.1.0
        c = self.cache(); c['previous_at'] = time.time() - 15 * 86400; (self.root / '.axonloop/runtime/update.json').write_text(json.dumps(c), encoding='utf-8')
        old = self.home / 'engines/9.1.0/axonloop/cli.py'
        os.chmod(old, stat.S_IREAD)  # read-only files (git objects on Windows) used to make rmtree raise and fail the whole setup
        out = json.loads(support.dev('setup', '--prune', env=support.dev_env(AXONLOOP_HOME=str(self.home))).stdout)
        self.assertIn('9.1.0', out['pruned']); self.assertNotIn('9.1.0', self.engines())

    def test_setup_keep_current_never_crosses_a_minor(self):
        (self.home / 'engines/current.txt').write_text('9.1.0\n', encoding='utf-8')
        # engine.move_current is what `setup --keep-current` uses: this engine (0.6.x) is a different minor from 9.1.0
        env = support.dev_env(AXONLOOP_HOME=str(self.home))
        support.dev('setup', '--keep-current', env=env)
        self.assertEqual(self.current(), '9.1.0'); self.assertIn(support.VERSION, self.engines())
        support.dev('setup', env=env)
        self.assertEqual(self.current(), support.VERSION)

    def test_hook_and_global_launcher_call_auto_run(self):
        hook = (support.ENGINE / 'integrations/claude/hooks/lifecycle.py').read_text(encoding='utf-8')
        self.assertIn("'update', 'auto-run'", hook); self.assertNotIn("'update', 'check')", hook)
        self.assertIn("'auto-run', '--machine'", (support.ENGINE / 'launcher/global.py').read_text(encoding='utf-8'))

    def test_machine_run_installs_only(self):
        code = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
        r = subprocess.run([sys.executable, '-c', code, str(self.home / 'engines/9.1.0'), 'update', 'auto-run', '--machine'], cwd=self.tmp, env=self.env(), capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual((out['scope'], out['mode'], out['installed']), ('machine', 'install', ['9.1.1']))
        self.assertEqual(self.pin(), '9.1.0'); self.assertEqual(self.current(), '9.1.1')
        st = json.loads((self.home / 'update-state.json').read_text(encoding='utf-8')); self.assertGreater(st['epoch'], 0)


if __name__ == '__main__':
    unittest.main()
