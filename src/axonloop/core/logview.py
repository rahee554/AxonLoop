"""Read-only views of the project's logs for the dashboard: runner, maintenance and hooks, with tail and filter."""
import json, re
from pathlib import Path
from axonloop.paths import P

RUNNER = P / 'runtime/runner'
LOGS = P / 'logs'
SOURCES = {'runner': 'Runner', 'maintenance': 'Maintenance', 'hooks': 'Hooks'}
FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$')
MAX_TAIL = 2000
MAX_READ = 1024 * 1024


def _files(source):
    if source == 'runner':
        return sorted(RUNNER.glob('run-*.log'), key=lambda f: f.name, reverse=True)[:20]
    name = {'maintenance': 'maintenance.log', 'hooks': 'hooks.log'}.get(source)
    return [LOGS / name] if name and (LOGS / name).is_file() else []


def sources():
    out = []
    for sid, label in SOURCES.items():
        fs = _files(sid)
        out.append({'id': sid, 'label': label, 'files': [{'name': f.name, 'size': f.stat().st_size, 'mtime': f.stat().st_mtime} for f in fs]})
    return out


def _short(line):
    try:
        from runner import _short as short
        return short(line)
    except Exception:
        return line[:300]


def read(source, file=None, tail=300, q=''):
    """{'file', 'lines', 'total', 'matched'}: the last `tail` lines that contain `q` (case-insensitive)."""
    if source not in SOURCES:
        raise ValueError('Unknown log source')
    fs = _files(source)
    if file:
        if not FILE.fullmatch(file):
            raise ValueError('Invalid file name')
        fs = [f for f in fs if f.name == file]
    if not fs:
        return {'file': None, 'lines': [], 'total': 0, 'matched': 0}
    f = fs[0]
    size = f.stat().st_size
    with open(f, 'rb') as fh:
        fh.seek(max(0, size - MAX_READ))
        raw = fh.read().decode('utf-8', 'replace').splitlines()
    if size > MAX_READ:
        raw = raw[1:]
    lines = [_short(x) for x in raw if x.strip()] if source == 'runner' else [x for x in raw if x.strip()]
    total = len(lines)
    q = (q or '').strip().casefold()[:200]
    if q:
        lines = [x for x in lines if q in x.casefold()]
    tail = max(1, min(int(tail), MAX_TAIL))
    return {'file': f.name, 'lines': lines[-tail:], 'total': total, 'matched': len(lines), 'size': size}


def stamp():
    out = []
    for sid in SOURCES:
        for f in _files(sid)[:1]:
            st = f.stat()
            out.append((st.st_mtime_ns, st.st_size))
    return tuple(out)
