"""Automatic engine updates: fetch, install, lock and state. `update auto-run` (scripts/update.py) calls run().

Policy (see docs/INSTALL.md "Automatic updates"):
  channel   engines/<v>/source.json `channel`: git (setup from a clone) updates fully; pip-git and pypi only report; vendored
            projects (.axonloop/engine/) and an engine running from a source checkout (dev) never update.
  source    code comes only from the `repo` recorded by setup, never from config or arguments. Tags must be strict vX.Y.Z.
  modes     off | install (new versions side by side) | patch (also re-pin the project to a newer patch of its own minor).
            A new minor or major is installed but waits for `update apply` (needs_consent). current.txt never crosses a minor.
  offline   20 s git timeouts, every error swallowed, retry in 1 h instead of 24 h. Never raises, never blocks.
State: project .axonloop/runtime/update.json, machine $AXONLOOP_HOME/update-state.json, lock $AXONLOOP_HOME/update.lock.
"""
import json, os, re, shutil, stat, subprocess, sys, time
from pathlib import Path
from axonloop.core import harness
from axonloop.paths import ENGINE, VERSION, ROOT, P, home, boot_argv, cli_env

DAY, HOUR, STALE_LOCK = 24 * 3600, 3600, 30 * 60
GIT_TIMEOUT, CLONE_TIMEOUT = 20, 90
TAG = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')
MODES = ('off', 'install', 'patch')
GIT_ENV = {'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:git:http:https:ssh'}


def vt(v):
    return harness.vtuple(v)


def minor(v):
    return vt(v)[:2]


def now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def truthy(v):
    return str(v or '').strip().lower() not in ('', '0', 'false', 'no', 'off')


def state_file():
    return home() / 'update-state.json'


def lock_file():
    return home() / 'update.lock'


def cache_file():
    return P / 'runtime/update.json'


# ---- policy -------------------------------------------------------------------------------------------------

def effective_mode(machine=False):
    """(mode, why_off). Order: env opt-outs, machine config, project key."""
    if truthy(os.environ.get('AXONLOOP_NO_AUTO_UPDATE')):
        return 'off', 'AXONLOOP_NO_AUTO_UPDATE is set'
    if truthy(os.environ.get('CI')):
        return 'off', 'CI is set'
    cfg = harness.load_json(home() / 'config.json')
    m = cfg.get('auto_update') if isinstance(cfg, dict) else None
    if m is False or (isinstance(m, str) and m.strip().lower() in ('off', 'false', '0', 'no')):
        return 'off', 'auto_update is off in ' + str(home() / 'config.json')
    cap = m.strip().lower() if isinstance(m, str) and m.strip().lower() in ('install', 'patch') else None
    if machine:
        return 'install', ''
    env = harness.load_json(P / 'config/environment.json')
    u = env.get('update') if isinstance(env, dict) else None
    val = u.get('auto') if isinstance(u, dict) else None
    mode = val.strip().lower() if isinstance(val, str) and val.strip().lower() in MODES else 'patch'
    if mode == 'off':
        return 'off', 'update.auto is off in .axonloop/config/environment.json'
    return ('install' if cap == 'install' else mode), ''


def source_info():
    """What setup recorded for the running engine: engines/<VERSION>/source.json (not the project's .axonloop/source.json)."""
    for f in (home() / 'engines' / VERSION / 'source.json', ENGINE.parent / 'source.json'):
        d = harness.load_json(f)
        if isinstance(d, dict) and d:
            return d
    return {}


def channel(machine=False):
    if not machine and (P / 'engine/axonloop/cli.py').is_file():
        return 'vendored'
    if (not machine and harness.is_source_repo(ROOT)) or (ENGINE.parent.name == 'src' and (ENGINE.parent.parent / 'pyproject.toml').is_file()):
        return 'dev'
    info = source_info()
    if info.get('channel') in ('git', 'pip-git', 'pypi'):
        return info['channel']
    if info.get('repo'):
        return 'git'
    if any(p in ('site-packages', 'dist-packages') for p in ENGINE.parts):
        return 'pypi'
    return 'unknown'


