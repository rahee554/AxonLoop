"""Open this project's dashboard.

Default: one hub port for every project (http://127.0.0.1:8765/p/<key>/). The hub starts each project's own
server on a private port when it is first opened.
  --internal / --port N   run only this project's server (used by the hub, tests and scripts)
"""
import runpy, sys
from pathlib import Path
F = Path(__file__).resolve().parents[1]
args = sys.argv[1:]
if '-h' in args or '--help' in args:
    print(__doc__.strip() + '\n  --host H       bind address (default 127.0.0.1; any other host requires the token printed at start)\n  --no-browser   do not open a browser')
    raise SystemExit(0)
if '--internal' in args or ('--port' in args and '--host' not in args):
    sys.argv = [sys.argv[0]] + [a for a in args if a != '--internal'] + (['--no-browser'] if '--internal' in args and '--no-browser' not in args else [])
    runpy.run_path(str(F / 'dashboard/server.py'), run_name='__main__')
else:
    from axonloop.core import registry; from axonloop.dashboard import hub; 
    from axonloop.paths import ROOT as _ROOT
    ROOT = _ROOT
    port = 8765
    if (ROOT / '.axonloop/project').is_dir() or (ROOT / '.axonloop/config').is_dir():
        from axonloop.core.task_manager import read, load, ENV
        pj = read()['project']
        registry.register(ROOT, pj.get('name') if pj.get('onboarded') else ROOT.name)
        port = load(ENV)['dashboard'].get('preferred_port', 8765)
    else:  # run from outside any project: the hub still opens, on the most recently used project
        from axonloop.core import hubctl as _h
        ROOT = Path(_h._recent_root() or ROOT)
    port = int(args[args.index('--port') + 1]) if '--port' in args else port
    host = args[args.index('--host') + 1] if '--host' in args and args.index('--host') + 1 < len(args) else '127.0.0.1'
    browser = '--no-browser' not in args
    # One hub for the whole machine, always on the global current engine, whichever project (and pin) asked for it.
    from axonloop.core import hubctl; import webbrowser
    from axonloop.paths import VERSION
    cur_v, cur_engine = hubctl.current_engine()
    local = host in ('127.0.0.1', 'localhost', '::1')
    url = f'http://127.0.0.1:{port}/'
    ident = hubctl.identity(port) if local and not hubctl._isolated() else None
    if ident and ident.get('hub') is True:
        running_v = ident.get('engine')
        if cur_v and (not running_v or hubctl.vt(running_v) < hubctl.vt(cur_v)):
            r = hubctl.restart_hub(force=True)
            print(f'AxonLoop hub on {running_v or "an old engine"} replaced by {cur_v}: {r.get("hub")}', flush=True)
        print('AxonLoop hub: ' + url, flush=True)
        if browser:
            webbrowser.open(url)
        raise SystemExit(0)
    if cur_v and cur_engine and hubctl.vt(VERSION) != hubctl.vt(cur_v) and not hubctl._isolated():
        # this project pins another engine: the hub itself still runs the global one
        ok = hubctl.start_hub(ROOT, port, host, cur_engine)
        print(f'AxonLoop hub ({cur_v}): {url}' if ok else 'AxonLoop hub did not start: run `axonloop dashboard` again', flush=True)
        if ok and browser:
            webbrowser.open(url)
        raise SystemExit(0 if ok else 1)
    raise SystemExit(hub.main(ROOT, port, browser=browser, host=host))
