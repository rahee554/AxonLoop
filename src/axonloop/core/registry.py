"""Per-user registry of AxonLoop projects, so one person can run many projects side by side.

Stored at ~/.axonloop/projects.json (override with AXONLOOP_HOME). Each project keeps its
own plan, state and dashboard port; the registry only stores root, name, URL and last-seen time.
"""
import hashlib, json, os, time, socket, tempfile
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')
FILE = HOME / 'projects.json'


def _load():
    try:
        data = json.loads(FILE.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    HOME.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=HOME, prefix='.projects-', suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, FILE)


def register(root, name, url=None):
    data = _load()
    key = str(Path(root).resolve())
    entry = data.get(key, {})
    entry.update(name=name, seen=time.time())
    if url is not None:
        entry['url'] = url
    data[key] = entry
    try:
        _save(data)
    except OSError:
        pass  # registry is a convenience; never break the dashboard over it


def _listening(url, root=None):
    """True only if a dashboard answers on url and, when root is given, it is that project's dashboard."""
    return _probe(url, root)[0]


def _probe(url, root=None):
    """(listening, engine version the server reports or None). Servers older than 0.6.9 report no engine."""
    try:
        parts = urlsplit(url)
        with socket.create_connection((parts.hostname, parts.port), timeout=0.15):
            pass
    except (OSError, ValueError, TypeError):
        return False, None
    if root is None:
        return True, None
    try:
        import urllib.request, urllib.error
        with urllib.request.urlopen(url.rstrip('/') + '/api/identity', timeout=0.5) as r:
            ident = json.loads(r.read().decode('utf-8'))
        got, eng = ident.get('root'), ident.get('engine')
        ok = bool(got) and str(Path(got).resolve()).casefold() == str(Path(root).resolve()).casefold()
        return ok, (eng if ok and isinstance(eng, str) and eng else None)
    except urllib.error.HTTPError as exc:
        return exc.code == 404, None  # a dashboard older than 0.5 (no /api/identity): trust the registry
    except Exception:
        return False, None


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _meta(root):
    """Cheap per-project facts read from small files only (never the plan): version, update, summary."""
    r = Path(root, '.axonloop')
    try:
        ver = (r / 'VERSION').read_text(encoding='utf-8').strip()
    except OSError:
        ver = ''
    up = _read(r / 'runtime/update.json') or {}
    env = _read(r / 'config/environment.json') or {}
    return {'version': ver, 'update': up.get('latest') if up.get('available') else None, 'mode': env.get('mode'),
            'summary': _read(r / 'runtime/summary.json')}


def write_summary(root, data):
    """Each dashboard publishes a tiny summary of its project for the other dashboards' project lists."""
    p = Path(root, '.axonloop/runtime/summary.json')
    try:
        if _read(p) != data:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix('.tmp'); tmp.write_text(json.dumps(data), encoding='utf-8'); tmp.replace(p)
    except OSError:
        pass


def known(root):
    return str(Path(root).resolve()) in _load()


def projects(current=None):
    out = []
    cur = str(Path(current).resolve()) if current else None
    for root, e in _load().items():
        exists = Path(root, '.axonloop').is_dir()
        if not exists:
            continue  # folder gone (deleted or a temp test project); `projects.py --prune` removes it for good
        url = e.get('url')
        meta = _meta(root)
        online, engine = _probe(url, root) if url else (False, None)
        out.append({**meta, 'pinned': meta['version'] or None, 'engine': engine,
                    'key': hashlib.sha1(str(Path(root).resolve()).casefold().encode()).hexdigest()[:10], 'root': root, 'name': e.get('name') or Path(root).name, 'url': url,
                    'online': online, 'exists': exists,
                    'current': root == cur, 'seen': e.get('seen', 0)})
    out.sort(key=lambda x: (not x['current'], not x['online'], -x['seen']))
    return out


def forget(root):
    data = _load()
    if data.pop(str(Path(root).resolve()), None) is not None:
        _save(data)
        return True
    return False
