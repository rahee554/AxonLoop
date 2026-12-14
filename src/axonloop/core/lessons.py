"""Lessons learned: short, deduplicated entries with a category, confidence and expiry.

Used by `axonloop.py learn`, the MCP tools, the dashboard and the cheap auto-capture hooks (failed tests, resolved blockers,
owner answers and decisions). Stored in .axonloop/project/lessons.json; the per-category summary is cached in
.axonloop/project/lessons-summary.json. Writes are atomic and lock-free so capture can run inside a plan transaction.
"""
import hashlib, json, re, time
from axonloop.paths import P

FILE = P / 'project/lessons.json'
SUMMARY = P / 'project/lessons-summary.json'
KINDS = ('worked', 'failed', 'convention')
CATEGORIES = {
    'workflow': 'How AxonLoop and the agents work best',
    'owner-style': "The owner's preferences and work style",
    'project': 'Domain and scope facts',
    'structure': 'Architecture, files and conventions',
    'errors': 'Failures and their root-cause fixes',
    'testing': 'Test strategy, flaky tests, tools',
    'performance': 'Speed, memory and cost',
    'tooling': 'Tools, builds and environment',
}
WEEK = 7 * 86400


def _read(p, default):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(p)


def load():
    d = _read(FILE, {'lessons': {}})
    d.setdefault('lessons', {})
    for x in d['lessons'].values():
        x.setdefault('category', 'project')
    return d


def tags_of(s):
    if isinstance(s, (list, tuple)):
        s = ','.join(map(str, s))
    return sorted({t.strip().lower() for t in (s or '').split(',') if t.strip()})


def _key(category, text):
    return hashlib.sha256((category + ' ' + re.sub(r'\W+', ' ', text.lower()).strip()).encode()).hexdigest()[:10]


def live(d, now=None):
    now = now or time.time()
    return [x for x in d['lessons'].values() if x['expires'] > now and x['confidence'] >= 0.2]


def add(text, category, tags='', kind='convention', task=None, confidence=0.6, days=90):
    text = (text or '').strip()
    if not text or len(text) > 300:
        raise ValueError('Lesson text is required, at most 300 characters')
    if category not in CATEGORIES:
        raise ValueError('Category is required: ' + ', '.join(CATEGORIES))
    if kind not in KINDS:
        raise ValueError('kind must be one of ' + ', '.join(KINDS))
    d, now = load(), time.time()
    lid = 'L-' + _key(category, text)
    x = d['lessons'].get(lid)
    if x:  # the same lesson again raises confidence and extends expiry
        x['confidence'] = min(1.0, round(x['confidence'] + 0.1, 2)); x['hits'] += 1
        x['tags'] = sorted(set(x['tags']) | set(tags_of(tags))); x['expires'] = now + days * 86400
        if task and task not in x['tasks']:
            x['tasks'].append(task)
        out = {'updated': lid, 'confidence': x['confidence'], 'category': category}
    else:
        d['lessons'][lid] = {'id': lid, 'text': text, 'category': category, 'kind': kind, 'tags': tags_of(tags), 'tasks': [task] if task else [],
                             'confidence': max(0.0, min(1.0, float(confidence))), 'hits': 1, 'created': now, 'expires': now + days * 86400}
        out = {'added': lid, 'category': category}
    _write(FILE, d)
    return out


def capture(text, category, tags='', kind='convention', task=None, confidence=0.5, days=90):
    """Best-effort auto-capture: never raises, so it cannot break the command that triggered it."""
    try:
        return add(text, category, tags, kind, task, confidence, days)
    except Exception:
        return None


def relevant(tags=(), category=None, limit=5, d=None):
    d = d or load(); tags = set(tags)
    pool = [x for x in live(d) if (not tags or tags & set(x['tags'])) and (not category or x['category'] == category)]
    pool.sort(key=lambda x: (len(tags & set(x['tags'])), x['confidence'], x['hits']), reverse=True)
    return pool[:limit]


def listing(tags='', category=None, limit=5):
    if category and category not in CATEGORIES:
        raise ValueError('Unknown category')
    return [{k: x[k] for k in ('id', 'category', 'kind', 'text', 'tags', 'confidence', 'hits', 'expires')} for x in relevant(tags_of(tags), category, max(1, min(int(limit), 200)))]


def adjust(lid, delta):
    d = load(); x = d['lessons'].get(lid or '')
    if not x:
        raise ValueError('Unknown lesson')
    x['confidence'] = round(max(0.0, min(1.0, x['confidence'] + delta)), 2)
    _write(FILE, d)
    return {lid: x['confidence']}


def delete(lid):
    d = load()
    if lid not in d['lessons']:
        raise ValueError('Unknown lesson')
    del d['lessons'][lid]; _write(FILE, d)
    return {'deleted': lid}


def distill(min_hits=2, category=None):
    out = {}
    for x in live(load()):
        if category and x['category'] != category:
            continue
        if x['hits'] >= min_hits or x['confidence'] >= 0.8:
            for t in x['tags'] or ['general']:
                out.setdefault(x['category'], {}).setdefault(t, []).append(x['text'])
    return {'candidates': out, 'next': 'Fold each group into the matching skill, agent or AGENTS.md rule, then refute or let expire.'}


def prune(apply=False):
    d = load(); alive = {x['id'] for x in live(d)}; gone = [k for k in d['lessons'] if k not in alive]
    if apply and gone:
        for k in gone:
            del d['lessons'][k]
        _write(FILE, d)
    return {'applied': apply, 'pruned': gone}


def _trend(now_n, before_n):
    if now_n and not before_n:
        return 'new'
    return 'up' if now_n > before_n else 'down' if now_n < before_n else 'flat'


def summary(refresh=False):
    """Per category: count, average confidence, 1-3 summary lines (strongest lessons), and a trend (new this week vs the week before)."""
    d = load(); now = time.time(); lessons = live(d)
    sig = hashlib.sha256(json.dumps(sorted((x['id'], x['confidence'], x['hits']) for x in lessons)).encode()).hexdigest()[:12]
    cached = _read(SUMMARY, {})
    if not refresh and cached.get('sig') == sig and now - cached.get('at', 0) < 3600:
        return cached
    cats = {}
    for c, label in CATEGORIES.items():
        xs = [x for x in lessons if x['category'] == c]
        xs.sort(key=lambda x: (x['confidence'] * (1 + 0.2 * x['hits'])), reverse=True)
        recent = sum(x['created'] > now - WEEK for x in xs); before = sum(now - 2 * WEEK < x['created'] <= now - WEEK for x in xs)
        cats[c] = {'label': label, 'count': len(xs), 'confidence': round(sum(x['confidence'] for x in xs) / len(xs), 2) if xs else None,
                   'lines': [x['text'][:140] for x in xs[:3]], 'trend': _trend(recent, before) if xs else 'none', 'new_7d': recent}
    out = {'at': now, 'sig': sig, 'total': len(lessons), 'categories': cats}
    _write(SUMMARY, out)
    return out
