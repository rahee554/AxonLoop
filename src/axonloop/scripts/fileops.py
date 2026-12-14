"""Edit project files through Python: exact, atomic, line-ending safe and reversible. Use it when an agent's own Edit/Write tools are
refused (settings, protected folders) or when many files must change together.

  fileops read PATH
  fileops write PATH [--from FILE]                  content from FILE, or from stdin
  fileops replace PATH OLD NEW [--count N]          OLD must occur exactly N times (default 1)
  fileops regex PATH PATTERN REPL [--count N]       regular expression; exactly N matches (default 1, 0 = at least one)
  fileops ensure-line PATH LINE                     append LINE when the file does not have it yet
  fileops insert-after PATH ANCHOR TEXT             TEXT on a new line after the single line containing ANCHOR
  fileops insert-before PATH ANCHOR TEXT
  fileops json-set PATH KEY.PATH VALUE              VALUE is JSON (true, 3, '"text"', '["a"]'); creates the file when missing
  fileops toml-set PATH TABLE KEY VALUE [--if-absent]   VALUE is a TOML literal ('"x"', true, 4); TABLE like profile.dev
  fileops batch SPEC.json                           a list of the operations above, all checked first, then all written (all or nothing)
  fileops diff A B                                  unified diff of two project files
  fileops move SRC DST | fileops delete PATH

Add --dry-run to any change to see the diff and write nothing. A file keeps its own line ending (CRLF stays CRLF). Every change is
backed up to .axonloop/backups/fileops/. Only paths inside the project are allowed, never .git. Secret files (.env, keys) are never
printed: use `axonloop envfile` for them. A batch spec is a JSON list: [{"op": "replace", "path": "a.txt", "old": "x", "new": "y"}, ...]
with the same field names as the command line (path, content, old, new, count, pattern, repl, line, anchor, text, key, value, table, if_absent).
"""
import json, re, shutil, sys
from pathlib import Path
from axonloop.core import textfiles as tf


def fail(msg):
    sys.exit('Refused: ' + msg)


def _count_ok(found, count, what):
    if count == 0:
        if not found:
            fail(f'{what} not found.')
    elif found != count:
        fail(f'{what} occurs {found} times (needs exactly {count}).')


def op_write(text, o):
    return o['content']


def op_replace(text, o):
    _count_ok(text.count(o['old']), int(o.get('count', 1)), 'OLD text')
    return text.replace(o['old'], o['new'])


def op_regex(text, o):
    try:
        pat = re.compile(o['pattern'], re.M)
    except re.error as exc:
        fail(f'bad pattern: {exc}')
    _count_ok(len(pat.findall(text)), int(o.get('count', 1)), 'pattern')
    return pat.sub(lambda m: m.expand(o['repl']), text)


def op_ensure_line(text, o):
    line = o['line']
    if line in text.split('\n'):
        return text
    return text + ('' if not text or text.endswith('\n') else '\n') + line + '\n'


def _insert(text, o, after):
    lines = text.split('\n')
    hits = [i for i, x in enumerate(lines) if o['anchor'] in x]
    _count_ok(len(hits), 1, 'ANCHOR line')
    lines[hits[0] + (1 if after else 0):hits[0] + (1 if after else 0)] = o['text'].split('\n')
    return '\n'.join(lines)


def op_insert_after(text, o):
    return _insert(text, o, True)


def op_insert_before(text, o):
    return _insert(text, o, False)


def op_json_set(text, o):
    try:
        data = json.loads(text) if text.strip() else {}
        val = json.loads(o['value']) if isinstance(o['value'], str) else o['value']
    except ValueError as exc:
        fail(f'not valid JSON: {exc}')
    node, keys = data, str(o['key']).split('.')
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    node[keys[-1]] = val
    return json.dumps(data, indent=2) + '\n'


def op_toml_set(text, o):
    """Set `key = value` inside [table] by editing lines; comments and other keys stay as they are."""
    table, key, value = str(o['table']), str(o['key']), str(o['value'])
    lines = text.split('\n')
    head = f'[{table}]'
    start = next((i for i, x in enumerate(lines) if x.split('#')[0].strip() == head), None)
    if start is None:
        return text + ('' if not text or text.endswith('\n') else '\n') + ('\n' if text.strip() else '') + f'{head}\n{key} = {value}\n'
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith('[')), len(lines))
    pat = re.compile(r'^\s*' + re.escape(key) + r'\s*=')
    for i in range(start + 1, end):
        if pat.match(lines[i]):
            if not o.get('if_absent'):
                lines[i] = f'{key} = {value}'
            return '\n'.join(lines)
    last = max([i for i in range(start + 1, end) if lines[i].strip()] or [start])
    lines.insert(last + 1, f'{key} = {value}')
    return '\n'.join(lines)


OPS = {'write': op_write, 'replace': op_replace, 'regex': op_regex, 'ensure-line': op_ensure_line, 'insert-after': op_insert_after,
       'insert-before': op_insert_before, 'json-set': op_json_set, 'toml-set': op_toml_set}


