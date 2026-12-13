"""Dashboard endpoints added in 0.7.0: MCP status, update info and project settings. Stdlib only, no processes started."""
import json, shutil
from pathlib import Path

SETTING_KEYS = {'remote_control': bool, 'auto_update': bool, 'runner_runtime': str, 'runner_model': str, 'runner_effort': str, 'concurrency': int}
DEFAULTS = {'remote_control': False, 'auto_update': False, 'runner_runtime': 'claude', 'runner_model': 'haiku', 'runner_effort': 'low', 'concurrency': 3}
RUNNER_MODELS = ('haiku', 'sonnet', 'opus')


def mcp_status(root):
    root = Path(root); f = root / '.mcp.json'
    if not f.is_file():
        return {'servers': [{'name': 'axonloop', 'status': 'unknown', 'detail': 'No .mcp.json in this project'}]}
    try:
        servers = json.loads(f.read_text(encoding='utf-8')).get('mcpServers') or {}
        entry = servers.get('axonloop') if isinstance(servers, dict) else None
    except (OSError, ValueError, AttributeError):
        return {'servers': [{'name': 'axonloop', 'status': 'disconnected', 'detail': '.mcp.json is not valid JSON'}]}
    if not isinstance(entry, dict):
        return {'servers': [{'name': 'axonloop', 'status': 'disconnected', 'detail': 'No axonloop entry in .mcp.json'}]}
    cmd = entry.get('command')
    if not isinstance(cmd, str) or not cmd:
        return {'servers': [{'name': 'axonloop', 'status': 'disconnected', 'detail': 'axonloop entry has no command'}]}
    ok = bool(shutil.which(cmd)) or Path(cmd).is_file() or (root / cmd).is_file()
    return {'servers': [{'name': 'axonloop', 'status': 'connected' if ok else 'disconnected',
                         'detail': cmd if ok else f'Command not found: {cmd}'}]}


def update_info(forge, version=''):
    try:
        u = json.loads((Path(forge) / 'runtime/update.json').read_text(encoding='utf-8'))
        if not isinstance(u, dict):
            u = {}
    except (OSError, ValueError):
        u = {}
    cur = str(u.get('current') or version or ''); latest = str(u.get('latest') or cur)
    return {'available': bool(u.get('available')), 'current': cur, 'latest': latest}


def read_settings(forge):
    try:
        v = json.loads((Path(forge) / 'settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        v = {}
    out = dict(DEFAULTS)
    if isinstance(v, dict):
        out.update({k: v[k] for k in SETTING_KEYS if k in v and _valid(k, v[k])})
    return out


def _valid(k, v):
    if k in ('remote_control', 'auto_update'):
        return type(v) is bool
    if k == 'runner_runtime':
        return v in ('claude', 'codex')
    if k == 'runner_model':
        return v in RUNNER_MODELS
    if k == 'runner_effort':
        return v in ('low', 'medium', 'high')
    return type(v) is int and 1 <= v <= 5


def write_settings(forge, x):
    """Validate a partial update and store it. Raises ValueError (HTTP 400) on unknown keys or bad values."""
    if not isinstance(x, dict):
        raise ValueError('JSON object required')
    bad = [k for k in x if k not in SETTING_KEYS]
    if bad:
        raise ValueError('Unknown setting: ' + ', '.join(sorted(map(str, bad))))
    for k, v in x.items():
        if not _valid(k, v):
            raise ValueError(f'Invalid value for {k}')
    cur = read_settings(forge); cur.update(x)
    f = Path(forge) / 'settings.json'; f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix('.tmp'); tmp.write_text(json.dumps(cur, indent=2), encoding='utf-8'); tmp.replace(f)
    return cur
