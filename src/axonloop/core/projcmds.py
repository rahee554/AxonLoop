"""The commands a project has and what is needed to run them: detect, check, speed up, run, and fix what stops them.

Static analysis only: manifests and lock files are read, project code is never executed to find a command. `run` executes only commands
this module detected (or the owner listed in .axonloop/config/commands.json), never free text. When a run fails, the output is matched against
the blocker playbook (core/blockers.py): a safe fix is applied and the command retried once; anything that needs a person becomes one precise
`owner_needed` note instead of a loop. Used by `axonloop commands ...` and, in autonomous mode, by the session-start hook (brief).
"""
import json, os, re, shutil, socket, subprocess, time
from pathlib import Path
from axonloop.core import blockers, envtools, textfiles as tf

SKIP = {'.git', 'node_modules', 'vendor', 'target', 'dist', 'build', '.venv', 'venv', '__pycache__', '.idea', '.next', 'coverage', '.axonloop', '.claude'}
MANIFESTS = ('artisan', 'composer.json', 'Cargo.toml', 'package.json', 'go.mod', 'pyproject.toml', 'requirements.txt')
TIMEOUT = {'test': 1800, 'build': 1800, 'install': 900, 'check': 600, 'lint': 600, 'format': 300, 'mutate': 300}
MASK = re.compile(r'((?:SECRET|TOKEN|PASSWORD|PASSWD|PWD(?![a-z])|PASS(?![a-z])|PRIVATE|API[_-]?KEY|APP_KEY|_KEY|CREDENTIAL|SALT|DSN|AUTHORIZATION)[A-Z0-9_-]*["\'\]]*\s*(?:=>|[=:])\s*)(?:"[^"]*"|\'[^\']*\'|[^\s"\',}]+)', re.I)
MASK_BEARER = re.compile(r'((?:Bearer|Basic)\s+)[A-Za-z0-9._~+/=-]{8,}', re.I)
MASK_URL = re.compile(r'(://[^:/\s@]*:)[^@\s]+(@)')


def _read(p):
    try:
        return Path(p).read_text(encoding='utf-8-sig', errors='replace')
    except OSError:
        return ''


def _json(p):
    try:
        d = json.loads(_read(p) or '{}')
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def units(root, depth=3):
    """Folders that hold a project manifest: [{dir, kind}]. laravel > php, rust, node, go, python; a folder may be several (e.g. laravel + node)."""
    root = Path(root)
    out = []
    for cur, dirs, names in os.walk(root, followlinks=False):
        rel = Path(cur).relative_to(root)
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith('.') and not (Path(cur) / d).is_symlink()) if len(rel.parts) < depth else []
        have = set(names)
        d = rel.as_posix()
        if 'artisan' in have and 'composer.json' in have:
            out.append({'dir': d, 'kind': 'laravel'})
        elif 'composer.json' in have:
            out.append({'dir': d, 'kind': 'php'})
        if 'Cargo.toml' in have and (rel == Path('.') or 'workspace' in _read(Path(cur) / 'Cargo.toml') or not any(u['kind'] == 'rust' and d.startswith(u['dir'] + '/') for u in out)):
            out.append({'dir': d, 'kind': 'rust'})
        if 'package.json' in have:
            out.append({'dir': d, 'kind': 'node'})
        if 'go.mod' in have:
            out.append({'dir': d, 'kind': 'go'})
        if 'pyproject.toml' in have or 'requirements.txt' in have:
            out.append({'dir': d, 'kind': 'python'})
        if len(out) > 40:
            break
    return out


def _pm(d):
    for lock, pm in (('pnpm-lock.yaml', 'pnpm'), ('yarn.lock', 'yarn'), ('bun.lockb', 'bun'), ('bun.lock', 'bun')):
        if (d / lock).is_file():
            return pm
    return 'npm'


def _cmd(id_, unit, argv, kind, why, **extra):
    return {'id': id_, 'unit': unit['dir'], 'stack': unit['kind'], 'argv': argv, 'kind': kind, 'why': why, **extra}


