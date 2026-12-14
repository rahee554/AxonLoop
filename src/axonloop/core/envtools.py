"""Read and keep .env files up to date for agents, without ever printing a value.

Autonomous agents are denied Read/Edit on .env files, so the engine does it for them: it reports which keys exist, which are missing,
empty or still placeholders, and it keeps `.env` in step with `.env.example` (new keys are added, nothing already set is touched).
Values are never printed or logged; output names keys and counts only. A key that needs a real secret is left empty and listed under
`needs_value` for the owner. Used by `axonloop envfile ...` and, in autonomous mode, by the session-start hook (autosync).
"""
import base64, json, os, re, secrets, subprocess, sys, uuid
from pathlib import Path
from axonloop.core import textfiles as tf

LINE = re.compile(r'^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_.]*)(\s*=\s*)(.*)$')
SECRETISH = re.compile(r'(SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE|API_?KEY|APP_KEY|_KEY$|^KEY$|CREDENTIAL|SALT|DSN)', re.I)
PLACEHOLDER = re.compile(r'^(your[-_ ].*|<.*>|change[-_ ]?me|x{3,}|todo|replace[-_ ].*|\*{3,}|insert[-_ ].*)$', re.I)
SAFE_EXAMPLE_VALUE = re.compile(r'^(true|false|null|\d+|local|localhost|127\.0\.0\.1|production|testing|development|debug|info|file|sync|array|log|sqlite)$', re.I)
MAX_VALUE_LINES = 200  # a quoted value longer than this is read as one line (an unclosed quote must not swallow the file)
OPTIONAL_PREFIXES = ('AWS_', 'PUSHER_', 'VITE_PUSHER')  # empty in every fresh Laravel .env.example; used only when that service is switched on
SKIP_DIRS = {'.git', 'node_modules', 'vendor', 'target', 'dist', 'build', '.venv', 'venv', '__pycache__', '.axonloop', '.claude'}


def _closed(v):
    """Does the (possibly multi-line) value starting with a quote end with its closing quote?"""
    if v[:1] == '"':
        return bool(re.match(r'"((?:[^"\\]|\\.)*)"', v, re.S))
    return v.find("'", 1) > 0


def parse(text):
    """[(line index, key, raw value)] for every KEY=VALUE line; comments and blanks are skipped. A quoted value that runs over several
    lines (a PEM key) is one entry: its raw value holds the line breaks and the lines after the first are not read as keys."""
    out, lines, i = [], text.split('\n'), 0
    while i < len(lines):
        line = lines[i]
        m = LINE.match(line)
        if m and not line.lstrip().startswith('#'):
            raw, end = m.group(4), i
            v = raw.strip()
            if v.startswith(('"', "'")) and not _closed(v):  # (an empty value is not an opening quote)
                j, joined = i, raw
                while j + 1 < len(lines) and j - i < MAX_VALUE_LINES and not _closed(joined.strip()):
                    j += 1
                    joined += '\n' + lines[j]
                if _closed(joined.strip()):
                    raw, end = joined, j
            out.append((i, m.group(2), raw))
            i = end + 1
            continue
        i += 1
    return out


def clean(raw):
    """The value without quotes or a trailing ` # comment`."""
    v = raw.strip()
    if v.startswith('#'):
        return ''  # `KEY= # note` has no value
    if v[:1] == '"':
        m = re.match(r'"((?:[^"\\]|\\.)*)"', v, re.S)
        return re.sub(r'\\(["\\])', r'\1', m.group(1)) if m else v[1:]
    if v[:1] == "'":
        end = v.find("'", 1)
        return v[1:end] if end > 0 else v[1:]
    v = v.split('\n')[0]
    return re.split(r'\s+#', v, 1)[0].strip()


def values(text):
    return {k: clean(r) for _, k, r in parse(text)}


def is_secret_key(key):
    return bool(SECRETISH.search(key))


def quote(v):
    if '\n' in v or '\r' in v:
        sys.exit('Refused: a value cannot contain a line break.')
    return '"' + v.replace('\\', '\\\\').replace('"', '\\"') + '"' if re.search(r'[\s#"\'$`]', v) else v


def generate(kind):
    kinds = {'laravel-key': lambda: 'base64:' + base64.b64encode(os.urandom(32)).decode(), 'hex32': lambda: secrets.token_hex(32),
             'urlsafe32': lambda: secrets.token_urlsafe(32), 'uuid': lambda: str(uuid.uuid4())}
    if kind not in kinds:
        sys.exit('Unknown generator. Use one of: ' + ', '.join(sorted(kinds)))
    return kinds[kind]()


def _read(f):
    text, eol = tf.read_text(f)
    return text, eol


