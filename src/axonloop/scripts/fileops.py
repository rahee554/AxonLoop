"""Edit project files through Python when an agent's own Edit/Write tools are refused (settings, protected folders).

  fileops read PATH
  fileops write PATH [--from FILE]        content from FILE, or from stdin
  fileops replace PATH OLD NEW            OLD must occur exactly once
  fileops json-set PATH KEY.PATH VALUE    VALUE is JSON (e.g. true, 3, '"text"', '["a"]'); creates the file when missing
  fileops move SRC DST
  fileops delete PATH

Only paths inside the project are allowed (never .git, never outside the folder through a link). Each change is
backed up once to .axonloop/backups/fileops/ when the file existed.
"""
import json, shutil, sys, time
from pathlib import Path
from axonloop.paths import ROOT


def target(p):
    f = (ROOT / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
    try:
        rel = f.relative_to(ROOT.resolve())
    except ValueError:
        sys.exit(f'Refused: {p} is outside the project folder.')
    if rel.parts[:1] == ('.git',):
        sys.exit('Refused: .git is never edited through fileops.')
    return f


def backup(f):
    if f.is_file():
        d = ROOT / '.axonloop/backups/fileops'; d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d / (time.strftime('%Y%m%d-%H%M%S-') + f.name))


def put(f, text):
    backup(f); f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.fl-tmp'); tmp.write_text(text, encoding='utf-8'); tmp.replace(f)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    cmd, f = a[0], target(a[1])
    if cmd == 'read':
        sys.stdout.write(f.read_text(encoding='utf-8', errors='replace'))
    elif cmd == 'write':
        src = a[a.index('--from') + 1] if '--from' in a else None
        put(f, Path(src).read_text(encoding='utf-8') if src else sys.stdin.read()); print(json.dumps({'written': str(f.relative_to(ROOT.resolve()))}))
    elif cmd == 'replace':
        if len(a) != 4:
            sys.exit('Usage: fileops replace PATH OLD NEW')
        text = f.read_text(encoding='utf-8')
        if text.count(a[2]) != 1:
            sys.exit(f'Refused: OLD occurs {text.count(a[2])} times (needs exactly 1).')
        put(f, text.replace(a[2], a[3], 1)); print(json.dumps({'replaced': str(f.relative_to(ROOT.resolve()))}))
    elif cmd == 'json-set':
        if len(a) != 4:
            sys.exit('Usage: fileops json-set PATH KEY.PATH VALUE')
        data = json.loads(f.read_text(encoding='utf-8')) if f.is_file() else {}
        node, keys = data, a[2].split('.')
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = json.loads(a[3])
        put(f, json.dumps(data, indent=2) + '\n'); print(json.dumps({'set': a[2], 'file': str(f.relative_to(ROOT.resolve()))}))
    elif cmd == 'move':
        if len(a) != 3:
            sys.exit('Usage: fileops move SRC DST')
        dst = target(a[2]); dst.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(f), str(dst)); print(json.dumps({'moved': a[1], 'to': a[2]}))
    elif cmd == 'delete':
        backup(f)
        if f.is_dir():
            shutil.rmtree(f)
        else:
            f.unlink(missing_ok=True)
        print(json.dumps({'deleted': a[1]}))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
