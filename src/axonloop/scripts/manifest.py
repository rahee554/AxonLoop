"""File manifests: record what files a folder holds, then check or compare them. Stdlib only, no network.

  manifest create [PATH ...] [--out FILE]     list files with size, sha256 and line ending (default .axonloop/runtime/manifest.json)
  manifest check [FILE] [--within PATH ...]   compare the folder now with a saved manifest: added, removed, changed, line-ending-only;
                                              --within names the paths a task may touch: changes outside them are listed as outside_scope
  manifest compare A B [--text]               A and B are each a folder or a manifest file; --text adds a diff of changed text files
  manifest diff A B                           unified diff of two text files

Exit code 0 when nothing differs, 1 when something does (add --soft to always exit 0). Secret files (.env, keys) are listed by hash only
and never diffed. Skipped: .git, node_modules, vendor, target, dist, build, virtual envs, caches and AxonLoop's own runtime, logs and backups.
Typical uses: `create` before a task and `check --within src/app` after it; `compare .axonloop/engine <engine folder>` for a vendored engine.
"""
import argparse, hashlib, json, os, sys, time
from pathlib import Path
from axonloop.paths import ROOT
from axonloop.core import textfiles as tf

SKIP = {'.git', 'node_modules', 'vendor', 'target', 'dist', 'build', '.venv', 'venv', '__pycache__', '.idea', '.next', 'coverage', '.mypy_cache', '.ruff_cache'}
SKIP_REL = ('.axonloop/runtime', '.axonloop/logs', '.axonloop/backups', '.axonloop/worktrees')
DEFAULT = '.axonloop/runtime/manifest.json'
BIG = 64 * 2**20
LIMIT = 50000


def _entry(p):
    size = p.stat().st_size
    e = {'size': size}
    if size > BIG:
        e['eol'] = 'skipped'
        return e
    raw = p.read_bytes()
    e['sha256'] = hashlib.sha256(raw).hexdigest()
    if b'\0' in raw[:8192]:
        e['eol'] = 'binary'
        return e
    crlf, lf = raw.count(b'\r\n'), raw.count(b'\n')
    e['eol'] = 'crlf' if crlf and crlf == lf else 'mixed' if crlf else 'lf' if lf else 'none'
    e['text_sha256'] = hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest() if crlf else e['sha256']
    return e


def build(base, paths=None):
    """{relative path: entry} for the files under base (or only under the given sub-paths)."""
    base = Path(base).resolve()
    starts = [base / x for x in paths] if paths else [base]
    files = {}
    for start in starts:
        walk = [(str(start.parent), [], [start.name])] if start.is_file() else os.walk(start, followlinks=False)
        for cur, dirs, names in walk:
            relcur = Path(cur).relative_to(base).as_posix()
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not (Path(cur) / d).is_symlink()
                             and not any((relcur + '/' + d if relcur != '.' else d).startswith(s) for s in SKIP_REL))
            for n in sorted(names):
                p = Path(cur) / n
                if p.is_symlink() or n.endswith(('.pyc', '.ax-tmp')) or not p.is_file():
                    continue
                files[p.relative_to(base).as_posix()] = _entry(p)
                if len(files) >= LIMIT:
                    return files
    return files


def load(src, scope=None):
    """(files, base folder or None) from a manifest file, or built from a folder."""
    p = Path(src)
    if p.is_dir():
        return build(p, scope), p.resolve()
    if p.is_file():
        data = json.loads(p.read_text(encoding='utf-8'))
        return data['files'], None
    sys.exit(f'Refused: {src} is neither a folder nor a manifest file.')


def compare(a, b, within=None):
    added = sorted(set(b) - set(a))
    removed = sorted(set(a) - set(b))
    changed, eol_only = [], []
    for k in sorted(set(a) & set(b)):
        if a[k].get('sha256') != b[k].get('sha256') or a[k].get('size') != b[k].get('size'):
            (eol_only if a[k].get('text_sha256') and a[k].get('text_sha256') == b[k].get('text_sha256') else changed).append(k)
    rep = {'same': not (added or removed or changed or eol_only), 'added': added, 'removed': removed, 'changed': changed, 'line_endings_only': eol_only,
           'counts': {'before': len(a), 'after': len(b), 'added': len(added), 'removed': len(removed), 'changed': len(changed), 'line_endings_only': len(eol_only)}}
    if within is not None:
        ok = tuple(x.rstrip('/').replace('\\', '/') for x in within)
        rep['outside_scope'] = sorted(k for k in added + removed + changed + eol_only if not any(k == o or k.startswith(o + '/') for o in ok))
    for k in ('added', 'removed', 'changed', 'line_endings_only', 'outside_scope'):
        if len(rep.get(k, [])) > 200:
            rep[k] = rep[k][:200] + [f'... {len(rep[k]) - 200} more']
    return rep


def text_diffs(a_dir, b_dir, names, limit=20):
    out = []
    for n in names[:limit]:
        pa, pb = Path(a_dir) / n, Path(b_dir) / n
        if tf.is_secret(n) or not pa.is_file() or not pb.is_file() or max(pa.stat().st_size, pb.stat().st_size) > 200_000:
            continue
        try:
            out.append(tf.diff(tf.read_text(pa)[0], tf.read_text(pb)[0], n))
        except SystemExit:
            continue
    return ''.join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog='manifest', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('create'); s.add_argument('paths', nargs='*'); s.add_argument('--out', default=DEFAULT)
    s = sub.add_parser('check'); s.add_argument('file', nargs='?', default=DEFAULT); s.add_argument('--within', nargs='+'); s.add_argument('--soft', action='store_true')
    s = sub.add_parser('compare'); s.add_argument('a'); s.add_argument('b'); s.add_argument('--text', action='store_true'); s.add_argument('--soft', action='store_true')
    s = sub.add_parser('diff'); s.add_argument('a'); s.add_argument('b')
    a = p.parse_args(argv)
    if a.cmd == 'create':
        scope = [tf.rel(tf.project_path(x)) for x in a.paths] or None  # every path must be inside the project
        files = build(ROOT, scope)
        out = tf.project_path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({'version': 1, 'created': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'scope': scope, 'files': files}, indent=1), encoding='utf-8')
        print(json.dumps({'written': tf.rel(out), 'files': len(files), 'truncated': len(files) >= LIMIT}))
    elif a.cmd == 'check':
        f = tf.project_path(a.file)
        if not f.is_file():
            sys.exit(f'No manifest at {a.file}. Create one first: manifest create')
        saved = json.loads(f.read_text(encoding='utf-8'))
        rep = compare(saved['files'], build(ROOT, saved.get('scope')), a.within)
        rep['manifest'] = {'file': tf.rel(f), 'created': saved.get('created')}
        print(json.dumps(rep, indent=2))
        return 0 if rep['same'] or a.soft else 1
    elif a.cmd == 'compare':
        fa, da = load(a.a)
        fb, db = load(a.b)
        rep = compare(fa, fb)
        print(json.dumps(rep, indent=2))
        if a.text and da and db and (rep['changed']):
            sys.stdout.write(text_diffs(da, db, rep['changed']))
        return 0 if rep['same'] or a.soft else 1
    elif a.cmd == 'diff':
        x, y = tf.project_path(a.a), tf.project_path(a.b)
        sys.stdout.write(tf.diff(tf.read_text(x)[0], tf.read_text(y)[0], tf.rel(y), tf.rel(x)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