def detect(root):
    """Every command found: [{id, unit, argv, kind (read|test|build|install|mutate), why}], with owner overrides applied."""
    root = Path(root)
    cmds = []
    for u in units(root):
        d = root / u['dir']
        k = u['kind']
        if k in ('laravel', 'php'):
            lock = (d / 'composer.lock').is_file()
            cmds.append(_cmd('install', u, ['composer', 'install', '--no-interaction', '--prefer-dist'] if lock else ['composer', 'install', '--no-interaction'], 'install', 'PHP dependencies'))
            comp = _json(d / 'composer.json')
            scripts = comp.get('scripts', {}) if isinstance(comp.get('scripts'), dict) else {}
            if k == 'laravel':
                par = (d / 'vendor/brianium/paratest').is_dir() or 'brianium/paratest' in _read(d / 'composer.lock')
                cmds.append(_cmd('test', u, ['php', 'artisan', 'test'] + (['--parallel'] if par else []), 'test', 'Laravel tests' + (' in parallel' if par else '')))
                cmds.append(_cmd('clear-cache', u, ['php', 'artisan', 'optimize:clear'], 'mutate', 'forget cached config, routes and views (a stale config cache ignores .env)'))
            elif 'test' in scripts:
                cmds.append(_cmd('test', u, ['composer', 'run', 'test'], 'test', 'composer script test'))
            elif (d / 'vendor/bin/phpunit').is_file() or (d / 'phpunit.xml').is_file():
                cmds.append(_cmd('test', u, ['php', 'vendor/bin/phpunit'], 'test', 'PHPUnit'))
            if (d / 'vendor/bin/pint').is_file() or 'laravel/pint' in _read(d / 'composer.json'):
                cmds.append(_cmd('lint', u, ['php', 'vendor/bin/pint', '--test'], 'read', 'Laravel Pint, check only'))
                cmds.append(_cmd('format', u, ['php', 'vendor/bin/pint'], 'mutate', 'Laravel Pint, rewrite files'))
            if (d / 'vendor/bin/phpstan').is_file() or 'phpstan' in _read(d / 'composer.json') or 'larastan' in _read(d / 'composer.json'):
                cmds.append(_cmd('analyse', u, ['php', 'vendor/bin/phpstan', 'analyse', '--no-progress', '--memory-limit=1G'], 'read', 'PHPStan'))
        elif k == 'rust':
            nextest = bool(blockers.tool_path('cargo-nextest'))
            cmds.append(_cmd('install', u, ['cargo', 'fetch'], 'install', 'fetch Rust dependencies'))
            cmds.append(_cmd('check', u, ['cargo', 'check', '--workspace', '--all-targets'], 'read', 'type-check without building (the fast edit loop)'))
            cmds.append(_cmd('test', u, ['cargo', 'nextest', 'run', '--workspace'] if nextest else ['cargo', 'test', '--workspace'], 'test', 'Rust tests' + (' with nextest' if nextest else '')))
            cmds.append(_cmd('lint', u, ['cargo', 'clippy', '--workspace', '--all-targets'], 'read', 'clippy'))
            cmds.append(_cmd('format-check', u, ['cargo', 'fmt', '--all', '--', '--check'], 'read', 'rustfmt, check only'))
            cmds.append(_cmd('format', u, ['cargo', 'fmt', '--all'], 'mutate', 'rustfmt, rewrite files'))
            cmds.append(_cmd('build', u, ['cargo', 'build', '--workspace'], 'build', 'debug build'))
        elif k == 'node':
            pm = _pm(d)
            lock = {'npm': 'package-lock.json', 'pnpm': 'pnpm-lock.yaml', 'yarn': 'yarn.lock', 'bun': 'bun.lockb'}[pm]
            ci = {'npm': ['npm', 'ci', '--prefer-offline', '--no-audit', '--no-fund'], 'pnpm': ['pnpm', 'install', '--frozen-lockfile', '--prefer-offline'],
                  'yarn': ['yarn', 'install', '--frozen-lockfile'], 'bun': ['bun', 'install', '--frozen-lockfile']}[pm]
            cmds.append(_cmd('install', u, ci if (d / lock).is_file() else [pm, 'install'], 'install', 'JavaScript dependencies'))
            scripts = _json(d / 'package.json').get('scripts', {})
            for name, kind in (('test', 'test'), ('lint', 'read'), ('typecheck', 'read'), ('build', 'build'), ('format', 'mutate')):
                if isinstance(scripts, dict) and name in scripts:
                    cmds.append(_cmd(name, u, [pm, 'test'] if name == 'test' and pm == 'npm' else [pm, 'run', name], kind, f'package.json script {name}'))
        elif k == 'go':
            cmds += [_cmd('build', u, ['go', 'build', './...'], 'build', 'build all packages'), _cmd('lint', u, ['go', 'vet', './...'], 'read', 'go vet'),
                     _cmd('test', u, ['go', 'test', './...'], 'test', 'Go tests')]
        elif k == 'python':
            py = _read(d / 'pyproject.toml')
            if (d / 'tests').is_dir() or (d / 'test').is_dir():
                pytest = 'pytest' in py or (d / 'conftest.py').is_file() or (d / 'pytest.ini').is_file()
                cmds.append(_cmd('test', u, ['python', '-m', 'pytest', '-q'] if pytest else ['python', '-m', 'unittest', 'discover', '-s', 'tests' if (d / 'tests').is_dir() else 'test'], 'test', 'Python tests'))
            if '[tool.ruff' in py:
                cmds.append(_cmd('lint', u, ['ruff', 'check', '.'], 'read', 'ruff'))
    over = _json(root / '.axonloop/config/commands.json').get('commands', {})
    if isinstance(over, dict):
        for c in cmds:
            a = over.get(c['unit'] + ':' + c['id']) or over.get(c['id'])
            if isinstance(a, list) and a and all(isinstance(x, str) for x in a):
                c['argv'], c['why'] = a, c['why'] + ' (owner override)'
    seen, out = set(), []
    for c in cmds:
        if (c['unit'], c['id']) not in seen:
            seen.add((c['unit'], c['id']))
            out.append(c)
    return out


