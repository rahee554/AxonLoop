"""Machine-wide `axonloop` command (~/.axonloop/bin): inside a 0.6+ project it defers to the project's own
.axonloop/axonloop.py (its pinned version); elsewhere it runs the engine named in engines/current.txt."""
import os, runpy, sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
os.environ.setdefault('AXONLOOP_HOME', str(HOME))
cwd = Path.cwd().resolve()


def auto_update():
    """After a command: at most once a day, start `update auto-run --machine` detached (installs new releases side by side;
    needs a git clone setup, never runs under CI or with AXONLOOP_NO_AUTO_UPDATE=1). Any problem is ignored."""
    try:
        import json, subprocess, time
        if os.environ.get('AXONLOOP_NO_AUTO_UPDATE', '').strip().lower() not in ('', '0', 'false') or os.environ.get('CI', '').strip().lower() not in ('', '0', 'false'):
            return
        f = HOME / 'update-state.json'
        try:
            st = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            st = {}
        now = time.time()
        if now - float(st.get('epoch') or 0) < (3600 if st.get('offline') else 86400) or now - float(st.get('spawned_at') or 0) < 600:
            return
        cur = (HOME / 'engines/current.txt').read_text(encoding='utf-8').strip()
        eng = HOME / 'engines' / cur / 'axonloop'
        if not (eng / 'cli.py').is_file():
            return
        st['spawned_at'] = now
        f.write_text(json.dumps(st, indent=2) + '\n', encoding='utf-8')
        code = 'import sys;sys.path.insert(0,sys.argv.pop(1));from axonloop.cli import main;sys.exit(main(sys.argv[1:]))'
        subprocess.Popen([sys.executable, '-c', code, str(eng.parent), 'update', 'auto-run', '--machine'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, cwd=str(HOME), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception:
        pass


def run():
    for d in (cwd, *cwd.parents):
        fl = next((d / '.axonloop' / n for n in ('axonloop.py', 'fl.py') if (d / '.axonloop' / n).is_file()), None)
        if fl and not os.environ.get('AXONLOOP_GLOBAL'):
            sys.argv[0] = str(fl)
            runpy.run_path(str(fl), run_name='__main__')
            raise SystemExit(0)
    cur = (HOME / 'engines/current.txt').read_text(encoding='utf-8').strip() if (HOME / 'engines/current.txt').is_file() else ''
    engine = HOME / 'engines' / cur / 'axonloop'
    if not (engine / 'cli.py').is_file():
        sys.exit('No AxonLoop engine installed in ' + str(HOME / 'engines') + ': run `axonloop.cmd setup` from the AxonLoop repo.')
    sys.path.insert(0, str(engine.parent))
    from axonloop.cli import main
    sys.exit(main(sys.argv[1:]))


try:
    run()
finally:
    auto_update()