def installed():
    out = []
    for e in (home() / 'engines').glob('*/axonloop'):
        if not e.parent.name.startswith('.') and (e / 'cli.py').is_file() and re.fullmatch(r'\d+\.\d+\.\d+', e.parent.name):
            out.append(e.parent.name)
    return sorted(out, key=vt)


def current_txt():
    try:
        return (home() / 'engines/current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


# ---- state and lock -----------------------------------------------------------------------------------------

def load_state():
    d = harness.load_json(state_file())
    return d if isinstance(d, dict) else {}


def save_state(**kw):
    try:
        harness.write_json(state_file(), {**load_state(), **kw})
    except OSError:
        pass


def read_cache(machine=False):
    d = harness.load_json(state_file() if machine else cache_file())
    return d if isinstance(d, dict) else {}


def save_cache(machine=False, **kw):
    f = state_file() if machine else cache_file()
    try:
        d = harness.load_json(f)
        harness.write_json(f, {**(d if isinstance(d, dict) else {}), **kw})
    except OSError:
        pass


def record_previous(version):
    """Remember the pin we are leaving, for `update rollback` and the 14-day prune guard."""
    if version:
        save_cache(previous=version, previous_at=time.time())


def block(version, reason):
    c = read_cache()
    save_cache(blocked_versions=sorted(set(c.get('blocked_versions', [])) | {version}, key=vt), blocked_reason={**c.get('blocked_reason', {}), version: reason})


def lock_held():
    try:
        return time.time() - lock_file().stat().st_mtime < STALE_LOCK
    except OSError:
        return False


def acquire():
    f = lock_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    for _ in range(2):
        try:
            fd = os.open(str(f), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({'pid': os.getpid(), 'at': time.time()}).encode()); os.close(fd)
            return True
        except FileExistsError:
            if lock_held():
                return False
            try:
                f.unlink()  # stale: its owner is long gone
            except OSError:
                return False
        except OSError:
            return False
    return False


def release():
    try:
        lock_file().unlink()
    except OSError:
        pass


def _rm(path):
    def onerr(fn, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE); fn(p)
        except OSError:
            pass
    if Path(path).exists():
        shutil.rmtree(path, onerror=onerr)


def alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        if os.name == 'nt':  # os.kill would terminate the process on Windows
            r = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True, timeout=20)
            return str(pid) in r.stdout
        os.kill(pid, 0)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def busy_reason():
    """Why a re-pin must wait, or ''. Checked: update.lock, live task leases, runner, dashboard/hub server."""
    if lock_held():
        return 'update.lock held'
    try:
        from axonloop.core.task_manager import read
        live = sorted(t['id'] for t in read()['tasks'].values() if t.get('status') == 'running' and t.get('lease'))
        if live:
            return 'live task lease: ' + ', '.join(live[:3])
    except Exception as e:
        return 'plan could not be read (%s: %s)' % (type(e).__name__, str(e)[:120])
    for rel, what in (('runtime/runner/runner.json', 'runner'), ('runtime/dashboard.json', 'dashboard/hub')):
        d = harness.load_json(P / rel)
        if isinstance(d, dict) and alive(d.get('supervisor_pid') or d.get('pid')):
            return what + ' active'
    return ''


# ---- git ----------------------------------------------------------------------------------------------------

def safe_repo(repo):
    return isinstance(repo, str) and bool(repo.strip()) and not repo.startswith('-')


def _git(args, timeout):
    try:
        return subprocess.run(['git', *args], capture_output=True, text=True, timeout=timeout, env={**os.environ, **GIT_ENV})
    except (OSError, subprocess.SubprocessError):
        return None


def ls_remote(repo):
    """{tag: commit sha} for strict vX.Y.Z tags, or None when the remote cannot be reached."""
    if not safe_repo(repo):
        return None
    r = _git(['ls-remote', '--tags', '--', repo], GIT_TIMEOUT)
    if r is None or r.returncode:
        return None
    tags = {}
    for line in r.stdout.splitlines():
        sha, _, ref = line.partition('\t')
        if not ref.startswith('refs/tags/'):
            continue
        name = ref[len('refs/tags/'):]
        peeled = name.endswith('^{}')
        name = name[:-3] if peeled else name
        if TAG.match(name) and (peeled or name not in tags):
            tags[name] = sha.strip()
    return tags


