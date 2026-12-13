"""Global learning: privacy-redacted observations kept under AXONLOOP_HOME/learning, summarized for the owner to send upstream.

Nothing here touches the network. `send` only writes an outbox file and prints instructions.
"""
import argparse, hashlib, json, os, re, secrets, sys
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = ('bug', 'docs', 'settings', 'agents', 'performance', 'ux', 'workflow', 'security', 'other')
REPO_URL = 'https://github.com/rahee554/AxonLoop'  # text only; never opened by the engine

_PATH = re.compile(r'(?:[A-Za-z]:[\\/][^\s"\'<>|]*)|(?:(?<![\w.])/(?:home|Users)/[^\s"\'<>|]*)')
_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_KEYWORD = re.compile(r'(?i)\b(token|key|secret|password)\b(\s*[:=]?\s*)(\S+)')
_LONG = re.compile(r'[A-Fa-f0-9]{32,}|[A-Za-z0-9+/_-]{32,}={0,2}')


def home():
    return Path(os.environ.get('AXONLOOP_HOME') or Path.home() / '.axonloop')


def _dir():
    return home() / 'learning'


def _file():
    return _dir() / 'observations.jsonl'


def redact(text):
    text = _PATH.sub('<path>', text or '')
    text = _EMAIL.sub('<email>', text)
    text = _KEYWORD.sub(lambda m: m.group(1) + m.group(2) + '<redacted>', text)
    return _LONG.sub('<redacted>', text)


def enabled():
    try:
        s = json.loads((home() / 'settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return True
    v = s.get('learning', {}).get('enabled') if isinstance(s.get('learning'), dict) else s.get('learning.enabled')
    if v is None:
        v = s.get('learning.enabled')
    return v is not False


def _version():
    try:
        return (Path(__file__).resolve().parent.parent / 'VERSION').read_text().strip()
    except OSError:
        return 'unknown'


def _project_name():
    try:
        from axonloop import paths
        return Path(paths.ROOT).name
    except Exception:
        return Path.cwd().name


def read_all():
    try:
        lines = _file().read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _write_all(recs):
    _dir().mkdir(parents=True, exist_ok=True)
    _file().write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in recs), encoding='utf-8')


def add(category, summary, detail='', project=None):
    if category not in CATEGORIES:
        raise ValueError('Unknown category %r. Use one of: %s' % (category, ', '.join(CATEGORIES)))
    if not enabled():
        raise PermissionError('Global learning is disabled (learning.enabled=false in settings.json).')
    summary = redact(summary).strip()[:200]
    if not summary:
        raise ValueError('summary is required')
    rec = {'id': secrets.token_hex(4), 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
           'category': category, 'summary': summary}
    detail = redact(detail).strip()[:2000]
    if detail:
        rec['detail'] = detail
    rec.update(engine_version=_version(),
               project_hash=hashlib.sha256((project or _project_name()).encode('utf-8')).hexdigest()[:12], status='open')
    _dir().mkdir(parents=True, exist_ok=True)
    with _file().open('a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return rec


def listing(status=None):
    return [r for r in read_all() if not status or r.get('status') == status]


def summary_md(recs=None):
    recs = read_all() if recs is None else recs
    opn = [r for r in recs if r.get('status') == 'open']
    lines = ['# AxonLoop learning summary', '', 'Engine version: ' + _version(),
             'Total observations: %d (open %d, sent %d, pr-opened %d)' % (
                 len(recs), len(opn), sum(r.get('status') == 'sent' for r in recs), sum(r.get('status') == 'pr-opened' for r in recs)), '']
    for c in CATEGORIES:
        allc = [r for r in recs if r.get('category') == c]
        if not allc:
            continue
        oc = [r for r in opn if r.get('category') == c]
        lines += ['## %s (%d total, %d open)' % (c, len(allc), len(oc)), '']
        lines += ['- %s (%s, v%s)' % (r['summary'], r['id'], r.get('engine_version', '?')) +
                  (('\n  ' + r['detail'].replace('\n', '\n  ')) if r.get('detail') else '') for r in oc]
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def send():
    recs = read_all()
    opn = [r for r in recs if r.get('status') == 'open']
    if not opn:
        return None, 0
    out = _dir() / 'outbox'
    out.mkdir(parents=True, exist_ok=True)
    path = out / ('summary-%s.md' % datetime.now(timezone.utc).strftime('%Y-%m-%d'))
    path.write_text(summary_md(recs), encoding='utf-8')
    for r in opn:
        r['status'] = 'sent'
    _write_all(recs)
    return path, len(opn)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='axonloop learning', description='Global, privacy-redacted learning observations.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add'); a.add_argument('--category', required=True); a.add_argument('--summary', required=True); a.add_argument('--detail', default='')
    l = sub.add_parser('list'); l.add_argument('--status', choices=['open', 'sent', 'pr-opened'])
    sub.add_parser('summary'); sub.add_parser('send')
    ns = ap.parse_args(argv)
    if ns.cmd == 'add':
        try:
            r = add(ns.category, ns.summary, ns.detail)
        except (ValueError, PermissionError) as e:
            print(e, file=sys.stderr); return 1
        print('Recorded %s [%s] %s' % (r['id'], r['category'], r['summary'])); return 0
    if ns.cmd == 'list':
        for r in listing(ns.status):
            print('%s  %-9s %-11s %s' % (r['id'], r['status'], r['category'], r['summary']))
        return 0
    if ns.cmd == 'summary':
        print(summary_md(), end=''); return 0
    path, n = send()
    if not path:
        print('Nothing to send: no open observations.'); return 0
    print('Wrote %s (%d observations marked sent).' % (path, n))
    print('Next step: open a pull request on the AxonLoop GitHub repo (%s/compare) with that file attached,' % REPO_URL)
    print('or a new issue at %s/issues/new. AxonLoop did not push or open anything.' % REPO_URL)
    return 0


if __name__ == '__main__':
    sys.exit(main())
