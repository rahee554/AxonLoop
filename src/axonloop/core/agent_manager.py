"""Durable, metadata-only Claude lifecycle registry; no prompt or credential storage."""
import os, re, sqlite3, time
from axonloop.paths import P as BASE
DB=BASE/'runtime/state.db'
SCHEMA='''CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, status TEXT NOT NULL, started REAL, updated REAL);
CREATE TABLE IF NOT EXISTS agents(session_id TEXT, id TEXT, type TEXT, status TEXT, started REAL, updated REAL, tool TEXT, PRIMARY KEY(session_id,id));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, session_id TEXT, agent_id TEXT, kind TEXT, tool TEXT);
CREATE INDEX IF NOT EXISTS events_time ON events(at);
CREATE TABLE IF NOT EXISTS spawns(seq INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, parent TEXT, at REAL, used INTEGER DEFAULT 0);'''
SCHEMA_VERSION=1  # bump when SCHEMA or the added columns change; connect() only migrates a database older than this
def connect():
    """Open the telemetry database. This runs on every hook call, so the schema work happens once (PRAGMA user_version)."""
    if not DB.parent.is_dir():DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=10000')
    # Telemetry is disposable activity metadata: no fsync at all. Measured on a Windows project drive, one hook commit cost 20-160 ms with
    # synchronous=NORMAL (checkpoint fsync when the process exits) and about 2 ms with OFF. The plan database keeps its own, durable settings.
    c.execute('PRAGMA synchronous=OFF')
    if c.execute('PRAGMA user_version').fetchone()[0]<SCHEMA_VERSION:
        c.execute('PRAGMA journal_mode=WAL');c.executescript(SCHEMA)  # WAL is stored in the file: set once
        for table,col in (('agents','parent'),('agents','label'),('spawns','label'),('spawns','stype'),('sessions','kind')):
            if col not in [r[1] for r in c.execute(f'PRAGMA table_info({table})')]:c.execute(f'ALTER TABLE {table} ADD COLUMN {col} TEXT')
        c.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
    return c

def record(payload,prune=True):
    sid=str(payload.get('session_id') or '')[:128]; aid=str(payload.get('agent_id') or '')[:128]; kind=str(payload.get('hook_event_name') or '')[:64]; typ=str(payload.get('agent_type') or '')[:128]; tool=str(payload.get('tool_name') or '')[:80]; t=time.time()
    if not sid:return
    with connect() as c:
        c.execute('INSERT INTO events(at,session_id,agent_id,kind,tool) VALUES(?,?,?,?,?)',(t,sid,aid,kind,tool))
        c.execute('INSERT OR IGNORE INTO sessions(id,status,started,updated) VALUES(?,?,?,?)',(sid,'observed',t,t))
        c.execute('UPDATE sessions SET updated=? WHERE id=?',(t,sid))
        if kind=='SessionStart':
            c.execute("UPDATE sessions SET status='running',started=?,kind=? WHERE id=?",(t,'runner' if os.environ.get('AXONLOOP_RUNNER') else ('codex' if sid.startswith('codex:') else 'interactive'),sid));c.execute("UPDATE agents SET status='interrupted' WHERE session_id=? AND status='running'",(sid,))
        if kind=='SessionEnd':
            c.execute("UPDATE sessions SET status='ended' WHERE id=?",(sid,));c.execute("UPDATE agents SET status='interrupted',updated=? WHERE session_id=? AND status='running'",(t,sid))
        if kind=='PreToolUse' and tool in ('Agent','Task'):
            # Remember who is spawning: the next SubagentStart in this session is its child (main session = '').
            ti=payload.get('tool_input') or {}
            c.execute('INSERT INTO spawns(session_id,parent,at,label,stype) VALUES(?,?,?,?,?)',(sid,aid,t,str(ti.get('description') or '')[:120],str(ti.get('subagent_type') or '')[:128]))
        if aid and kind=='SubagentStart':
            sp=c.execute('SELECT seq,parent,label,stype FROM spawns WHERE session_id=? AND used=0 AND at>? ORDER BY seq LIMIT 1',(sid,t-120)).fetchone()
            parent=sp['parent'] if sp else '';label=sp['label'] if sp else '';typ=typ or (sp['stype'] if sp else '')
            if sp:c.execute('UPDATE spawns SET used=1 WHERE seq=?',(sp['seq'],))
            c.execute('INSERT INTO agents(session_id,id,type,status,started,updated,tool,parent,label) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(session_id,id) DO UPDATE SET type=excluded.type,status=excluded.status,started=excluded.started,updated=excluded.updated,tool=excluded.tool,parent=excluded.parent,label=excluded.label',(sid,aid,typ,'running',t,t,'',parent,label))
        elif aid and kind=='SubagentStop':
            c.execute('INSERT INTO agents(session_id,id,type,status,started,updated,tool) VALUES(?,?,?,?,?,?,?) ON CONFLICT(session_id,id) DO UPDATE SET status=excluded.status,updated=excluded.updated,type=COALESCE(NULLIF(agents.type,char()),excluded.type)',(sid,aid,typ,'stopped',t,t,''))
        elif aid:
            c.execute('UPDATE agents SET updated=?,tool=? WHERE session_id=? AND id=?',(t,tool,sid,aid))
        if prune:c.execute('DELETE FROM events WHERE at<?',(t-30*86400,));c.execute('DELETE FROM spawns WHERE at<?',(t-86400,))  # not on the hot per-tool events

