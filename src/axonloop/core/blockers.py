"""What usually stops an unattended run, and what to do about it. Used by `axonloop commands` (diagnose, run, preflight) and by autopilot.

Each playbook entry matches the text of a failed command (or a blocker reason) and says: the cause, the fix, whether the engine may apply
that fix by itself (`auto`: safe, reversible, local), whether only the owner can solve it (`owner`: a real secret, admin rights, a paid
licence), and the blocker kind to record when it cannot be fixed. Principle: fix it, or retry it, or park the task with ONE precise owner
request and keep working on everything else. Never invent a secret, never loop on the same failure, never kill a process we did not start.
"""
import functools, os, re, shutil
from pathlib import Path

# fix = {'argv': AxonLoop subcommand to run first, 'env': extra environment for the retry, 'sleep': seconds, 'note': text}
PLAYBOOK = [
    dict(id='laravel-app-key', rx=r'No application encryption key has been specified|MissingAppKeyException', cause='APP_KEY is empty in .env.',
         fix={'argv': ['envfile', 'sync'], 'note': 'envfile sync generates APP_KEY'}, auto=True, kind='dependency'),
    dict(id='php-class-not-found', rx=r'Class "[\w\\]+" not found|Target class \[[\w\\]+\] does not exist', cause='Stale autoloader or cached bootstrap files.',
         fix={'cmd': ['composer', 'dump-autoload', '-o'], 'note': 'composer dump-autoload -o, then php artisan optimize:clear'}, auto=True, kind='dependency'),
    dict(id='composer-memory', rx=r'Allowed memory size of \d+ bytes exhausted', cause='Composer ran out of PHP memory.',
         fix={'env': {'COMPOSER_MEMORY_LIMIT': '-1'}, 'note': 'retry with COMPOSER_MEMORY_LIMIT=-1'}, auto=True, kind='capacity'),
    dict(id='php-driver', rx=r'could not find driver|Class "PDO" not found|extension.*is not loaded', cause='A PHP extension (pdo_mysql, pdo_sqlite, mbstring ...) is not enabled.',
         fix={'note': 'enable the extension in php.ini (Laragon/XAMPP: php.ini) or use another PHP build; check `php -m`'}, kind='external'),
    dict(id='db-down', rx=r'SQLSTATE\[(HY000|08006|08001)\] \[2002\]|Connection refused.*(3306|5432|6379)|connection to server .* failed|ECONNREFUSED.*(3306|5432|6379)',
         cause='The database or cache server in .env is not running or not reachable.',
         fix={'note': 'start the service; or run tests on SQLite in memory (DB_CONNECTION=sqlite DB_DATABASE=:memory:) so work does not wait'}, kind='external'),
    dict(id='php-version', rx=r'requires php|Your PHP version \([\d.]+\) does not satisfy|PHP_VERSION', cause='Installed PHP does not match composer.json.',
         fix={'note': 'use the PHP version the project asks for (Laragon: switch version); do not edit composer.json platform to hide it'}, kind='dependency'),
    dict(id='node-version', rx=r'Unsupported engine|engine "node" is incompatible|requires Node', cause='Installed Node does not match package.json engines.',
         fix={'note': 'switch Node version (nvm, volta, fnm) to the one in engines or .nvmrc'}, kind='dependency'),
    dict(id='missing-tool', rx=r"'(?P<tool>[\w.+-]+)' is not recognized as an internal or external command|(?P<tool2>[\w.+-]+): command not found|No such file or directory: '(?P<tool3>[\w.+-]+)'",
         cause='A tool is not installed or not on PATH.',
         fix={'note': 'run `axonloop commands check`: it also looks in Laragon, XAMPP, ~/.cargo/bin and Program Files and prints the full path; install with `axonloop environment` when the install grant exists'},
         kind='dependency'),
    dict(id='python-module', rx=r"ModuleNotFoundError: No module named '(?P<mod>[\w.]+)'", cause='A Python dependency is not installed in this interpreter.',
         fix={'note': 'install the project requirements into its virtual environment (axonloop environment --apply --authorized)'}, kind='dependency'),
    dict(id='rust-linker', rx=r'linker `?(link\.exe|cc|lld|link)`? not found|link\.exe.*(not found|failed)|cannot find -l\w+|LNK1\d+', cause='The C/MSVC build tools are missing, so Rust cannot link.',
         fix={'note': 'install "Visual Studio Build Tools" (C++ workload) on Windows, or build-essential on Linux; needs admin rights'}, owner=True, kind='external'),
    dict(id='rust-lock-wait', rx=r'Blocking waiting for file lock on', cause='Another cargo process is using the same target or registry folder.',
         fix={'note': 'wait for it; do not kill it. Give each parallel agent its own CARGO_TARGET_DIR'}, kind='capacity'),
    dict(id='rust-lockfile', rx=r'the lock file .* needs to be updated but --locked was passed', cause='Cargo.lock is out of date with Cargo.toml.',
         fix={'note': 'run cargo check once without --locked, review the Cargo.lock change and commit it'}, kind='dependency'),
    dict(id='out-of-memory', rx=r'signal: 9, SIGKILL|memory allocation of \d+ bytes failed|JavaScript heap out of memory|out of memory',
         cause='The build ran out of memory.', fix={'env': {'CARGO_BUILD_JOBS': '2', 'NODE_OPTIONS': '--max-old-space-size=4096'}, 'note': 'retry with fewer parallel jobs'}, auto=True, kind='capacity'),
    dict(id='disk-full', rx=r'No space left on device|ENOSPC|not enough space on the disk|os error 112', cause='The disk is full.',
         fix={'note': 'remove reproducible build output only (target/, node_modules/.cache, storage/framework cache); never source or credentials'}, kind='capacity'),
    dict(id='file-locked', rx=r'os error 32|being used by another process|EBUSY|EPERM: operation not permitted, (unlink|rename)|Access is denied',
         cause='Another process (dev server, antivirus, editor) holds the file open.',
         fix={'sleep': 5, 'note': 'wait and retry once; stop only a server you started yourself'}, auto=True, kind='external'),
    dict(id='port-in-use', rx=r'EADDRINUSE|address already in use|Only one usage of each socket address', cause='The port is already taken.',
         fix={'note': 'choose a free port (--port, PORT=) or stop the server you started; do not kill unknown processes'}, kind='external'),
    dict(id='network', rx=r'getaddrinfo ENOTFOUND|Could not resolve host|Temporary failure in name resolution|network is unreachable|spurious network error|ETIMEDOUT|ECONNRESET|failed to download|curl error 6|Could not connect to server',
         cause='The network or a package registry is unreachable.', fix={'sleep': 10, 'note': 'retry once; then use the offline cache (npm --prefer-offline, cargo --offline, composer --prefer-dist) or park the task'}, auto=True, kind='external'),
    dict(id='ps-execution-policy', rx=r'running scripts is disabled on this system|cannot be loaded because running scripts', cause='PowerShell blocks .ps1 scripts.',
         fix={'note': 'run it as: powershell -NoProfile -ExecutionPolicy Bypass -File script.ps1 (this process only)'}, kind='external'),
    dict(id='git-lock', rx=r"Unable to create '.*\.lock': File exists|index\.lock", cause='Another git process runs, or an earlier one crashed.',
         fix={'note': 'wait 30 s and retry; remove the .lock only when no git process runs and the file is older than 10 minutes (owner action: .git is protected)'}, kind='external'),
    dict(id='npm-resolve', rx=r'ERESOLVE', cause='npm cannot resolve conflicting peer dependencies.',
         fix={'note': 'use the lockfile (npm ci); --legacy-peer-deps only as a recorded decision'}, kind='dependency'),
    dict(id='composer-lock', rx=r'lock file is not up to date|does not contain a compatible set of packages', cause='composer.lock does not match composer.json.',
         fix={'note': 'composer update --lock (review the diff) or composer install after fixing composer.json'}, kind='dependency'),
    dict(id='credentials', rx=r'(?i)(invalid[_ ]api[_ ]?key|incorrect api key|api[_ ]?key (is )?(missing|not set|not configured|required)|(missing|no) (api[_ ]?key|access token|client secret|credentials)|authentication failed|bad credentials|credentials? (are |is )?(missing|not set|not configured))',
         cause='A real credential is missing or wrong. It cannot be invented.',
         fix={'note': 'use `axonloop envfile need KEY --note "what for"` so the key exists in .env.example, then park this task with one owner request; keep working on tasks that do not need it (mock the service in tests)'},
         owner=True, kind='credentials'),
]
_COMPILED = [(p, re.compile(p['rx'], re.I if p['rx'].startswith('(?i)') else 0)) for p in PLAYBOOK]
KEY_RX = re.compile(r'\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b')
KNOWN_TOOLS = ('php', 'composer', 'cargo', 'rustc', 'node', 'npm', 'pnpm', 'yarn', 'go', 'python', 'docker', 'git', 'sccache', 'mysql', 'psql', 'redis-cli')


