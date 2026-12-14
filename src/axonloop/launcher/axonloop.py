"""AxonLoop launcher: runs the engine version this project pins (.axonloop/VERSION). Standard library only.

Engine order: .axonloop/engine/axonloop (vendored), $AXONLOOP_HOME|~/.axonloop/engines/<pin>/axonloop,
the newest installed engine with the same major.minor, then an importable `axonloop` package.
"""
import os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is named axonloop.py, so its own folder must not stay on sys.path: `import axonloop` would find
# the launcher instead of the engine package when the engine is only importable (pip install, PYTHONPATH).
sys.path[:] = [p for p in sys.path if not p or Path(p).resolve() != HERE]
PIN = (HERE / 'VERSION').read_text(encoding='utf-8').strip() if (HERE / 'VERSION').is_file() else ''
ENGINES = Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop') / 'engines'


def vt(v):
    try:
        return tuple(int(x) for x in v.split('.')[:3])
    except ValueError:
        return ()


engine = next((e for e in [HERE / 'engine/axonloop'] + [ENGINES / PIN / 'axonloop'] * bool(PIN) if (e / 'cli.py').is_file()), None)
if engine is None and vt(PIN):
    found = [e for e in ENGINES.glob('*/axonloop') if (e / 'cli.py').is_file() and vt(e.parent.name)[:1] == vt(PIN)[:1]]
    same = [e for e in found if vt(e.parent.name)[:2] == vt(PIN)[:2]]  # same major.minor first, else the newest of the same major
    engine = max(same or found, key=lambda e: vt(e.parent.name), default=None)
    if engine:
        print(f'AxonLoop {PIN} is not installed; using {engine.parent.name}.' + ('' if same else ' Run `python .axonloop/axonloop.py update apply` to move this project to it.'), file=sys.stderr)
if sys.argv[1:2] in (['dashboard'], ['hub']) and not {'--port', '--internal'} & set(sys.argv):
    # One hub per machine, always on the global current engine, whatever this project pins.
    try:
        cur = (ENGINES / 'current.txt').read_text(encoding='utf-8').strip()
        if (ENGINES / cur / 'axonloop/cli.py').is_file():
            engine = ENGINES / cur / 'axonloop'
    except OSError:
        pass
if engine:
    sys.path.insert(0, str(engine.parent))
os.environ['AXONLOOP_PROJECT'] = str(HERE.parent)
try:
    if sys.argv[1:3] == ['hook', 'lifecycle']:  # runs on every tool call: a minimal entry that skips importing the whole CLI
        try:
            from axonloop import hookfast
        except ImportError:  # an older engine without it: the normal path below handles the hook
            hookfast = None
        if hookfast:
            sys.exit(hookfast.lifecycle(sys.argv[3:]))
    from axonloop.cli import main
except ImportError:
    sys.exit(f'AxonLoop: no engine found for {PIN or "(no .axonloop/VERSION)"} (it is not installed). Install it once per machine: '
             'clone the AxonLoop repo and run `axonloop.cmd setup` (or `python -m axonloop setup` with src on PYTHONPATH); '
             'on CI, commit a vendored engine with `axonloop.py vendor`.')
sys.exit(main(sys.argv[1:]))