def _gitignored(root, name):
    try:
        if not (Path(root) / '.git').exists():
            return None
        r = subprocess.run(['git', '-C', str(root), 'check-ignore', '-q', name], capture_output=True, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


def env_dirs(root):
    """Folders with a .env.example (or a .env): the project root and its direct sub-folders (apps/*, services/* are scanned one level)."""
    root = Path(root)
    out = [root] if (root / '.env.example').is_file() or (root / '.env').is_file() else []
    try:
        for d in sorted(root.iterdir()):
            if d.is_dir() and d.name not in SKIP_DIRS and not d.name.startswith('.') and not d.is_symlink() and (d / '.env.example').is_file():
                out.append(d)
    except OSError:
        pass
    return out


def status(folder, env_name='.env', example_name='.env.example', root=None):
    """Names only: what is missing, empty or placeholder in `.env` compared with the example. Safe to print."""
    folder = Path(folder)
    f, ex = folder / env_name, folder / example_name
    etext, _ = _read(f)
    xtext, _ = _read(ex)
    have, want = values(etext), values(xtext)
    rel = tf.rel(f, root or folder)
    rep = {'file': rel, 'exists': f.is_file(), 'example': ex.is_file(), 'keys': len(have),
           'missing': sorted(k for k in want if k not in have),
           'extra': sorted(k for k in have if want and k not in want),
           'empty': sorted(k for k, v in have.items() if v == '' and not (k in want and want[k] == '')),
           'placeholders': sorted(k for k, v in have.items() if v and PLACEHOLDER.match(v)),
           'needs_value': sorted(k for k in have if is_secret_key(k) and not k.startswith(OPTIONAL_PREFIXES) and (have[k] == '' or PLACEHOLDER.match(have[k] or '')) and not (want.get(k) or '').lower() == 'null'),
           'gitignored': _gitignored(folder, env_name) if f.is_file() else None}
    if (folder / 'artisan').is_file():
        rep['laravel'] = True
        if 'APP_KEY' in have and not have['APP_KEY']:
            rep['app_key'] = 'empty'
        cache = folder / 'bootstrap/cache/config.php'
        if cache.is_file() and f.is_file() and cache.stat().st_mtime < f.stat().st_mtime:
            rep['stale_config_cache'] = True  # .env changed after `config:cache`: the app still uses the old values
    return rep


def set_key(f, key, value, if_absent=False):
    """Set KEY in an env file, keeping comments, order, quoting style of other lines and the line ending. Returns the action."""
    if not re.match(r'^[A-Za-z_][A-Za-z0-9_.]*$', key):
        sys.exit(f'Refused: {key!r} is not a valid variable name.')
    quote(value)  # refuses a line break before anything is written
    text, eol = _read(f)
    lines = text.split('\n')
    hits = [(i, raw) for i, k, raw in parse(text) if k == key]
    if hits:
        if if_absent or all(clean(raw) == value for _, raw in hits):
            return 'unchanged'
        for i, raw in reversed(hits):  # every duplicate is updated, last first so the line numbers stay valid
            m = LINE.match(lines[i])
            lines[i:i + raw.count('\n') + 1] = [m.group(1) + key + m.group(3) + quote(value)]
        tf.write_text(f, '\n'.join(lines), eol, 'envfile')
        return 'updated'
    body = text if text.endswith('\n') or not text else text + '\n'
    tf.write_text(f, body + f'{key}={quote(value)}\n', eol, 'envfile')
    return 'added'


def unset_key(f, key):
    text, eol = _read(f)
    lines = text.split('\n')
    hit = [(i, raw) for i, k, raw in parse(text) if k == key]
    if not hit:
        return 'unchanged'
    for i, raw in reversed(hit):
        del lines[i:i + raw.count('\n') + 1]
    tf.write_text(f, '\n'.join(lines), eol, 'envfile')
    return 'removed'


def example_text(text):
    """An .env.example made from an env file: names and harmless defaults stay; every other value is blank, including multi-line
    values (a PEM key) and secrets in commented-out lines (`#KEY=secret` becomes `#KEY=`)."""
    lines = text.split('\n')
    repl, skip = {}, set()
    for i, k, raw in parse(text):
        m = LINE.match(lines[i])
        v = clean(raw)
        keep = v if (SAFE_EXAMPLE_VALUE.match(v) and not is_secret_key(k)) else ''
        repl[i] = m.group(1) + k + m.group(3) + keep
        skip.update(range(i + 1, i + raw.count('\n') + 1))
    out = []
    for i, line in enumerate(lines):
        if i in skip:
            continue
        if i in repl:
            out.append(repl[i])
            continue
        c = re.match(r'^(\s*#\s*(?:export\s+)?[A-Za-z_][A-Za-z0-9_.]*\s*=)', line)
        out.append(c.group(1) if c else line)
    return '\n'.join(out)


def sync(folder, apply=True, env_name='.env', example_name='.env.example'):
    """Make `.env` have every key of `.env.example`. A missing `.env` is created from the example. Existing values are never changed.
    APP_KEY of a Laravel app is generated when empty. Other secrets stay empty and are reported as needs_value."""
    folder = Path(folder)
    f, ex = folder / env_name, folder / example_name
    if not ex.is_file():
        return {'file': tf.rel(f, folder), 'skipped': 'no ' + example_name}
    xtext, xeol = _read(ex)
    created = not f.is_file()
    etext, eol = ('', xeol) if created else _read(f)
    have = values(etext)
    add, generated = [], []
    lines = xtext.split('\n') if created else etext.split('\n')  # a new .env keeps the example's comments and order
    for i, k, raw in parse(xtext):
        if k in have:
            continue
        v = clean(raw)
        if k == 'APP_KEY' and not v and (folder / 'artisan').is_file():
            v = generate('laravel-key'); generated.append(k)
            if created:
                lines[i] = LINE.match(lines[i]).expand(r'\1\2\3') + v
        add.append((k, v))
    if not created and have.get('APP_KEY') == '' and (folder / 'artisan').is_file() and 'APP_KEY' not in generated:
        i = next((i for i, k, _ in parse(etext) if k == 'APP_KEY'), None)
        if i is not None:  # the key exists but is empty: a Laravel app cannot start without it
            lines[i] = LINE.match(lines[i]).expand(r'\1\2\3') + generate('laravel-key'); generated.append('APP_KEY'); add.append(('APP_KEY', ''))
    if add and not created:
        if lines and lines[-1] == '':
            lines.pop()
        lines += [f'{k}={quote(v)}' for k, v in add if k not in generated or v]
        lines.append('')
    if apply and (add or created):
        tf.write_text(f, '\n'.join(lines), eol, 'envfile')
    return {'file': tf.rel(f, folder), 'created': created, 'added': [k for k, _ in add], 'generated': generated, 'applied': bool(apply and (add or created))}


def need(folder, key, default='', note=''):
    """An agent needs a new variable: it goes into `.env.example` (so every checkout gets it) and into `.env`. A secret is left empty."""
    folder = Path(folder)
    ex = folder / '.env.example'
    if not re.match(r'^[A-Za-z_][A-Za-z0-9_.]*$', key):
        sys.exit(f'Refused: {key!r} is not a valid variable name.')
    note = ' '.join(note.split())
    quote(default)
    xtext, xeol = _read(ex)
    if key not in values(xtext):
        body = xtext if not xtext or xtext.endswith('\n') else xtext + '\n'
        tf.write_text(ex, body + (f'# {note}\n' if note else '') + f'{key}={quote(default)}\n', xeol, 'envfile')
    return sync(folder, True)


def autosync(root):
    """Autonomous mode, once per session: create or complete `.env` from `.env.example` in every env folder, keep it out of git, and
    report names only. Never raises; returns None when there is nothing to do."""
    root = Path(root)
    reports = []
    for d in env_dirs(root):
        try:
            res = sync(d, True) if (d / '.env.example').is_file() else {}
            st = status(d, root=root)
            if st['exists'] and st['gitignored'] is False:
                gi = root / '.gitignore'
                rel_env = tf.rel(d / '.env', root)
                text, eol = tf.read_text(gi)
                if rel_env not in text.split('\n'):
                    tf.write_text(gi, text + ('' if not text or text.endswith('\n') else '\n') + rel_env + '\n', eol, 'envfile')
                    st['gitignore_added'] = rel_env
            st.update({k: res[k] for k in ('created', 'added', 'generated') if res.get(k)})
            reports.append(st)
        except (OSError, SystemExit):
            continue
    if not reports:
        return None
    return {'folders': reports, 'needs_value': sorted({k for r in reports for k in r.get('needs_value', [])})}


def brief(report):
    """One short line for the agent's session context, names only."""
    if not report:
        return None
    bits = []
    for r in report['folders']:
        s = r['file'] + (' created' if r.get('created') else '')
        if r.get('added'):
            s += ' +' + ','.join(r['added'][:6]) + ('...' if len(r['added']) > 6 else '')
        if r.get('generated'):
            s += ' generated:' + ','.join(r['generated'])
        if r.get('placeholders'):
            s += ' placeholders:' + ','.join(r['placeholders'][:5])
        if r.get('stale_config_cache'):
            s += ' STALE config cache (php artisan config:clear)'
        if r.get('gitignore_added'):
            s += ' now git-ignored'
        bits.append(s)
    out = {'env': '; '.join(bits)}
    if report['needs_value']:
        out['env_needs_owner_value'] = report['needs_value'][:10]
    return out


def dumps(x):
    return json.dumps(x, indent=2)