def _tcp(host, port, wait=0.4):
    try:
        with socket.create_connection((host, int(port)), timeout=wait):
            return True
    except (OSError, ValueError):
        return False


def _services(d, kind):
    """Local database / cache servers named in .env, probed with a short TCP connect. Remote hosts are not probed."""
    if kind != 'laravel' and not (d / '.env').is_file():
        return []
    env = envtools.values(_read(d / '.env'))
    out = []
    drv = env.get('DB_CONNECTION', '')
    ports = {'mysql': 3306, 'mariadb': 3306, 'pgsql': 5432, 'sqlsrv': 1433}
    if drv in ports and env.get('DB_HOST', '127.0.0.1') in ('127.0.0.1', 'localhost', '::1', ''):
        port = env.get('DB_PORT') if re.fullmatch(r'[0-9]{1,5}', str(env.get('DB_PORT', ''))) else ports[drv]
        out.append({'name': f'{drv} database', 'port': int(port), 'up': _tcp('127.0.0.1', port), 'key': 'DB_CONNECTION'})
    if env.get('REDIS_HOST', '') in ('127.0.0.1', 'localhost') and 'redis' in (env.get('CACHE_STORE', '') + env.get('CACHE_DRIVER', '') + env.get('QUEUE_CONNECTION', '') + env.get('SESSION_DRIVER', '')):
        rp = int(env['REDIS_PORT']) if re.fullmatch(r'[0-9]{1,5}', str(env.get('REDIS_PORT', ''))) else 6379
        out.append({'name': 'redis', 'port': rp, 'up': _tcp('127.0.0.1', rp), 'key': 'REDIS_HOST'})
    return out


def _tests_use_sqlite_memory(d):
    x = re.sub(r'<!--.*?-->', '', _read(d / 'phpunit.xml') + _read(d / 'phpunit.xml.dist'), flags=re.S)
    return bool(re.search(r'DB_CONNECTION"\s+value="sqlite', x))


