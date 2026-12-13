"""Tiny append-only text logs under .axonloop/logs (hooks.log, maintenance.log). Never raises: logging must not break a hook."""
import time
from axonloop.paths import P

LOGS = P / 'logs'
MAX_BYTES = 512 * 1024  # when a log passes this size the older half is dropped


def append(name, message):
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        f = LOGS / name
        line = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + ' '.join(str(message).split())[:600] + '\n'
        with open(f, 'a', encoding='utf-8') as out:
            out.write(line)
        if f.stat().st_size > MAX_BYTES:
            tail = f.read_bytes()[-MAX_BYTES // 2:]
            tail = tail[tail.find(b'\n') + 1:]
            f.write_bytes(tail)
    except OSError:
        pass