def install_version(repo, version, sha):
    """Clone vX.Y.Z, verify it, install it side by side. Returns {'ok': True} or {'ok': False, 'reason', 'offline'?}.
    Nothing is left behind on failure: no staging clone, no engines/<version>."""
    stage = home() / 'cache/staging' / version
    final = home() / 'engines' / version
    existed = final.exists()
    _rm(stage)
    try:
        stage.parent.mkdir(parents=True, exist_ok=True)
        r = _git(['clone', '--depth', '1', '--branch', 'v' + version, '--', repo, str(stage)], CLONE_TIMEOUT)
        if r is None or r.returncode:
            return {'ok': False, 'reason': 'clone failed', 'offline': True}
        h = _git(['-C', str(stage), 'rev-parse', 'HEAD'], GIT_TIMEOUT)
        head = h.stdout.strip() if h and h.returncode == 0 else ''
        if not sha or head != sha:
            return {'ok': False, 'reason': f'HEAD {head[:10]} differs from the tag commit {str(sha)[:10]}'}
        try:
            declared = (stage / 'src/axonloop/VERSION').read_text(encoding='utf-8').strip()
        except OSError:
            declared = ''
        if declared != version:
            return {'ok': False, 'reason': f'src/axonloop/VERSION says {declared or "nothing"}, tag says {version}'}
        env = {k: v for k, v in os.environ.items() if k != 'AXONLOOP_PROJECT'}
        env.update(PYTHONPATH=str(stage / 'src'), AXONLOOP_HOME=str(home()))
        # --prune: the engine a project is pinned to, and the rollback target, stay installed
        s = subprocess.run([sys.executable, '-m', 'axonloop', 'setup', '--keep-current', '--prune'], cwd=str(stage), env=env, capture_output=True, text=True, timeout=180)
        eng = final / 'axonloop'
        if s.returncode or not (eng / 'cli.py').is_file() or harness.version(eng) != version:
            return {'ok': False, 'reason': 'setup failed: ' + (s.stderr or s.stdout)[-200:]}
        base = source_info()
        harness.write_json(final / 'source.json', {'source': base.get('source'), 'repo': repo, 'version': version, 'channel': 'git',
                                                   'tag_sha': sha, 'auto_installed': True, 'installed_at': now_iso()})
        return {'ok': True}
    except (OSError, subprocess.SubprocessError) as exc:
        return {'ok': False, 'reason': type(exc).__name__ + ': ' + str(exc)[-160:]}
    finally:
        _rm(stage)
        try:
            if not existed and not (final / 'axonloop/cli.py').is_file():
                _rm(final)
            for t in (home() / 'engines').glob('.tmp-' + version + '-*'):
                _rm(t)
        except OSError:
            pass


# ---- re-pin -------------------------------------------------------------------------------------------------

def doctor_ok():
    fl = next((P / n for n in ('axonloop.py', 'fl.py') if (P / n).is_file()), None)
    if fl is None:
        return True
    try:
        return subprocess.run([sys.executable, str(fl), 'doctor'], cwd=str(ROOT), env=cli_env(), capture_output=True, text=True, timeout=180).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True  # cannot tell: not a reason to roll back