def check(root, cmds=None):
    """What is ready and what is still needed. Names only; no values."""
    root = Path(root)
    cmds = cmds if cmds is not None else detect(root)
    need = {}

    def add(key, what, how, auto=False, owner=False, kind='dependency', blocks=None):
        n = need.setdefault(key, {'what': what, 'how': how, 'auto': auto, 'owner': owner, 'kind': kind, 'blocks': []})
        if blocks:
            n['blocks'] += [b for b in blocks if b not in n['blocks']]

    res, svc_seen = [], {}
    for c in cmds:
        d = root / c['unit']
        k = c['stack']
        tag = f"{c['unit']}:{c['id']}"
        tool = c['argv'][0]
        path = blockers.tool_path(tool)
        row = {'id': c['id'], 'unit': c['unit'], 'argv': c['argv'], 'kind': c['kind'], 'tool': path, 'needs': []}
        if not path:
            row['needs'].append(f'{tool} not found')
            add('tool:' + tool, f'{tool} is not installed or not on PATH', f'install {tool} (axonloop environment, install grant) or fix PATH', kind='dependency', blocks=[tag])
        elif path != shutil.which(tool):
            row['tool_note'] = f'{tool} found at {path}, not on PATH: axonloop commands run uses the full path'
        if c['id'] != 'install':
            if k in ('laravel', 'php') and not (d / 'vendor').is_dir():
                row['needs'].append('vendor/ missing')
                add('install:' + c['unit'] + ':php', f"PHP dependencies missing in {c['unit']}", 'axonloop commands run install --unit ' + c['unit'], auto=True, blocks=[tag])
            if c['argv'][0] in ('npm', 'pnpm', 'yarn', 'bun') and not (d / 'node_modules').is_dir():
                row['needs'].append('node_modules/ missing')
                add('install:' + c['unit'] + ':node', f"JavaScript dependencies missing in {c['unit']}", 'axonloop commands run install --unit ' + c['unit'], auto=True, blocks=[tag])
        if k == 'laravel' and c['id'] in ('test', 'analyse', 'clear-cache'):
            try:
                st = envtools.status(d, root=root)
            except SystemExit:  # .env saved as UTF-16 (PowerShell `>`) or another non-UTF-8 encoding
                add('envenc:' + c['unit'], f".env in {c['unit']} is not UTF-8 text", 're-save it as UTF-8 (the engine will not guess at an encoding)', owner=False, blocks=[tag])
                row['needs'].append('.env is not UTF-8')
                res.append({**row, 'ready': False})
                continue
            if st['example'] and not st['exists']:
                row['needs'].append('.env missing')
                add('env:' + c['unit'], f".env missing in {c['unit']}", 'axonloop envfile sync', auto=True, blocks=[tag])
            elif st['missing'] or st.get('app_key') == 'empty':
                row['needs'].append('.env incomplete')
                add('envkeys:' + c['unit'], f".env lacks {', '.join(st['missing'][:5]) or 'APP_KEY'}", 'axonloop envfile sync', auto=True, blocks=[tag])
            if st.get('stale_config_cache'):
                add('cache:' + c['unit'], 'cached config is older than .env: the app ignores new .env values', 'axonloop commands run clear-cache --unit ' + c['unit'], auto=True, blocks=[tag])
            if c['id'] == 'test' and not _tests_use_sqlite_memory(d):
                for s in svc_seen.setdefault(c['unit'], _services(d, k)):
                    if not s['up']:
                        row['needs'].append(s['name'] + ' not reachable')
                        add('svc:' + s['name'], f"{s['name']} (port {s['port']}) is not running; tests would fail", 'start it, or run tests on SQLite in memory (axonloop commands speed lists the one-line change)', kind='external', blocks=[tag])
            if st['needs_value'] and c['id'] == 'test':
                add('secrets:' + c['unit'], 'keys without a value: ' + ', '.join(st['needs_value'][:6]), 'owner fills .env; meanwhile mock the service in tests', owner=True, kind='credentials')
        row['ready'] = not row['needs']
        res.append(row)
    free = round(shutil.disk_usage(root).free / 2**30, 1)
    if free < 1:
        add('disk', f'only {free} GiB free', 'remove reproducible build output (target/, node_modules/.cache)', kind='capacity')
    return {'commands': res, 'needed': list(need.values()), 'disk_free_gib': free, 'ready': all(r['ready'] for r in res) and bool(res)}


def _gitignore_wants(root, unit_kinds):
    want = ['.env']
    if 'laravel' in unit_kinds or 'php' in unit_kinds:
        want += ['/vendor/', '/storage/*.key']
    if 'rust' in unit_kinds:
        want += ['/target/']
    if 'node' in unit_kinds:
        want += ['node_modules/']
    text = _read(Path(root) / '.gitignore')
    have = {x.strip() for x in text.split('\n')}
    stems = {x.strip('/').lstrip('/') for x in have}
    return [w for w in want if w not in have and w.strip('/') not in stems]


