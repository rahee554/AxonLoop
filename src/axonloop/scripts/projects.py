"""List, register or discover the AxonLoop projects on this machine (the dashboard hub shows every registered one).

  python .axonloop/fl.py projects                 # list projects and dashboard status
  python .axonloop/fl.py projects register [DIR]  # register this project (or DIR)
  python .axonloop/fl.py projects scan DIR...     # find AxonLoop projects under DIR (3 levels) and register them
  python .axonloop/fl.py projects --prune         # forget projects whose folder is gone
"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from registry import projects, forget, register, known
from axonloop.paths import ROOT, is_project

SKIP = {'node_modules', 'vendor', 'target', '.git', '.venv', 'dist', 'build', '__pycache__'}


def scan(base, depth=3):
    found = []
    for cur, dirs, _ in os.walk(base):
        rel = Path(cur).relative_to(base)
        p = Path(cur)
        # skip the AxonLoop engine repo itself and throwaway temp projects (tests)
        if (p / '.axonloop/fl.py').is_file() and not (p / 'src/axonloop/cli.py').is_file() and not p.name.startswith(('fl-', 'axonloop-tests-', 'tmp')):
            found.append(p)
        dirs[:] = [d for d in dirs if d not in SKIP and not (d.startswith('.') and d != '.axonloop') and len(rel.parts) < depth]
    return found


def main() -> int:
    a = sys.argv[1:]
    if a and a[0] == 'register':
        root = Path(a[1]).resolve() if len(a) > 1 else ROOT
        if not is_project(root):
            print('Not an AxonLoop project: ' + str(root), file=sys.stderr); return 1
        register(root, root.name)
        print(json.dumps({'registered': str(root), 'known': known(root)})); return 0
    if a and a[0] == 'scan':
        out = []
        for base in a[1:] or [str(Path.home())]:
            for root in scan(Path(base).resolve()):
                if not known(root):
                    register(root, root.name); out.append(str(root))
        print(json.dumps({'registered': out})); return 0
    if '--prune' in a:
        import registry
        gone = [r for r in registry._load() if not Path(r, '.axonloop').is_dir()]
        for root in gone:
            forget(root)
        print(json.dumps({'pruned': gone}))
        return 0
    print(json.dumps(projects(ROOT), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
