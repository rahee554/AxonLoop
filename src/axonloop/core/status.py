"""What the Status page shows: MCP registration and a live probe, Claude Code and Codex, engine, update and runner state."""
import json, shutil, subprocess, sys, threading, time
from pathlib import Path
from axonloop.paths import ROOT, P, VERSION, cli_argv, cli_env

_cache = {}
_lock = threading.Lock()


def _cached(key, ttl, fn, force=False):
    with _lock:
        hit = _cache.get(key)
        if hit and not force and time.time() - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def _json(p):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def mcp_registration(root=None):
    root = Path(root or ROOT)
    f = root / '.mcp.json'
    srv = (_json(f).get('mcpServers') or {}).get('axonloop')
    return {'file': '.mcp.json', 'exists': f.is_file(), 'registered': bool(srv), 'command': ' '.join([srv.get('command', ''), *srv.get('args', [])]).strip() if srv else None}


def probe_mcp(timeout=20):
    """Start `axonloop mcp`, run initialize and tools/list, and report whether it answered."""
    msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'axonloop-status', 'version': VERSION}}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
    t0 = time.monotonic()
    try:
        r = subprocess.run(cli_argv('mcp'), cwd=ROOT, env=cli_env(), input=''.join(json.dumps(m) + '\n' for m in msgs), capture_output=True, text=True,
                           timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:200]}
    replies = {}
    for line in r.stdout.splitlines():
        try:
            m = json.loads(line)
            replies[m.get('id')] = m
        except ValueError:
            pass
    init, tools = replies.get(1), replies.get(2)
    if not init or 'result' not in init:
        return {'ok': False, 'error': (r.stderr.strip()[-300:] or 'no initialize reply'), 'ms': round((time.monotonic() - t0) * 1000)}
    res = init['result']
    return {'ok': True, 'ms': round((time.monotonic() - t0) * 1000), 'server': res.get('serverInfo', {}).get('name'), 'version': res.get('serverInfo', {}).get('version'),
            'protocol': res.get('protocolVersion'), 'tools': len((tools or {}).get('result', {}).get('tools', []))}


def _version(exe):
    try:
        r = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=8, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return (r.stdout or r.stderr).strip().splitlines()[0][:80] if (r.stdout or r.stderr).strip() else None
    except (OSError, subprocess.SubprocessError):
        return None


def cli_info(name):
    exe = shutil.which(name)
    if not exe:
        return {'found': False, 'path': None, 'version': None}
    return {'found': True, 'path': exe, 'version': _cached('ver-' + name, 600, lambda: _version(exe))}


def claude_info(policy, runner_state):
    settings = _json(ROOT / '.claude/settings.json')
    text = json.dumps(settings.get('hooks') or {})
    agents = len(list((ROOT / '.claude/agents').glob('*.md'))) if (ROOT / '.claude/agents').is_dir() else 0
    skills = len(list((ROOT / '.claude/skills').glob('*/SKILL.md'))) if (ROOT / '.claude/skills').is_dir() else 0
    mode = policy.get('mode', 'standard')
    env_flag = (settings.get('env') or {}).get('AXONLOOP_MODE') == 'autonomous'
    return {**cli_info('claude'), 'hooks': 'hook lifecycle' in text or 'hooks/lifecycle.py' in text, 'settings_file': (ROOT / '.claude/settings.json').is_file(),
            'agents': agents, 'skills': skills, 'policy_mode': mode, 'settings_mode': 'autonomous' if env_flag else 'normal',
            'settings_match': (mode == 'autonomous') == env_flag, 'trusted': runner_state.get('trusted'), 'trust_note': runner_state.get('trust_note', ''),
            'mcp_enabled': 'axonloop' in (settings.get('enabledMcpjsonServers') or [])}


def collect(policy, runner_state, probe=True, force=False):
    update = _json(P / 'runtime/update.json')
    return {'mcp': {**mcp_registration(), 'probe': _cached('mcp-probe', 30, probe_mcp, force) if probe else None},
            'claude': claude_info(policy, runner_state), 'codex': cli_info('codex'),
            'engine': {'version': VERSION, 'pinned': (P / 'VERSION').read_text(encoding='utf-8').strip() if (P / 'VERSION').is_file() else None,
                       'update_available': bool(update.get('available')), 'latest': update.get('latest'), 'checked_at': update.get('checked_at')},
            'runner': {k: runner_state.get(k) for k in ('running', 'state', 'runtime', 'cycles', 'reason', 'last_exit')},
            'python': sys.version.split()[0], 'root': str(ROOT)}