def stamp():
    """Cheap change marker for live telemetry (the SQLite files change on every read, so their mtimes are useless)."""
    try:
        with connect() as c:
            return tuple(c.execute('SELECT (SELECT MAX(seq) FROM events),(SELECT MAX(updated) FROM agents),(SELECT MAX(updated) FROM sessions)').fetchone())
    except Exception:
        return None

GENERIC=re.compile(r'^(work|working|run|do|implement|execute)?\s*(on\s+)?(a\s+)?(axonloop\s+)?(task|agent|worker|subtask)?\s*[:|-]?\s*$',re.I)
def plan_titles():
    try:
        from axonloop.core import planstore
        return planstore.task_titles(BASE/'project')
    except (OSError,ValueError,AttributeError,sqlite3.Error):return {}
WORK_RE=re.compile(r'work axonloop task',re.I)
_ID_RE={}
def _id_re(k):
    # One compiled pattern per task id, cached: compiling per call made every dashboard refresh take ~10 s on large plans.
    p=_ID_RE.get(k)
    if p is None:p=_ID_RE[k]=re.compile(r'(?<![\w.-])'+re.escape(k)+r'(?![\w.-])')
    return p
def display_label(label,titles,typ=''):
    """'<TASK-ID> <short title>' for generic spawn labels ('Work AxonLoop task X'), looked up from the plan; real names are kept."""
    raw=(label or '').strip()
    if raw and not GENERIC.match(raw) and not WORK_RE.match(raw):return raw
    ids=sorted((k for k in titles if _id_re(k).search(raw)),key=len,reverse=True)
    return (ids[0]+' '+' '.join(titles[ids[0]].split()[:5])).strip() if ids else (raw if raw and not GENERIC.match(raw) else typ)

def snapshot(limit=200):
    t=time.time()
    with connect() as c:
        sessions=[dict(x) for x in c.execute('SELECT * FROM sessions ORDER BY updated DESC LIMIT ?',(limit,))]
        agents=[dict(x) for x in c.execute("SELECT * FROM agents ORDER BY CASE status WHEN 'running' THEN 0 ELSE 1 END,updated DESC LIMIT ?",(limit,))]
        events=[dict(x) for x in c.execute('SELECT * FROM events ORDER BY seq DESC LIMIT 100')]
        counts={x['status']:x['n'] for x in c.execute('SELECT status,COUNT(*) n FROM agents GROUP BY status')}
    titles=plan_titles()
    for x in agents:
        x['label']=display_label(x.get('label'),titles,x.get('type') or '')
        x['configured_model']=None
        if x['type'] and all(ch.isalnum() or ch in '-_' for ch in x['type']):
            definition=BASE.parent/'.claude/agents'/(x['type']+'.md')
            if definition.is_file():
                for line in definition.read_text(encoding='utf-8').splitlines()[1:]:
                    if line=='---':break
                    if line.startswith('model:'):x['configured_model']=line.split(':',1)[1].strip();break
        x['elapsed_seconds']=int(max(0,(t if x['status']=='running' else x['updated'])-x['started']));x['display_status']='unconfirmed' if x['status']=='running' and t-x['updated']>900 else x['status']
    for s in sessions:
        # A killed run never sends SessionEnd: silence for 10 min means idle, not running.
        s['display_status']='idle' if s['status'] in ('running','observed') and t-(s['updated'] or 0)>600 else s['status']
        s['kind']=s.get('kind') or ('codex' if str(s['id']).startswith('codex:') else 'interactive')
    # An agent whose session is gone (idle, ended) or that has been silent for an hour is not working any more: it was
    # cut off without a stop event. Show it as interrupted (history), not as an active agent.
    live_sessions={s['id'] for s in sessions if s.get('display_status') in ('running','observed')}
    for x in agents:
        if x.get('display_status')=='unconfirmed' and (t-(x.get('updated') or 0)>3600 or x.get('session_id') not in live_sessions):
            x['display_status']='interrupted'
    return {'agents':agents,'sessions':sessions,'counts':counts,'events':events,'note':'Hook-observed lifecycle; parent links are inferred from the spawning tool call, not OS process proof; silent agents become unconfirmed after 15 min and interrupted after 1 h or when their session ends.'}