def speed(root):
    """Ways to make the work faster, each with its risk: safe (applied by --apply), measure (benchmark first), tradeoff (changes behaviour)."""
    root = Path(root)
    us = units(root)
    kinds = {u['kind'] for u in us}
    out = []

    def add(id_, unit, title, why, risk, apply=None):
        out.append({'id': id_, 'unit': unit, 'title': title, 'why': why, 'risk': risk, 'apply': apply})
    miss = _gitignore_wants(root, kinds) if (root / '.git').exists() else []
    if miss:
        add('gitignore', '.', 'Keep generated folders and secrets out of git', 'untracked build output slows git status and risks committing .env or vendor/', 'safe',
            {'fileops': [{'op': 'ensure-line', 'path': '.gitignore', 'line': m} for m in miss]})
    for u in us:
        d = root / u['dir']
        if u['kind'] == 'laravel':
            comp = _json(d / 'composer.json')
            if (d / 'vendor').is_dir() and not (comp.get('config') or {}).get('optimize-autoloader'):
                add('composer-optimize', u['dir'], 'Optimised Composer autoloader', 'a class map replaces file lookups: faster tests and requests', 'safe', {'cmd': ['composer', 'dump-autoload', '-o'], 'unit': u['dir']})
            cache = d / 'bootstrap/cache/config.php'
            env = envtools.values(_read(d / '.env'))
            if cache.is_file() and env.get('APP_ENV', 'local') in ('local', 'testing', 'development', ''):
                add('clear-config-cache', u['dir'], 'Clear the cached config in development', 'config:cache freezes env(): .env edits and phpunit env values are ignored until it is cleared', 'safe',
                    {'cmd': ['php', 'artisan', 'optimize:clear'], 'unit': u['dir']})
            if (d / 'phpunit.xml').is_file() and not _tests_use_sqlite_memory(d):
                add('sqlite-memory-tests', u['dir'], 'Run tests on SQLite in memory', 'no database server needed and far faster; check that no test relies on MySQL-only SQL', 'tradeoff',
                    {'fileops': [{'op': 'insert-before', 'path': u['dir'] + '/phpunit.xml', 'anchor': '</php>', 'text': '        <env name="DB_CONNECTION" value="sqlite"/>\n        <env name="DB_DATABASE" value=":memory:"/>'}]})
            if not (d / 'vendor/brianium/paratest').is_dir() and 'brianium/paratest' not in _read(d / 'composer.lock') and 'pestphp/pest' not in _read(d / 'composer.lock') and (d / 'tests').is_dir():
                n = sum(1 for _ in (d / 'tests').rglob('*Test.php'))
                if n >= 25:
                    add('parallel-tests', u['dir'], f'Run the {n} test files in parallel', 'composer require --dev brianium/paratest, then php artisan test --parallel (cuts wall time by about the core count)', 'measure')
        elif u['kind'] == 'rust':
            cfg = d / '.cargo/config.toml'
            cfgt = _read(cfg) + _read(d / '.cargo/config')
            if not shutil.which('cargo-nextest') and not blockers.tool_path('cargo-nextest'):
                add('nextest', u['dir'], 'cargo-nextest for tests', 'runs tests in parallel processes, often 2x faster than cargo test (cargo install cargo-nextest --locked)', 'measure')
            if blockers.tool_path('sccache') and 'rustc-wrapper' not in cfgt and not os.environ.get('RUSTC_WRAPPER'):
                add('sccache', u['dir'], 'Compiler cache (sccache)', 'speeds clean and CI-style builds; it cannot cache incremental builds, so benchmark the edit loop first', 'measure',
                    {'fileops': [{'op': 'toml-set', 'path': u['dir'] + '/.cargo/config.toml', 'table': 'build', 'key': 'rustc-wrapper', 'value': '"sccache"', 'if_absent': True}]})
            if (blockers.tool_path('rust-lld') or blockers.tool_path('mold') or blockers.tool_path('lld')) and 'linker' not in cfgt and 'link-arg' not in cfgt:
                add('fast-linker', u['dir'], 'A faster linker (lld or mold)', 'linking dominates incremental rebuilds; measure with `cargo clean -p <crate>; time cargo build`', 'measure')
            if 'line-tables-only' not in cfgt and 'debug' not in cfgt:
                add('dev-debug-lines', u['dir'], 'Smaller debug info in dev builds', 'less to write and link; debuggers lose local-variable inspection', 'tradeoff',
                    {'fileops': [{'op': 'toml-set', 'path': u['dir'] + '/.cargo/config.toml', 'table': 'profile.dev', 'key': 'debug', 'value': '"line-tables-only"', 'if_absent': True}]})
    return out