def diagnose(text, limit=3):
    """Matching playbook entries for the (tail of the) output of a failed command, most specific first."""
    text = (text or '')[-20000:]
    out = []
    for p, rx in _COMPILED:
        m = rx.search(text)
        if m:
            item = {k: v for k, v in p.items() if k != 'rx'}
            detail = {k: v for k, v in m.groupdict().items() if v}
            if detail:
                item['detail'] = detail
            out.append(item)
        if len(out) >= limit:
            break
    return out


@functools.lru_cache(maxsize=64)
def tool_path(name):
    """Where a tool is: PATH first, then the places Windows PHP/Node/Rust toolchains usually live."""
    found = shutil.which(name)
    if found:
        return found
    home = Path.home()
    cands = []
    if os.name == 'nt':
        exe = name + '.exe'
        for base in (Path('C:/laragon/bin'), Path('C:/xampp'), Path('C:/tools')):
            if base.is_dir():
                cands += list(base.glob(f'**/{exe}'))[:3] + list(base.glob(f'**/{name}.bat'))[:1]
        cands += [home / '.cargo/bin' / exe, Path('C:/Program Files/nodejs') / exe, Path('C:/Program Files/Git/cmd') / exe, Path('C:/ProgramData/ComposerSetup/bin') / (name + '.bat')]
    else:
        cands += [home / '.cargo/bin' / name, Path('/usr/local/bin') / name, Path('/opt/homebrew/bin') / name, home / '.local/bin' / name]
    return next((str(c) for c in cands if c.is_file()), None)


