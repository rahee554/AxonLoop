"""The project plan in SQLite (standard library): `.axonloop/project/plan.db`.

The plan engine still sees one dict (`tasks`, `events`, `decisions`, ...), so no caller changes. Underneath, every task is a
row, events are an append-only table, and a transaction writes only what changed instead of rewriting the whole file.
`BEGIN IMMEDIATE` on this database is also the plan lock, so there is no separate lock file and a crash never leaves a
half-written plan (WAL journal).

    load(conn)            -> (state dict, snapshot)   inside a transaction
    diff(state, snapshot) -> list of (sql, params)    what to write; empty when nothing changed
    open_db(create)       -> connection or None       imports an old plan.json once
    export_json / export_markdown                     deterministic text for review and diffs (`project export`)

Events older than EVENT_WINDOW stay in the table but are not loaded into the dict (the dashboard shows the latest ones);
`archived_events()` returns them for the audit.
"""
import json, os, sqlite3
from pathlib import Path

EVENT_WINDOW = 400
LIST_SECTIONS = ('decisions', 'commits')                  # append-only in practice; any other change rewrites the section
DICT_SECTIONS = ('questions', 'tests', 'backups', 'findings')
SECTIONS = ('tasks', 'events') + LIST_SECTIONS + DICT_SECTIONS
SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, status TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 50, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status);
CREATE TABLE IF NOT EXISTS items(section TEXT NOT NULL, key TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(section, key));
CREATE TABLE IF NOT EXISTS lists(seq INTEGER PRIMARY KEY AUTOINCREMENT, section TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lists_section ON lists(section, seq);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, task TEXT, action TEXT, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_task ON events(task);
'''
SCHEMA_VERSION = 1


def ser(x):
    """The one serializer: equal values give equal text, so text equality means "unchanged"."""
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def paths(project_dir):
    d = Path(project_dir)
    return d / 'plan.db', d / 'plan.json'


def _connect(db):
    c = sqlite3.connect(str(db), timeout=15, isolation_level=None)  # we manage transactions ourselves
    c.execute('PRAGMA busy_timeout=15000')
    return c


def _ensure_schema(c):
    if c.execute('PRAGMA user_version').fetchone()[0] < SCHEMA_VERSION:
        c.execute('PRAGMA journal_mode=WAL')  # stored in the file: set once
        c.executescript(SCHEMA)
        c.execute(f'PRAGMA user_version={SCHEMA_VERSION}')


def exists(project_dir):
    db, old = paths(project_dir)
    return db.is_file() or old.is_file()


def open_db(project_dir, create=False, initial=None):
    """Connection to the plan database, or None when there is no plan and `create` is false.

    An old `plan.json` is imported into the database the first time it is opened (inside an exclusive transaction, so
    two processes never import twice) and then renamed to `plan.json.imported`. Nothing reads or writes plan.json again."""
    db, old = paths(project_dir)
    if not db.is_file() and not old.is_file() and not create:
        return None
    db.parent.mkdir(parents=True, exist_ok=True)
    c = _connect(db)
    try:
        _ensure_schema(c)
        if old.is_file():
            c.execute('BEGIN IMMEDIATE')
            try:
                if old.is_file() and c.execute('SELECT COUNT(*) FROM meta').fetchone()[0] == 0:  # not imported by another process meanwhile
                    _import_json(c, json.loads(old.read_text(encoding='utf-8')), Path(project_dir))
                c.execute('COMMIT')
            except BaseException:
                c.execute('ROLLBACK')
                raise
            try:
                os.replace(old, old.with_name('plan.json.imported'))
            except OSError:
                pass  # a second process renamed it first, or it is locked: harmless, the database is now the plan
        elif create and c.execute('SELECT COUNT(*) FROM meta').fetchone()[0] == 0 and initial is not None:
            c.execute('BEGIN IMMEDIATE')
            try:
                if c.execute('SELECT COUNT(*) FROM meta').fetchone()[0] == 0:
                    for op in diff(initial, empty_snapshot()):
                        c.execute(*op)
                c.execute('COMMIT')
            except BaseException:
                c.execute('ROLLBACK')
                raise
    except BaseException:
        c.close()
        raise
    return c


def empty_snapshot():
    return {'meta': {}, 'tasks': {}, 'items': {s: {} for s in DICT_SECTIONS}, 'lists': {s: [] for s in LIST_SECTIONS}, 'events': [], 'events_first_seq': None}


def _import_json(c, state, project_dir):
    """Old plan.json (plus the JSON-lines event archive it was trimmed into) -> rows."""
    state = dict(state)
    arch = []
    for f in sorted((Path(project_dir) / 'history').glob('events-*.jsonl')):
        arch += [json.loads(l) for l in f.read_text(encoding='utf-8').splitlines() if l.strip()]
    state['events'] = arch + list(state.get('events') or [])
    for op in diff(state, empty_snapshot()):
        c.execute(*op)


def load(c):
    """(state, snapshot) as of now; call inside a transaction for a consistent view."""
    meta = {k: v for k, v in c.execute('SELECT key, value FROM meta')}
    tasks = {k: v for k, v in c.execute('SELECT id, body FROM tasks ORDER BY rowid')}
    items = {s: {k: v for k, v in c.execute('SELECT key, body FROM items WHERE section=? ORDER BY rowid', (s,))} for s in DICT_SECTIONS}
    lists = {s: [v for (v,) in c.execute('SELECT body FROM lists WHERE section=? ORDER BY seq', (s,))] for s in LIST_SECTIONS}
    rows = list(c.execute('SELECT seq, body FROM events ORDER BY seq DESC LIMIT ?', (EVENT_WINDOW,)))[::-1]
    events = [b for _, b in rows]
    s = {k: json.loads(v) for k, v in meta.items()}
    s['tasks'] = {k: json.loads(v) for k, v in tasks.items()}
    s['events'] = [json.loads(b) for b in events]
    for sec in LIST_SECTIONS:
        s[sec] = [json.loads(b) for b in lists[sec]]
    for sec in DICT_SECTIONS:
        s[sec] = {k: json.loads(v) for k, v in items[sec].items()}
    s['events_archived'] = c.execute('SELECT COUNT(*) FROM events').fetchone()[0] - len(events)
    snap = {'meta': meta, 'tasks': tasks, 'items': items, 'lists': lists, 'events': events, 'events_first_seq': rows[0][0] if rows else None}
    return s, snap


def diff(s, snap):
    """The writes that turn the stored plan (snapshot) into `s`. Unchanged tasks, items and events produce nothing."""
    ops = []
    meta_new = {k: ser(v) for k, v in s.items() if k not in SECTIONS and k != 'events_archived'}
    for k, v in meta_new.items():
        if snap['meta'].get(k) != v:
            ops.append(('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v)))
    for k in snap['meta']:
        if k not in meta_new:
            ops.append(('DELETE FROM meta WHERE key=?', (k,)))
    tasks = s.get('tasks') or {}
    for k, t in tasks.items():
        b = ser(t)
        if snap['tasks'].get(k) != b:
            ops.append(('INSERT INTO tasks(id,status,priority,body) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,priority=excluded.priority,body=excluded.body',
                        (k, str(t.get('status', '')), int(t.get('priority', 50) or 0), b)))
    for k in snap['tasks']:
        if k not in tasks:
            ops.append(('DELETE FROM tasks WHERE id=?', (k,)))
    for sec in DICT_SECTIONS:
        cur = s.get(sec) or {}
        for k, v in cur.items():
            b = ser(v)
            if snap['items'][sec].get(k) != b:
                ops.append(('INSERT INTO items(section,key,body) VALUES(?,?,?) ON CONFLICT(section,key) DO UPDATE SET body=excluded.body', (sec, k, b)))
        for k in snap['items'][sec]:
            if k not in cur:
                ops.append(('DELETE FROM items WHERE section=? AND key=?', (sec, k)))
    for sec in LIST_SECTIONS:
        cur = [ser(x) for x in (s.get(sec) or [])]
        old = snap['lists'][sec]
        if cur[:len(old)] == old:
            ops += [('INSERT INTO lists(section,body) VALUES(?,?)', (sec, b)) for b in cur[len(old):]]
        else:  # an entry was edited or removed: rewrite this section only
            ops.append(('DELETE FROM lists WHERE section=?', (sec,)))
            ops += [('INSERT INTO lists(section,body) VALUES(?,?)', (sec, b)) for b in cur]
    cur = [ser(e) for e in (s.get('events') or [])]
    old = snap['events']
    if cur[:len(old)] == old:
        new = cur[len(old):]
    else:  # the loaded window changed: rewrite just that window, older events stay
        first = snap['events_first_seq']
        if first is not None:
            ops.append(('DELETE FROM events WHERE seq>=?', (first,)))
        new = cur
    for b in new:
        e = json.loads(b)
        ops.append(('INSERT INTO events(at,task,action,body) VALUES(?,?,?,?)', (str(e.get('at') or ''), e.get('task'), e.get('action'), b)))
    return ops


def archived_events(project_dir):
    """Events older than the loaded window, oldest first."""
    c = open_db(project_dir)
    if c is None:
        return []
    try:
        n = c.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        return [json.loads(b) for (b,) in c.execute('SELECT body FROM events ORDER BY seq LIMIT ?', (max(0, n - EVENT_WINDOW),))]
    finally:
        c.close()


def task_titles(project_dir):
    """{task id: title} without loading the whole plan (the dashboard's agent labels)."""
    c = open_db(project_dir)
    if c is None:
        return {}
    try:
        return {k: str(json.loads(b).get('title') or '') for k, b in c.execute('SELECT id, body FROM tasks')}
    finally:
        c.close()


def revision(project_dir):
    """The plan revision, cheaply (a change marker for live views); 0 when there is no plan yet."""
    db, _ = paths(project_dir)
    if not db.is_file():
        return 0
    c = _connect(db)
    try:
        r = c.execute("SELECT value FROM meta WHERE key='revision'").fetchone()
        return int(json.loads(r[0])) if r else 0
    except sqlite3.Error:
        return 0
    finally:
        c.close()


def size_bytes(project_dir):
    db, _ = paths(project_dir)
    return sum(p.stat().st_size for p in (db, db.with_name(db.name + '-wal')) if p.is_file())


# ---- deterministic exports --------------------------------------------------------------------------------------------

def export_json(state, events='window'):
    """Stable JSON of the plan: keys sorted, tasks by id. For review, diffs and sharing; never read back as the plan."""
    out = {k: v for k, v in state.items() if k not in ('events', 'events_archived')}
    out['tasks'] = {k: state['tasks'][k] for k in sorted(state['tasks'])}
    if events != 'none':
        out['events'] = state.get('events', [])
    return json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2) + '\n'


def export_markdown(state):
    """Readable plan: one section per task with status, dependencies, files, acceptance and the latest evidence."""
    p = state.get('project') or {}
    lines = [f"# {p.get('name', 'Plan')}", '', p.get('scope', '') or '', '']
    by = {}
    for t in state['tasks'].values():
        by.setdefault(t.get('status', 'planned'), []).append(t)
    lines.append('| status | tasks |\n|---|---|')
    for st in ('planned', 'running', 'blocked', 'review', 'done', 'cancelled'):
        lines.append(f'| {st} | {len(by.get(st, []))} |')
    for t in sorted(state['tasks'].values(), key=lambda z: z['id']):
        lines += ['', f"## {t['id']}: {t.get('title', '')}", '',
                  f"- status: {t.get('status')} | phase: {t.get('phase')} | model: {t.get('model')} | risk: {t.get('risk')} | priority: {t.get('priority', 50)}",
                  f"- depends on: {', '.join(t.get('deps') or []) or 'nothing'}",
                  f"- files: {', '.join(t.get('files') or []) or 'none'}"]
        if t.get('why'):
            lines.append(f"- why: {t['why']}")
        lines.append('- acceptance:')
        lines += [f'  - {a}' for a in t.get('acceptance') or []]
        ev = t.get('evidence') or []
        if ev:
            lines.append(f"- latest evidence: {str(ev[-1].get('text', ''))[:300]}")
    return '\n'.join(lines).rstrip() + '\n'