def _env_for(extra=None):
    env = {**os.environ, 'COMPOSER_NO_INTERACTION': '1', 'CI': os.environ.get('CI', '1'), 'NO_COLOR': '1', 'PYTHONUNBUFFERED': '1',
           'npm_config_yes': 'true', 'GIT_TERMINAL_PROMPT': '0', 'DEBIAN_FRONTEND': 'noninteractive'}
    env.update(extra or {})
    return env


def _mask(text):
    return MASK_URL.sub(r'\1***\2', MASK.sub(r'\1***', MASK_BEARER.sub(r'\1***', text)))


def _execute(argv, cwd, timeout, env_extra=None, log=None):
    t0 = time.monotonic()
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        with open(log, 'wb') as out:
            r = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=_env_for(env_extra), timeout=timeout, creationflags=flags)
        rc = r.returncode
    except subprocess.TimeoutExpired:
        rc = -9
        with open(log, 'ab') as out:
            out.write(f'\nAxonLoop: stopped after {timeout} s without finishing (waiting for input, a hung server or a very slow step).\n'.encode())
    except OSError as exc:
        rc = 127
        Path(log).write_text(f'{type(exc).__name__}: {exc}\n', encoding='utf-8')
    return rc, round(time.monotonic() - t0, 1), Path(log).read_text(encoding='utf-8', errors='replace')


def _record_time(root, key, seconds):
    f = Path(root) / '.axonloop/runtime/command-times.json'
    data = _json(f)
    runs = (data.get(key) or [])[-4:] + [seconds]
    data[key] = runs
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), encoding='utf-8')
    except OSError:
        pass


def run(root, name, unit=None, extra=(), authorized=False, fix=None, timeout=None):
    """Run a detected command. kind install/mutate needs authorized (or the install grant). A failure is diagnosed; safe fixes are
    applied and the command retried once (fix=None: only in autonomous mode). Returns a dict, never raises for a failing command."""
    root = Path(root)
    cmds = [c for c in detect(root) if c['id'] == name and (unit is None or c['unit'] == unit)]
    if not cmds:
        return {'ok': False, 'error': f'no command {name!r}' + (f' in {unit}' if unit else '') + '; see `axonloop commands list`'}
    if len(cmds) > 1 and unit is None:
        return {'ok': False, 'error': f'{name!r} exists in several folders: ' + ', '.join(c['unit'] for c in cmds) + '; pass --unit'}
    c = cmds[0]
    autonomous = False
    granted = False
    try:
        from axonloop.core import autonomy
        from axonloop.core.task_manager import load, ENV
        env = load(ENV)
        autonomous, granted = autonomy.is_autonomous(env), 'install' in autonomy.granted(env)
    except Exception:
        pass
    if c['kind'] in ('install', 'mutate') and not (authorized or (autonomous and (granted or c['kind'] == 'mutate'))):
        return {'ok': False, 'needs_authorization': True, 'error': f"{name} changes files or installs dependencies (it runs project scripts): pass --authorized after reviewing it, "
                f"or grant 'install' in autonomous mode.", 'argv': c['argv']}
    d = root / c['unit']
    argv = list(c['argv']) + list(extra)
    path = blockers.tool_path(argv[0])
    if path:
        argv[0] = path
    log_dir = root / '.axonloop/logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"cmd-{name}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    limit = timeout or TIMEOUT.get(c['kind'], 600)
    rc, secs, text = _execute(argv, d, limit, None, log)
    res = {'ok': rc == 0, 'exit_code': rc, 'seconds': secs, 'unit': c['unit'], 'argv': c['argv'], 'log': log.relative_to(root).as_posix()}
    if rc == 0:
        _record_time(root, f"{c['unit']}:{name}", secs)
    else:
        diag = blockers.diagnose(text)
        res['diagnosis'] = [{k: v for k, v in x.items() if k in ('id', 'cause', 'fix', 'auto', 'owner', 'kind', 'detail')} for x in diag]
        do_fix = autonomous if fix is None else fix
        retry_env, applied = {}, []
        for x in diag if do_fix else []:
            if not x.get('auto'):
                continue
            f = x.get('fix', {})
            if f.get('argv') == ['envfile', 'sync']:
                for e in envtools.env_dirs(root) or []:
                    envtools.sync(e, True)
                applied.append(x['id'])
            elif f.get('cmd'):
                p = blockers.tool_path(f['cmd'][0])
                if p:
                    rc2, _, _ = _execute([p] + f['cmd'][1:], d, 300, None, log_dir / f'fix-{x["id"]}.log')
                    applied.append(x['id'] + ('' if rc2 == 0 else ' (failed)'))
            if f.get('env'):
                retry_env.update(f['env']); applied.append(x['id'])
            if f.get('sleep'):
                time.sleep(min(int(f['sleep']), 15)); applied.append(x['id'])
        if applied:
            rc, secs2, text = _execute(argv, d, limit, retry_env, log)
            res.update({'retried': True, 'fixes_applied': sorted(set(applied)), 'ok': rc == 0, 'exit_code': rc, 'seconds': round(secs + secs2, 1)})
            if rc == 0:
                res.pop('diagnosis', None)
            else:
                res['diagnosis'] = [{k: v for k, v in x.items() if k in ('id', 'cause', 'fix', 'auto', 'owner', 'kind', 'detail')} for x in blockers.diagnose(text)]
        owner = [x for x in res.get('diagnosis', []) if x.get('owner')]
        if owner:
            res['owner_needed'] = ['(verify in the log first) ' + x['cause'] for x in owner]
        if res.get('diagnosis') and not res['ok']:
            top = res['diagnosis'][0]
            res['next'] = (f"Do not retry the same command. Cause: {top['cause']} Fix: {top['fix'].get('note', '')}. If you cannot fix it yourself: "
                           f"`axonloop.py project block ID LEASE \"<what is needed>\" --kind {top['kind']}`, then continue with another task.")
    tail = _mask('\n'.join(text.strip().split('\n')[-15:]))
    res['tail'] = tail
    return res