def apply_ops(ops):
    """Run every op in memory (later ops see earlier results), return {Path: (old, new, eol)}. Nothing is written here."""
    state = {}
    for n, o in enumerate(ops, 1):
        name = o.get('op')
        if name not in OPS:
            fail(f'op {n}: unknown operation {name!r}.')
        if not o.get('path'):
            fail(f'op {n}: path is missing.')
        f = tf.project_path(o['path'])
        if tf.is_secret(f):
            fail(f'op {n}: {f.name} is a secret file. Use axonloop envfile (set, need, sync) so no value is read or printed.')
        if f not in state:
            text, eol = tf.read_text(f)
            state[f] = [text, text, eol if f.is_file() else '\n']
        try:
            state[f][1] = OPS[name](state[f][1], o)
        except KeyError as exc:
            fail(f'op {n} ({name}): missing field {exc}.')
        except SystemExit as exc:
            sys.exit(f'op {n} ({name}) on {o["path"]}: {exc}')
    return {f: tuple(v) for f, v in state.items()}


def commit(state, dry):
    out = []
    for f, (old, new, eol) in state.items():
        if old == new:
            continue
        name = tf.rel(f)
        if dry:
            sys.stdout.write(tf.diff(old, new, name))
        else:
            tf.write_text(f, new, eol)
        out.append(name)
    print(json.dumps({'dry_run': dry, 'changed': out}))


def run_op(name, path, dry, **fields):
    commit(apply_ops([{'op': name, 'path': path, **fields}]), dry)


def main():
    a = sys.argv[1:]
    dry = '--dry-run' in a
    a = [x for x in a if x != '--dry-run']
    count = 1
    if '--count' in a:
        i = a.index('--count'); count = int(a[i + 1]); del a[i:i + 2]
    if_absent = '--if-absent' in a
    a = [x for x in a if x != '--if-absent']
    if len(a) < 2:
        sys.exit(__doc__)
    cmd = a[0]
    if cmd == 'batch':
        spec = json.loads(Path(a[1]).read_text(encoding='utf-8-sig'))
        return commit(apply_ops(spec if isinstance(spec, list) else spec.get('ops', [])), dry)
    if cmd == 'diff':
        if len(a) != 3:
            sys.exit('Usage: fileops diff A B')
        x, y = tf.project_path(a[1]), tf.project_path(a[2])
        sys.stdout.write(tf.diff(tf.read_text(x)[0], tf.read_text(y)[0], tf.rel(y), tf.rel(x)))
        return
    f = tf.project_path(a[1])
    if cmd == 'read':
        if tf.is_secret(f):
            fail(f'{f.name} is a secret file and is not printed. Use `axonloop envfile list` for its keys.')
        sys.stdout.write(f.read_text(encoding='utf-8', errors='replace'))
    elif cmd == 'write':
        src = tf.project_path(a[a.index('--from') + 1]) if '--from' in a else None
        if src is not None and tf.is_secret(src):
            fail(f'{src.name} is a secret file and is not copied. Use axonloop envfile.')
        if tf.is_secret(f):
            fail(f'{f.name} is a secret file. Use axonloop envfile (set, need, sync).')
        content = src.read_text(encoding='utf-8') if src else sys.stdin.read()
        before = tf.read_text(f)
        old = f.is_file()
        state = {f: (before[0], content.replace('\r\n', '\n'), before[1] if old else '\n')}
        if dry:
            return commit(state, True)
        tf.write_text(f, state[f][1], state[f][2])
        print(json.dumps({'written': tf.rel(f)}))
    elif cmd == 'replace':
        if len(a) != 4:
            sys.exit('Usage: fileops replace PATH OLD NEW [--count N]')
        run_op('replace', a[1], dry, old=a[2], new=a[3], count=count)
    elif cmd == 'regex':
        if len(a) != 4:
            sys.exit('Usage: fileops regex PATH PATTERN REPL [--count N]')
        run_op('regex', a[1], dry, pattern=a[2], repl=a[3], count=count)
    elif cmd == 'ensure-line':
        if len(a) != 3:
            sys.exit('Usage: fileops ensure-line PATH LINE')
        run_op('ensure-line', a[1], dry, line=a[2])
    elif cmd in ('insert-after', 'insert-before'):
        if len(a) != 4:
            sys.exit(f'Usage: fileops {cmd} PATH ANCHOR TEXT')
        run_op(cmd, a[1], dry, anchor=a[2], text=a[3])
    elif cmd == 'json-set':
        if len(a) != 4:
            sys.exit('Usage: fileops json-set PATH KEY.PATH VALUE')
        run_op('json-set', a[1], dry, key=a[2], value=a[3])
    elif cmd == 'toml-set':
        if len(a) != 5:
            sys.exit('Usage: fileops toml-set PATH TABLE KEY VALUE [--if-absent]')
        run_op('toml-set', a[1], dry, table=a[2], key=a[3], value=a[4], if_absent=if_absent)
    elif cmd == 'move':
        if len(a) != 3:
            sys.exit('Usage: fileops move SRC DST')
        dst = tf.project_path(a[2])
        if tf.is_secret(f) and not tf.is_secret(dst):
            fail(f'{f.name} is a secret file: it cannot be moved to a name that is not treated as secret.')
        if not dry:
            dst.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(f), str(dst))
        print(json.dumps({'moved': a[1], 'to': a[2], 'dry_run': dry}))
    elif cmd == 'delete':
        if not dry:
            tf.backup(f)
            shutil.rmtree(f) if f.is_dir() else f.unlink(missing_ok=True)
        print(json.dumps({'deleted': a[1], 'dry_run': dry}))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