def apply_to(version):
    try:
        r = subprocess.run([*boot_argv(), 'update', 'apply', '--to', version], cwd=str(ROOT), env=cli_env(), capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and harness.version(ROOT) == version


def repin_target(pin, blocked):
    """Newest installed engine of the pin's own major.minor that is newer than the pin."""
    c = [v for v in installed() if minor(v) == minor(pin) and vt(v) > vt(pin) and v not in blocked]
    return max(c, key=vt) if c else None


def repin(target):
    """Move the project to an installed newer patch through `update apply` (never commits). Rolls back if doctor breaks."""
    prev = harness.version(ROOT)
    record_previous(prev)
    healthy = doctor_ok()
    if not apply_to(target):
        if harness.version(ROOT) != prev:
            apply_to(prev)
        block(target, 'update apply failed')
        return {'repinned': False, 'error': 'update apply failed', 'blocked': target}
    if healthy and not doctor_ok():
        back = apply_to(prev)
        block(target, 'doctor failed after re-pin')
        save_cache(previous=None, previous_at=None)
        return {'repinned': False, 'rolled_back': back, 'blocked': target, 'reason': 'doctor failed after re-pin'}
    return {'repinned': True, 'from': prev, 'to': target}


def repin_step(out, mode):
    """Patch mode: re-pin to a newer installed patch unless the project is busy (then remember it as pending_repin)."""
    cache = read_cache()
    pin = harness.version(ROOT)
    target = repin_target(pin, set(cache.get('blocked_versions', []))) if pin else None
    if not target:
        if cache.get('pending_repin'):
            save_cache(pending_repin=None, pending_reason=None)
        return
    why = busy_reason()
    if why:
        save_cache(pending_repin=target, pending_reason=why)
        out['pending_repin'] = target; out['pending_reason'] = why
        return
    res = repin(target)
    out['repin'] = res
    if res.get('repinned'):
        try:
            out['adapt_request'] = write_adapt_request(res.get('from'), res.get('to'))['instruction']
        except OSError:
            pass
    save_cache(pending_repin=None, pending_reason=None)


# ---- adapter request ----------------------------------------------------------------------------------------

ADAPT_INSTRUCTION = 'use the update-adapter agent on .axonloop/runtime/update/*'


def write_adapt_request(frm=None, to=None):
    """Write runtime/update/adapt-request.json (the trigger for the update-adapter agent) and return it."""
    c = read_cache()
    req = {'requested_at': now_iso(), 'instruction': ADAPT_INSTRUCTION, 'from': frm or c.get('previous') or c.get('current'),
           'to': to or harness.version(ROOT), 'changelog': '.axonloop/runtime/update.json',
           'stage': '.axonloop/runtime/update', 'report': '.axonloop/runtime/update/adaptation-report.md', 'agent': 'update-adapter'}
    harness.write_json(P / 'runtime/update/adapt-request.json', req)
    return req


# ---- the daily run ------------------------------------------------------------------------------------------

def run(machine=False, force=False):
    """The whole automatic update. Never raises: errors are recorded and swallowed."""
    try:
        return _run(machine, force)
    except Exception as exc:
        err = type(exc).__name__ + ': ' + str(exc)[:200]
        try:
            save_cache(machine, last_error=err)
        except Exception:
            pass
        return {'error': err}


def _run(machine, force):
    mode, why = effective_mode(machine)
    ch = channel(machine)
    out = {'scope': 'machine' if machine else 'project', 'mode': mode, 'channel': ch}
    if mode == 'off':
        out['skipped'] = why
        return out
    if ch in ('vendored', 'dev'):
        out['skipped'] = 'vendored engine: never updated automatically' if ch == 'vendored' else 'engine runs from a source checkout: never updated automatically'
        return out
    cache = read_cache(machine)
    now = time.time()
    if not machine and mode == 'patch' and cache.get('pending_repin'):
        repin_step(out, mode)  # no network: a version we already hold was waiting for a quiet moment
        cache = read_cache(machine)
    if not force and now - float(cache.get('epoch') or 0) < (HOUR if cache.get('offline') else DAY):
        out['cached'] = True
        out['offline'] = bool(cache.get('offline'))
        return out
    info = source_info(); repo = info.get('repo')
    if ch not in ('git', 'pip-git') or not safe_repo(repo):
        out['skipped'] = ('pypi channel: not checked automatically, upgrade with pip' if ch == 'pypi'
                          else 'no update source recorded for this engine (run `axonloop setup` from a git clone)')
        return out
    tags = ls_remote(repo)
    if tags is None:
        save_cache(machine, epoch=now, checked_at=now_iso(), offline=True, channel=ch, auto=mode)
        out['offline'] = True
        return out
    pin = (current_txt() or VERSION) if machine else (harness.version(ROOT) or VERSION)
    versions = sorted((t[1:] for t in tags), key=vt)
    newest = versions[-1] if versions else None
    if ch == 'pip-git':
        save_cache(machine, epoch=now, checked_at=now_iso(), offline=False, channel=ch, auto=mode, current=pin, latest=newest or pin, source=repo,
                   available=bool(newest) and vt(newest) > vt(pin), needs_consent=False)
        out.update(available=bool(newest) and vt(newest) > vt(pin), latest=newest, note='pip-git channel: new versions are reported only; upgrade with pip')
        return out
    have = installed()
    blocked = set(cache.get('blocked_versions', [])) if not machine else set()
    rejected = load_state().get('rejected', {})
    want = []
    if newest and vt(newest) > max((vt(h) for h in have), default=()):
        want.append(newest)
    same = [v for v in versions if minor(v) == minor(pin)]
    if same and vt(same[-1]) > max((vt(h) for h in have if minor(h) == minor(pin)), default=()) and same[-1] not in want:
        want.append(same[-1])
    want = [v for v in want if v not in blocked and (rejected.get(v) or {}).get('sha') != tags['v' + v]]
    done, bad = [], {}
    offline = False
    if want:
        if not acquire():
            out['locked'] = True  # someone else is updating: try again next time
            return out
        try:
            for v in sorted(want, key=vt):
                r = install_version(repo, v, tags['v' + v])
                if r['ok']:
                    done.append(v)
                elif r.get('offline'):
                    offline = True
                    break
                else:
                    bad[v] = {'sha': tags['v' + v], 'reason': r['reason']}
        finally:
            release()
    if bad:
        save_state(rejected={**rejected, **bad})
        out['rejected'] = {v: b['reason'] for v, b in bad.items()}
    if done:
        out['installed'] = done
    if offline:
        save_cache(machine, epoch=now, checked_at=now_iso(), offline=True, channel=ch, auto=mode)
        out['offline'] = True
        return out
    if not machine and mode == 'patch':
        repin_step(out, mode)
    pin = (current_txt() or VERSION) if machine else (harness.version(ROOT) or pin)
    latest = newest if newest and vt(newest) > vt(pin) else pin
    avail = vt(latest) > vt(pin)
    cache = read_cache(machine)
    save_cache(machine, epoch=now, checked_at=now_iso(), offline=False, channel=ch, auto=mode, current=pin, latest=latest, source=repo, available=avail,
               needs_consent=avail and minor(latest) != minor(pin), installed=installed(), last_error=None)
    if not machine:
        save_state(checked_at=now_iso())
    out.update(current=pin, latest=latest, available=avail, needs_consent=avail and minor(latest) != minor(pin))
    return out


def status(machine=False):
    mode, why = effective_mode(machine)
    c = read_cache(machine)
    return {'mode': mode, 'off_reason': why or None, 'channel': channel(machine), 'engine': VERSION, 'pinned': None if machine else harness.version(ROOT),
            'current_txt': current_txt(), 'installed': installed(), 'update': {k: c.get(k) for k in (
                'checked_at', 'current', 'latest', 'available', 'needs_consent', 'offline', 'pending_repin', 'pending_reason', 'previous', 'blocked_versions', 'last_error')},
            'busy': busy_reason() if not machine else None, 'lock_held': lock_held(), 'rejected': sorted(load_state().get('rejected', {}))}


def rollback():
    """Re-pin to the version before the last re-pin and keep automatic updates from choosing the version we leave."""
    c = read_cache()
    prev = c.get('previous'); cur = harness.version(ROOT)
    if not prev or prev == cur:
        return {'ok': False, 'error': 'No previous version recorded for this project'}
    if prev not in installed():
        return {'ok': False, 'error': f'AxonLoop {prev} is no longer installed (setup --prune removed it?). Install it again, then retry.'}
    if not apply_to(prev):
        return {'ok': False, 'error': f'update apply --to {prev} failed'}
    block(cur, 'rolled back by the owner')
    save_cache(previous=cur, previous_at=time.time(), pending_repin=None, pending_reason=None)
    return {'ok': True, 'from': cur, 'to': prev, 'blocked': cur}
