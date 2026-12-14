"""Shared helpers for the scripts that read and change project files (fileops, envfile, manifest, commands).

- project_path: a path is accepted only inside the project folder, and never inside .git.
- read_text / write_text: UTF-8 text with the file's own line ending kept (a CRLF file stays CRLF), atomic write, one backup.
- is_secret: files whose content must not be printed (.env*, keys, certificates). Their diffs show counts, never values.
- diff: a unified diff that hides the content of secret files.
"""
import difflib, os, re, shutil, sys, time
from pathlib import Path
from axonloop.paths import ROOT

SECRET_NAMES = ('.env', '.secrets', 'id_rsa', 'id_ed25519', 'credentials', 'credentials.json', '.npmrc', '.netrc', '.pypirc')
SECRET_SUFFIXES = ('.pem', '.key', '.pfx', '.p12', '.keystore')
SECRET_EXAMPLE_SUFFIXES = ('.example', '.sample', '.dist', '.template')  # .env.example is documentation, not a secret


def is_secret(path):
    """.env, .env.local, .envrc, prod.env, keys and certificates, and anything inside AxonLoop's own env backups."""
    p = str(path).replace('\\', '/').lower()
    name = p.rsplit('/', 1)[-1]
    if name.endswith(SECRET_EXAMPLE_SUFFIXES):
        return False
    return (name in SECRET_NAMES or name.startswith('.env') or name.endswith('.env') or re.search(r'[-_.]\.env(rc|\..*)?$', name)
            or name.endswith(SECRET_SUFFIXES)
            or '/backups/envfile/' in '/' + p or p.startswith('.axonloop/backups/envfile/'))


def project_path(p, root=None):
    """Resolve p inside the project; exit with a clear message otherwise."""
    base = Path(root or ROOT).resolve()
    f = (base / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
    try:
        rel = f.relative_to(base)
    except ValueError:
        sys.exit(f'Refused: {p} is outside the project folder.')
    if any(part.lower() == '.git' for part in rel.parts):
        sys.exit('Refused: .git is never edited through AxonLoop scripts.')
    return f


def rel(f, root=None):
    return Path(f).resolve().relative_to(Path(root or ROOT).resolve()).as_posix()


def read_text(f):
    """(text with \\n line ends, the file's line ending). A missing file is ('', '\\n'). Binary or non-UTF-8 files are refused."""
    f = Path(f)
    if not f.is_file():
        return '', '\n'
    raw = f.read_bytes()
    try:
        s = raw.decode('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8')
    except UnicodeDecodeError:
        sys.exit(f'Refused: {f.name} is not UTF-8 text.')
    crlf = s.count('\r\n')
    eol = '\r\n' if crlf and crlf >= s.count('\n') - crlf else '\n'
    return s.replace('\r\n', '\n'), eol


def backup(f, area='fileops', root=None):
    f = Path(f)
    if f.is_file():
        d = Path(root or ROOT) / '.axonloop/backups' / area
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d / (time.strftime('%Y%m%d-%H%M%S-') + f.name))


def write_text(f, text, eol='\n', area='fileops', root=None):
    """Atomic write of text (given with \\n) using eol; the previous file is copied to .axonloop/backups/<area>/ first."""
    f = Path(f)
    backup(f, area, root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.ax-tmp')
    try:
        tmp.write_bytes((text.replace('\n', eol) if eol != '\n' else text).encode('utf-8'))
        os.replace(tmp, f)
    except OSError as exc:  # a locked file: leave no half-written copy of the new content behind
        try:
            tmp.unlink()
        except OSError:
            pass
        sys.exit(f'Refused: could not replace {f.name} ({type(exc).__name__}); is another program holding it open? Nothing was changed.')


def diff(old, new, name, other=None):
    """Unified diff; when either file is secret, only the number of changed lines."""
    a, b = old.splitlines(), new.splitlines()
    if is_secret(name) or (other and is_secret(other)):
        changed = sum(1 for x in difflib.ndiff(a, b) if x[:1] in '+-')
        return f'{name}: {changed} line(s) would change (content hidden: secret file)\n' if changed else ''
    return ''.join(difflib.unified_diff([x + '\n' for x in a], [x + '\n' for x in b], 'a/' + name, 'b/' + name, n=2))