def cleared(reason, kind, root):
    """Has what a blocker waited for been supplied since? True / False, or None when the reason names nothing checkable.
    A credentials blocker clears when every KEY_NAME in its reason has a real value in .env; a dependency or external blocker
    that names a tool clears when that tool can be found. Conservative: one unmet signal means False."""
    from axonloop.core import envtools
    signals = []
    keys = sorted(set(KEY_RX.findall(reason or '')))
    if keys and kind in ('credentials', 'external', 'dependency'):
        have = {}
        for d in envtools.env_dirs(root):
            try:
                text, _ = envtools._read(Path(d) / '.env')
            except SystemExit:  # not UTF-8: cannot tell, so the blocker stays
                return False
            have.update({k: v for k, v in envtools.values(text).items() if v and not envtools.PLACEHOLDER.match(v)})
        signals.append(all(k in have for k in keys))
    low = (reason or '').lower()
    if kind in ('dependency', 'external'):
        # a tool counts only when the reason says THAT tool is missing ("git is not installed", "install composer"), not when it is merely
        # named ("approve git push access") or when something else is missing ("cargo build fails: link.exe not found")
        names = [t for t in KNOWN_TOOLS if re.search(r'\b' + re.escape(t) + r'\s+(is\s+|was\s+)?(not found|missing|not installed|not on path|not recognized)|\b(install|missing|no)\s+' + re.escape(t) + r'\b', low)]
        if names:
            signals.append(all(tool_path(t) for t in names))
    return all(signals) if signals else None
