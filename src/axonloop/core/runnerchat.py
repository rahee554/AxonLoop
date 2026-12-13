"""Owner <-> runner chat files under .axonloop/runtime/runner/: inbox.jsonl, delivered.json, chat.jsonl. Stdlib only.

Writes are single appended lines (messages) or temp file + replace (delivered ids), so a reader never sees a torn record.
"""
import json, secrets, threading, time
from pathlib import Path

MAX_TEXT = 4000
_lock = threading.Lock()
HEADING = 'Messages from the owner (answer them in your reply)'


def validate_text(text):
    """Return the cleaned text or raise ValueError."""
    if not isinstance(text, str):
        raise ValueError('text must be a string')
    t = text.replace('\r\n', '\n').replace('\r', '\n').strip()
    if not t:
        raise ValueError('text must not be empty')
    if len(t) > MAX_TEXT:
        raise ValueError(f'text must be at most {MAX_TEXT} characters')
    if any((ord(c) < 32 and c != '\n') or ord(c) == 127 for c in t):
        raise ValueError('text must not contain control characters')
    return t


def _append(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + '\n'
    with _lock, open(path, 'a', encoding='utf-8', newline='\n') as f:
        f.write(line)


def _records(path):
    out = []
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return out
    for l in lines:
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def add_message(d, text):
    """Owner message: inbox for the next cycle plus a chat record. Returns the inbox record."""
    d = Path(d); t = validate_text(text)
    rec = {'id': f"m{int(time.time() * 1000):x}{secrets.token_hex(3)}", 'ts': time.time(), 'text': t}
    _append(d / 'inbox.jsonl', rec)
    _append(d / 'chat.jsonl', {'role': 'user', 'text': t, 'ts': rec['ts'], 'id': rec['id']})
    return rec


def _delivered(d):
    try:
        v = json.loads((Path(d) / 'delivered.json').read_text(encoding='utf-8'))
        return set(v) if isinstance(v, list) else set()
    except (OSError, ValueError):
        return set()


def pending(d):
    done = _delivered(d)
    return [r for r in _records(Path(d) / 'inbox.jsonl') if r.get('id') not in done and isinstance(r.get('text'), str)]


def mark_delivered(d, ids):
    d = Path(d); ids = _delivered(d) | set(ids)
    keep = sorted(ids)[-2000:]
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / 'delivered.tmp'
    with _lock:
        tmp.write_text(json.dumps(keep), encoding='utf-8'); tmp.replace(d / 'delivered.json')


def prompt_block(msgs):
    if not msgs:
        return ''
    body = '\n'.join(f"- {m['text']}" for m in msgs)
    return f"\n\n## {HEADING}\n{body}\n"


def last_agent_text(log):
    """Last assistant text in a stream-json log, else the result text, else the last plain line; '' if nothing."""
    try:
        raw = Path(log).read_bytes()[-400000:].decode('utf-8', 'replace').splitlines()
    except OSError:
        return ''
    text = result = plain = ''
    for l in raw:
        l = l.strip()
        if not l:
            continue
        try:
            e = json.loads(l)
        except ValueError:
            plain = l; continue
        if not isinstance(e, dict):
            continue
        if e.get('type') == 'assistant':
            parts = [c.get('text', '') for c in (e.get('message') or {}).get('content', []) if isinstance(c, dict) and c.get('type') == 'text']
            t = '\n'.join(p.strip() for p in parts if p.strip())
            if t:
                text = t
        elif e.get('type') == 'result' and isinstance(e.get('result'), str) and e['result'].strip():
            result = e['result'].strip()
    return (text or result or plain)[:4000]


def add_agent_reply(d, log, cycle, code):
    t = last_agent_text(log) if log else ''
    if not t:
        t = f'Cycle {cycle} ended (exit code {code}) without a final message.'
    _append(Path(d) / 'chat.jsonl', {'role': 'agent', 'text': t, 'ts': time.time()})


def chat(d, limit=200):
    return [{'role': r.get('role', 'agent'), 'text': r.get('text', ''), 'ts': r.get('ts')} for r in _records(Path(d) / 'chat.jsonl')[-limit:]]


def tail_log(log, base, lines):
    """Last `lines` lines of `log`, only when it is a file inside `base`. Returns a list of strings."""
    n = max(1, min(int(lines), 1000))
    p = Path(log).resolve(); b = Path(base).resolve()
    if not p.is_relative_to(b) or not p.is_file():
        raise ValueError('No runner log available')
    with open(p, 'rb') as f:
        f.seek(0, 2); size = f.tell(); f.seek(max(0, size - 400000))
        raw = f.read().decode('utf-8', 'replace').splitlines()
    return [l[:4000] for l in raw[-n:]]