def apply_speed(root, ids=None):
    """Apply speed suggestions: the safe ones, or the ones named in ids (any risk). Returns what was applied."""
    from axonloop.scripts import fileops
    root = Path(root)
    done = []
    for s in speed(root):
        if not s['apply'] or not ((ids and s['id'] in ids) or (not ids and s['risk'] == 'safe')):
            continue
        a = s['apply']
        if 'fileops' in a:
            state = fileops.apply_ops(a['fileops'])
            for f, (old, new, eol) in state.items():
                if old != new:
                    tf.write_text(f, new, eol)
            done.append({'id': s['id'], 'files': [tf.rel(f) for f, (o, n, _) in state.items() if o != n]})
        elif 'cmd' in a:
            p = blockers.tool_path(a['cmd'][0])
            if not p:
                done.append({'id': s['id'], 'skipped': a['cmd'][0] + ' not found'})
                continue
            log = root / '.axonloop/logs' / f"speed-{s['id']}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            rc, secs, _ = _execute([p] + a['cmd'][1:], root / a.get('unit', '.'), 600, None, log)
            done.append({'id': s['id'], 'exit_code': rc, 'seconds': secs})
    return done


def fix_needed(root, authorized=False):
    """Do every `auto` item of check(): sync .env, install dependencies (needs authorized), clear a stale cache. Returns what ran."""
    root = Path(root)
    done = []
    for e in envtools.env_dirs(root):
        if (e / '.env.example').is_file():
            r = envtools.sync(e, True)
            if r.get('applied'):
                done.append({'env': r['file'], 'added': r.get('added', []), 'generated': r.get('generated', [])})
    for n in check(root)['needed']:
        if not n['auto'] or n['how'].startswith('axonloop envfile'):
            continue
        m = re.match(r'axonloop commands run (\S+) --unit (\S+)', n['how'])
        if m:
            r = run(root, m.group(1), unit=m.group(2), authorized=authorized)
            done.append({'command': n['how'], 'ok': r.get('ok'), 'needs_authorization': r.get('needs_authorization'), 'log': r.get('log')})
    return done


def brief(root):
    """A few short facts for the agent's session context (autonomous mode): stack, what is missing, what was fixed. Fast: no commands run."""
    root = Path(root)
    us = units(root)
    if not us:
        return None
    c = check(root)
    out = {'stack': sorted({u['kind'] for u in us})}
    if c['needed']:
        out['commands_need'] = [f"{n['what']}" + (' [owner]' if n['owner'] else ' [auto-fixable: axonloop commands fix]' if n['auto'] else '') for n in c['needed'][:5]]
    else:
        out['commands'] = 'ready: axonloop commands list'
    return out
