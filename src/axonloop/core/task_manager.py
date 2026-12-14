#!/usr/bin/env python3
"""Project OS: standard-library JSON store, transactional task/lease operations."""
import argparse, contextlib, datetime, json, os, re, secrets, sys, tempfile, time
from pathlib import Path
from axonloop.paths import ROOT, P
from axonloop.core import planstore
PLAN_DIR = P / 'project'  # holds plan.db (SQLite, see core/planstore.py); an old plan.json there is imported once
STATE = PLAN_DIR / 'plan.json'; ENV = P / 'config/environment.json'
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$')
MODELS = ('haiku','sonnet','opus')
RISKS = ('low','normal','high','critical')  # review and test rigor follow risk (ROADMAP R-47); low needs no reviewer
DEFAULT_QUORUM = {'low':0,'normal':1,'high':2,'critical':3}
STATUSES = ('planned','running','blocked','review','done','cancelled')
MAX_REWORK = 3  # failed review rounds before a task waits for the owner

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def load(p): return json.loads(p.read_text(encoding='utf-8'))
def atomic(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=p.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f,indent=2,ensure_ascii=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(name,p)
    finally:
        if os.path.exists(name): os.unlink(name)

def require(ok,msg):
    if not ok: raise ValueError(msg)

class Refusal(ValueError):
    """A refused command that names what to do instead, so an agent can unblock itself without asking."""
    def __init__(self,msg,next_action):super().__init__(msg);self.next_action=next_action
def refuse(ok,msg,do,tasks):
    if not ok: raise Refusal(msg,{'do':do,'tasks':list(tasks)})
def quorum(env,risk):
    """Reviewers a task of this risk needs before it can complete (the project's setting, else the default)."""
    return int((env.get('review_quorum') or {}).get(risk,DEFAULT_QUORUM.get(risk,1)))
def review_queue(s):
    """Review task IDs, oldest submission first."""
    return [t['id'] for t in sorted((t for t in s['tasks'].values() if t['status']=='review'),key=lambda t:(t.get('submitted_at') or t.get('updated') or '',t['id']))]

def initial(): return {'version':1,'revision':0,'project':{'name':'Unconfigured project','scope':'','stack':[],'onboarded':False},'tasks':{},'events':[],'decisions':[],'questions':{},'tests':{},'commits':[],'backups':{},'findings':{}}
def read():
    c=planstore.open_db(PLAN_DIR)
    if c is None:s=initial()
    else:
        try:
            c.execute('BEGIN');s,_=planstore.load(c);c.execute('COMMIT')
        finally:c.close()
    for key,val in initial().items():s.setdefault(key,val)
    for t in s['tasks'].values():t.setdefault('priority',50)
    return s
def archived_events():
    """Events pruned from the plan (see event()) are kept as JSON lines in project/history."""
    out = []
    for f in sorted((P / 'project/history').glob('events-*.jsonl')):  # archives written before the plan moved to SQLite
        out += [json.loads(l) for l in f.read_text(encoding='utf-8').splitlines() if l.strip()]
    return out + planstore.archived_events(PLAN_DIR)

def audit(s):
    """Read-only check of done tasks against the event log (live plus archive). Nothing is changed."""
    seen, evs = set(), []
    for e in archived_events() + s.get('events', []):  # the archive and the live log can overlap at the boundary
        k = json.dumps(e, sort_keys=True)
        if k not in seen:
            seen.add(k); evs.append(e)
    completes, reopens = {}, {}
    for e in evs:
        if e.get('task') and e.get('action') == 'complete': completes[e['task']] = completes.get(e['task'], 0) + 1
        if e.get('task') and e.get('action') == 'reopen': reopens[e['task']] = reopens.get(e['task'], 0) + 1
    done = [t['id'] for t in s['tasks'].values() if t['status'] == 'done']
    return {'done': len(done), 'events_scanned': len(evs),
            'completed_more_than_once': sorted(k for k, v in completes.items() if v > 1),
            'done_without_completion_event': sorted(i for i in done if i not in completes),
            'reopened_then_done': sorted(i for i in done if reopens.get(i)),
            'reopen_events': sum(reopens.values()),
            'note': 'done_without_completion_event is expected for tasks imported as done before the event log existed; check their evidence.'}

@contextlib.contextmanager
def transaction():
    """Read-modify-write of the plan. BEGIN IMMEDIATE on plan.db is the lock: one writer at a time, released on process exit,
    nothing half-written after a crash. Only rows that changed are written; a transaction that changes nothing writes nothing."""
    c=planstore.open_db(PLAN_DIR,create=True,initial=initial())
    try:
        c.execute('BEGIN IMMEDIATE')
        try:
            s,snap=planstore.load(c)
            for key,val in initial().items():s.setdefault(key,val)
            for tk in s['tasks'].values():tk.setdefault('priority',50)
            yield s
            ops=planstore.diff(s,snap)
            if ops:
                validate(s);s['revision']+=1
                ops.append(('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('revision',planstore.ser(s['revision']))))
                for op in ops:c.execute(*op)
            c.execute('COMMIT')
        except BaseException:
            c.execute('ROLLBACK');raise
    finally:c.close()

def rework_cap(s,t,finding):
    """A task whose review failed MAX_REWORK times does not wait for a person by default: the engine asks the question itself, with a
    recommended option, so the decision supervisor (or autopilot) answers it and the task goes back for one more round. Answering any option
    unblocks the task. After two such rounds the question is owner-only. Reviewers fail only for defects that matter (review.md), so the cap
    is a safety net against cycling, not a hurdle."""
    t['cap_rounds']=int(t.get('cap_rounds',0))+1;n=int(t.get('rework',0))
    qs=s['questions'];qid=f"Q-{len(qs)+1:04d}"
    qs[qid]={'id':qid,'question':f"{t['id']} failed review {n} times. What next?",'options':['Reopen for one more round: fix the findings, then a fresh reviewer re-checks those findings and anything new of the same severity','Split the task into smaller tasks','Change the acceptance so it matches what was built','Cancel the task'],
             'recommended':0,'context':('Last finding: '+str(finding)[:1500]+' | Findings that are not defects in the acceptance, security or data (hardening, edge cases, style) belong in follow-up tasks, not in a fail.')[:4000],
             'tasks':[t['id']],'asked_by':'engine','asked_at':now(),'status':'open',**({'owner_only':True} if t['cap_rounds']>=3 else {})}
    t['blockers'].append({'at':now(),'reason':f"Failed review {n} times; question {qid} decides: one more round, split, change the acceptance or cancel. Last finding: "+str(finding)[:300],'kind':'owner-decision','fix':None,'resolved':False})
    t['status']='blocked';event(s,'question',tasks=[t['id']],question=qid)


def event(s,action,task=None,**details):
    """Append to the event log. The log lives in the events table: older events leave the loaded plan on their own (planstore.EVENT_WINDOW)."""
    s['events'].append(dict(at=now(),action=action,task=task,**details))

BLOCK_KINDS=('dependency','owner-decision','credentials','capacity','external')
def norm_title(t):return ' '.join(re.sub(r'[^a-z0-9]+',' ',t.casefold()).split())
def find_duplicate(ts,t):
    """Return the ID of an open task with the same normalized title, or the same title words and identical files."""
    nt=norm_title(t['title']); files=sorted(f.replace(chr(92),'/').casefold() for f in t['files'])
    for o in ts.values():
        if o['status']=='cancelled':continue
        if norm_title(o['title'])==nt:return o['id']
        if set(norm_title(o['title']).split())==set(nt.split()) and sorted(f.replace(chr(92),'/').casefold() for f in o['files'])==files:return o['id']
    return None

def validate(s):
    ts=s['tasks']; visiting=set(); done=set()
    def visit(k):
        require(k not in visiting,'Dependency cycle: '+k)
        if k in done:return
        visiting.add(k)
        for d in ts[k]['deps']:
            require(d in ts,'Missing dependency: '+d); visit(d)
        visiting.remove(k); done.add(k)
    for k,t in ts.items():
        require(ID.fullmatch(k) and t['id']==k,'Invalid task ID')
        require(t['status'] in STATUSES,'Invalid status'); require(t['model'] in MODELS,'Invalid model')
        if t['status']=='done': require(all(ts[d]['status']=='done' for d in t['deps']),'Completed task has unfinished dependency')
        visit(k)

def task_from(x):
    require(isinstance(x,dict),'Task must be an object'); k=x['id']; require(isinstance(k,str) and ID.fullmatch(k),'Invalid ID')
    require(isinstance(x.get('title'),str) and x['title'].strip(),'Title required')
    require(x.get('risk','normal') in RISKS,'Invalid risk (low, normal, high or critical)')
    require(x.get('model','sonnet') in MODELS,'Invalid model')
    for field in ('deps','acceptance','files'):
        require(isinstance(x.get(field,[]),list) and all(isinstance(z,str) and z.strip() for z in x.get(field,[])),field+' must be a string array')
    require(x.get('acceptance'),'Acceptance criteria required')
    require(x.get('files'),'Declare owned files or directories; use . for exclusive whole-project ownership')
    require(type(x.get('priority',50)) is int and 0<=x.get('priority',50)<=100,'Priority must be 0..100')
    return dict(id=k,title=x['title'],description=x.get('description',''),why=x.get('why',''),phase=x.get('phase','implementation'),deps=list(dict.fromkeys(x.get('deps',[]))),files=x.get('files',[]),acceptance=x['acceptance'],model=x.get('model','sonnet'),risk=x.get('risk','normal'),priority=x.get('priority',50),status='planned',owner=None,lease=None,evidence=[],reviews=[],blockers=[],created=now(),updated=now())

def dep_states():
    """Dependency states that let a task start. Reviews are due last: work built on a submitted (in review) task goes ahead,
    and `complete` still needs every dependency done. environment.json review.defer=false restores waiting for the review."""
    try:defer=load(ENV).get('review',{}).get('defer',True)
    except (OSError,ValueError):defer=True
    return ('done','review') if defer else ('done',)
def ready(s,t):
    ok=dep_states();return t['status']=='planned' and all(s['tasks'][d]['status'] in ok for d in t['deps'])
def active(s):return [t for t in s['tasks'].values() if t['status']=='running']
def capacity(s, model):
    c=load(ENV)['limits']; a=active(s)
    return len(a)<c['total'] and sum(t['model']==model for t in a)<c['models'][model]
def conflict(a,b):
    for x in a:
        for y in b:
            x=x.replace('\\','/').rstrip('/').casefold(); y=y.replace('\\','/').rstrip('/').casefold()
            if x==y or x.startswith(y+'/') or y.startswith(x+'/') or x in ('.','*') or y in ('.','*'):return True
    return False

def stats(s):
    ts=list(s['tasks'].values()); counts={k:sum(t['status']==k for t in ts) for k in STATUSES}
    return {'project':s['project'],'revision':s['revision'],'counts':counts,'ready':sum(ready(s,t) for t in ts),'waiting':sum(t['status']=='planned' and not ready(s,t) for t in ts),'active_models':{m:sum(t['model']==m for t in active(s)) for m in MODELS},'limits':load(ENV)['limits']}
def brief(s,t):return {k:t[k] for k in ('id','title','phase','model','risk','status','deps','files','acceptance','why','owner','blockers','priority')}

SELF_FIXABLE=('dependency','capacity')
def next_work(s,policy=None,limit=10,now_ts=None):
    """One prioritized queue of work an agent can start without the owner, each item with a reason, plus a parallel batch size within the quotas."""
    from axonloop.core.insights import DEFAULTS, critical_path, _age_hours
    policy=policy if policy is not None else load(ENV);hc={**DEFAULTS,**(policy.get('health') or {})};lim=policy['limits']
    now_ts=now_ts or time.time();ts=s['tasks'];run=active(s);rq=review_queue(s);cap=hc['max_review_backlog']
    over=hc.get('enforce_review_limit',True) and len(rq)>cap;urgent_h=hc.get('review_first_hours',24);items=[]
    def item(t,do,reason):items.append({'id':t['id'],'title':t['title'],'do':do,'model':t['model'],'priority':t.get('priority',50),'reason':reason})
    late=[]
    for i in rq:
        age=_age_hours(ts[i],'submitted_at',now_ts)
        if over:item(ts[i],'review',f'Review backlog {len(rq)} over limit {cap}: drain reviews before claiming')
        elif age is not None and age>urgent_h:item(ts[i],'review',f'In review {age}h (over {urgent_h}h)')
        else:late.append(i)
    for t in run:
        age=_age_hours(t,'started_at',now_ts)
        if age is not None and age>hc['stale_running_hours']:item(t,'recover',f'Running {age}h with no finish (over {hc["stale_running_hours"]}h): recover and re-claim')
    for t in sorted(ts.values(),key=lambda z:(-z.get('priority',50),z['id'])):
        open_b=[b for b in t['blockers'] if not b.get('resolved')]
        if t['status']=='blocked' and open_b and all(b.get('kind','dependency') in SELF_FIXABLE for b in open_b) and all(ts[d]['status']=='done' for d in t['deps']):
            item(t,'unblock','Blocker is resolvable now: '+'; '.join(b['kind'] if 'kind' in b else 'dependency' for b in open_b)+' cleared')
    if (policy.get('decisions') or {}).get('mode')=='supervisor':
        # supervisor mode: open owner questions are decided by the decision-supervisor agent before new claims
        for q in sorted((q for q in s.get('questions',{}).values() if q.get('status')=='open'),key=lambda q:q['id']):
            items.append({'id':q['id'],'title':q['question'][:120],'do':'decide','model':'opus','priority':90,'reason':'Supervisor mode: launch the decision-supervisor agent (skill project-decide)'})
    crit=set(critical_path(ts))
    for t in sorted((t for t in ts.values() if ready(s,t)),key=lambda z:(z['id'] not in crit,-z.get('priority',50),z['id'])):
        item(t,'claim',('Critical path, ' if t['id'] in crit else '')+f"ready, priority {t.get('priority',50)}"+(' (after the review drain)' if over else ''))
    for i in late:item(ts[i],'review','Awaiting review')
    # Batch: fill free agent slots; claims also respect per-model quotas and file ownership.
    free=max(0,lim['total']-len(run));models={m:sum(t['model']==m for t in run) for m in MODELS};files=[t['files'] for t in run];batch=0
    for x in items:
        if batch>=free:break
        if x['do']=='claim':
            t=ts[x['id']]
            if over or models[t['model']]>=lim['models'].get(t['model'],0) or any(conflict(t['files'],f) for f in files):continue
            models[t['model']]+=1;files.append(t['files'])
        x['batch']=True;batch+=1
    return {'batch':batch,'free_slots':free,'running':len(run),'review_backlog':len(rq),'review_limit':cap,'over_review_limit':bool(over),'items':items[:limit]}
def scan():
    skip={'.git','.claude','.project','node_modules','vendor','target','dist','build','.venv','venv','__pycache__','.idea','.next','coverage'}
    signals={'Cargo.toml':'Rust','go.mod':'Go','composer.json':'PHP','artisan':'Laravel','package.json':'JavaScript/TypeScript','pyproject.toml':'Python','requirements.txt':'Python','pom.xml':'Java','build.gradle':'JVM','Dockerfile':'Docker','CMakeLists.txt':'C/C++','Gemfile':'Ruby','mix.exs':'Elixir','pubspec.yaml':'Flutter'}
    files=[]; stacks=set(); manifests=[]; count=0; truncated=False
    for base,dirs,names in os.walk(ROOT,followlinks=False):
        dirs[:]=sorted(d for d in dirs if d not in skip and not d.startswith('.') and not (Path(base)/d).is_symlink())
        for n in sorted(names):
            if n.startswith('.') or n.endswith(('.pem','.key','.pfx')):continue
            p=Path(base)/n
            if p.is_symlink():continue
            rel=p.relative_to(ROOT).as_posix();count+=1
            if len(files)<500:files.append(rel)
            if n in signals or n.endswith(('.sln','.csproj')):
                manifests.append(rel);stacks.add(signals.get(n,'.NET'))
            if count>=20000:truncated=True;break
        if truncated:break
    return {'stack':sorted(stacks),'manifests':manifests[:100],'sample_files':files,'files_scanned':count,'truncated':truncated or count>500}

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    def cmd(n,*args):
        a=sub.add_parser(n)
        for x in args:a.add_argument(x)
        return a
    ex=cmd('export');ex.add_argument('--format',choices=('json','md'),default='json');ex.add_argument('--out',help='write to this file instead of printing')
    cmd('priority','id','value');cmd('heal');cmd('status');cmd('audit');cmd('ready');cmd('scan');cmd('validate');ls=cmd('list');ls.add_argument('--status',help='comma-separated statuses');ls.add_argument('--limit',type=int);ls.add_argument('--brief',action='store_true');ls.add_argument('--owner');cmd('show','id');cmd('onboard','file');cmd('import','file');mi=cmd('migrate-import','file');mi.add_argument('--approved',action='store_true');q=cmd('ask','question');q.add_argument('--option',action='append',help='repeat for each option');q.add_argument('--recommend',type=int,help='index of the recommended option');q.add_argument('--task',help='comma-separated task IDs waiting on it');q.add_argument('--context',help='why it matters, trade-offs');q.add_argument('--by',default='agent');q.add_argument('--owner-only',action='store_true',help='only the owner can answer: money, credentials, legal, production impact')
    an=cmd('answer','id');an.add_argument('--choice',type=int);an.add_argument('--recommended',action='store_true',help='record the recommended option');an.add_argument('--text');an.add_argument('--by',default='owner');cmd('withdraw','id','reason')
    dc=cmd('decision','text');dc.add_argument('--task',help='comma-separated task IDs it answers');dc.add_argument('--by',default='agent',help='owner or agent');dc.add_argument('--topic');cmd('claim','id','owner');cmd('release','id','lease','reason');cmd('submit','id','lease','evidence');cmd('review','id','reviewer','verdict','evidence');cmd('complete','id');b=cmd('block','id','lease','reason');b.add_argument('--kind',choices=BLOCK_KINDS,default='dependency');b.add_argument('--fix',help='existing task that resolves a dependency block');cmd('unblock','id','reason');cmd('recover','id','reason');cmd('attach-dep','id','dependency');cmd('reopen','id','reason');cmd('cancel','id','reason');cmd('rephase','id','phase');cmd('assign','id','model');cmd('split','id','file');cmd('merge','keep','drop');sp=cmd('supersede','id','keep');sp.add_argument('--reason',default='superseded');cmd('followup','id','text');cmd('priorities','file')
    a=p.parse_args(); c=a.cmd
    if c=='scan':result=scan()
    elif c=='export':
        s=read();text=planstore.export_json(s) if a.format=='json' else planstore.export_markdown(s)
        if a.out:Path(a.out).write_text(text,encoding='utf-8');print(json.dumps({'ok':True,'file':a.out,'format':a.format,'tasks':len(s['tasks'])}))
        else:sys.stdout.write(text)
        return 0
    elif c in ('status','ready','list','show','validate','audit'):
        s=read();validate(s)
        if c=='status':result=stats(s)
        elif c=='audit':result=audit(s)
        elif c=='ready':result=[brief(s,t) for t in sorted(s['tasks'].values(),key=lambda z:(-z.get('priority',50),z['id'])) if ready(s,t) and capacity(s,t['model']) and not any(conflict(t['files'],r['files']) for r in active(s))]
        elif c=='list':
            sts=[x.strip() for x in (a.status or '').split(',') if x.strip()];require(all(x in STATUSES for x in sts),'--status must be one of '+', '.join(STATUSES))
            xs=[t for t in s['tasks'].values() if (not sts or t['status'] in sts) and (not a.owner or t.get('owner')==a.owner)]
            if sts==['review']:order=review_queue(s);xs.sort(key=lambda t:order.index(t['id']))
            xs=xs[:a.limit] if a.limit else xs
            result=[{k:t.get(k) for k in ('id','title','status','priority','model','owner')} for t in xs] if a.brief else [brief(s,t) for t in xs]
        elif c=='show':result=s['tasks'][a.id]
        else:result={'valid':True,'revision':s['revision']}
    else:
        with transaction() as s:
            ts=s['tasks']; result={'ok':True}
            if c=='onboard':
                x=load(Path(a.file));require(isinstance(x.get('name'),str) and x['name'].strip() and isinstance(x.get('scope'),str) and x['scope'].strip(),'Name and scope required');s['project']={**x,'onboarded':True};event(s,c)
            elif c=='heal':
                # Review tasks whose latest verdict already failed (left over from before a failed review reopened the task) go back for rework.
                healed=[]
                for k,tk in ts.items():
                    if tk['status']=='review' and any(r['verdict']=='fail' for r in {r['reviewer']:r for r in tk['reviews']}.values()):
                        tk['rework']=int(tk.get('rework',0))+1
                        if tk['rework']>=MAX_REWORK:rework_cap(s,tk,'Failed review repeatedly.')
                        else:tk.update(status='planned',owner=None,lease=None)
                        healed.append(k)
                result={'ok':True,'healed':healed}
                if healed:event(s,'heal',None,healed=healed)
            elif c=='import':
                xs=load(Path(a.file));require(isinstance(xs,list),'Import a JSON array')
                for x in xs:
                    t=task_from(x);require(t['id'] not in ts,'Duplicate task: '+t['id'])
                    twin=find_duplicate(ts,t)
                    require(not twin or x.get('allow_duplicate') is True,f"Task {t['id']} duplicates {twin} (same title or same scope); merge it, or set allow_duplicate: true with a reason in 'why'")
                    ts[t['id']]=t
                event(s,c,count=len(xs));result['count']=len(xs)
            elif c=='migrate-import':
                # One-time adoption of an existing plan: keeps status, evidence and blockers. Duplicates are reported, not refused.
                require(a.approved,'migrate-import rewrites the plan: rerun with --approved after reviewing the file')
                doc=load(Path(a.file));doc=doc if isinstance(doc,dict) else {'tasks':doc};xs=doc.get('tasks',[]);require(isinstance(xs,list),'tasks must be a JSON array');dups=[]
                for x in xs:
                    t=task_from(x);require(t['id'] not in ts,'Duplicate task: '+t['id'])
                    st=x.get('status','planned');require(st in STATUSES and st!='running','Invalid migrated status for '+t['id']+' (running cannot be migrated; use planned)')
                    twin=find_duplicate(ts,t)
                    if twin and st!='cancelled':dups.append([twin,t['id']])
                    for k in ('created','updated','started_at','submitted_at','finished_at'):
                        if isinstance(x.get(k),str):t[k]=x[k]
                    t['status']=st;t['evidence']=[e for e in x.get('evidence',[]) if isinstance(e,dict) and e.get('text')]
                    t['blockers']=[b for b in x.get('blockers',[]) if isinstance(b,dict) and b.get('reason')];t['migrated_from']=x.get('migrated_from')
                    ts[t['id']]=t
                relaxed=[]
                for x in xs:
                    t=ts[x['id']]
                    if t['status']=='done':
                        bad=[d for d in t['deps'] if d in ts and ts[d]['status']!='done']
                        if bad:t['deps']=[d for d in t['deps'] if d not in bad];t['why']=(t.get('why','')+' [migrated: finished before '+', '.join(bad)+']').strip();relaxed.append([t['id'],bad])
                result['relaxed_deps']=relaxed
                FST=('new','confirmed','fixing','verified','dismissed')
                for f in doc.get('findings',[]):
                    require(isinstance(f,dict) and f.get('id') and f.get('title') and f.get('status') in FST and f.get('severity') in ('low','medium','high','critical'),'Invalid migrated finding: '+str(f.get('id')))
                    require(f['id'] not in s['findings'],'Duplicate finding: '+f['id'])
                    s['findings'][f['id']]={'id':f['id'],'title':f['title'][:300],'evidence':f.get('evidence','')[:3000],'tasks':[t for t in f.get('tasks',[]) if t in ts],'source':f.get('source','migrated'),'severity':f['severity'],'runs':[],'status':f['status'],'reviews':f.get('reviews',[]),'fix_task':None,'created':f.get('created') or now(),'updated':now(),'migrated_from':f.get('migrated_from')}
                for d in doc.get('decisions',[]):
                    require(isinstance(d,dict) and str(d.get('text','')).strip(),'Invalid decision');s['decisions'].append({'at':d.get('at') or now(),'text':d['text'][:2000]})
                event(s,c,count=len(xs),duplicates=len(dups),findings=len(doc.get('findings',[])),decisions=len(doc.get('decisions',[])));result.update(count=len(xs),duplicates=dups,findings=len(doc.get('findings',[])),decisions=len(doc.get('decisions',[])))
            elif c=='ask':
                # An owner question with options; agents block the linked tasks (--kind owner-decision) and carry on.
                tids=[x.strip() for x in (a.task or '').split(',') if x.strip()];require(all(x in ts for x in tids),'Unknown task in --task')
                opts=[o.strip() for o in (a.option or []) if o.strip()];require(len(a.question.strip())>=5,'Question too short')
                require(2<=len(opts)<=4,'Give 2 to 4 --option choices (the dashboard always adds "Other" for a free-text answer)');require(a.recommend is not None and 0<=a.recommend<len(opts),'--recommend must index one of the options')
                qs=s['questions'];qid=f"Q-{len(qs)+1:04d}"
                qs[qid]={'id':qid,'question':a.question.strip()[:2000],'options':[o[:500] for o in opts],'recommended':a.recommend,'context':(a.context or '')[:4000],
                         'tasks':tids,'asked_by':a.by,'asked_at':now(),'status':'open',**({'owner_only':True} if a.owner_only else {})}
                event(s,'question',tasks=tids,question=qid);result['question']=qs[qid]
            elif c=='answer':
                q=s['questions'].get(a.id);require(q,'Unknown question');require(q['status']=='open','Question already '+q['status'])
                if getattr(a,'recommended',False):
                    require(q.get('recommended') is not None,'This question has no recommended option');a.choice=q['recommended']
                require(a.choice is None or 0<=a.choice<len(q['options']),'--choice must index an option')
                text=(a.text or '').strip();chosen=q['options'][a.choice] if a.choice is not None else None
                require(chosen or len(text)>=2,'Choose an option or write an answer')
                answer=(chosen or '')+(('; ' if chosen else '')+text if text else '')
                q.update(status='answered',answer={'choice':a.choice,'text':text,'value':answer,'at':now(),'by':a.by})
                s['decisions'].append({'at':now(),'text':f"{q['question']} Answer: {answer}",'by':a.by,'tasks':q['tasks'],'question':q['id'],
                    **({'intent_cited':bool(re.search(r'\bintent\b',text,re.I))} if a.by=='supervisor' else {})})  # advisory: supervisor decisions say which intent they used
                if a.by=='owner':
                    from axonloop.core import lessons;lessons.capture(f"Owner answered '{q['question'][:120]}': {answer[:150]}",'owner-style',tags='owner,answer',confidence=0.6,days=365)
                unblocked=[]
                for tid in q['tasks']:
                    tk=ts[tid]
                    if tk['status']=='blocked' and all(b.get('resolved') or b.get('kind') in ('owner-decision',None) for b in tk['blockers']):
                        for b in tk['blockers']:
                            if not b.get('resolved'):b.update(resolved=True,resolution=f"Answered {q['id']}: {answer}"[:2000])
                        tk.update(status='planned',owner=None,updated=now());unblocked.append(tid)
                event(s,'answer',question=q['id'],unblocked=unblocked);result.update(question=q,unblocked=unblocked)
            elif c=='withdraw':
                q=s['questions'].get(a.id);require(q and q['status']=='open','No open question '+a.id);q.update(status='withdrawn',withdrawn={'at':now(),'reason':a.reason});event(s,'withdraw',question=a.id)
            elif c=='decision':
                tids=[x.strip() for x in (a.task or '').split(',') if x.strip()];require(all(x in ts for x in tids),'Unknown task in --task')
                require(a.by in ('owner','agent'),'--by must be owner or agent')
                d={'at':now(),'text':a.text,'by':a.by}
                if tids:d['tasks']=tids
                if a.topic:d['topic']=a.topic[:200]
                s['decisions'].append(d);event(s,c,by=a.by,tasks=tids);result['decision']=d
                if a.by=='owner':
                    from axonloop.core import lessons;lessons.capture('Owner decision: '+a.text[:270],'owner-style',tags='owner,decision',confidence=0.6,days=365)
            elif c=='priorities':
                m=load(Path(a.file));require(isinstance(m,dict) and m,'Give a JSON object of task ID to priority')
                for k,v in m.items():
                    require(k in ts and type(v) is int and 0<=v<=100,'Invalid priority for '+str(k));ts[k]['priority']=v;ts[k]['updated']=now()
                event(s,c,count=len(m));result['count']=len(m)
            elif c=='split':
                # One planned task becomes several; whatever depended on it now depends on every part.
                t=ts[a.id];require(t['status'] in ('planned','blocked'),'Only planned/blocked tasks can be split')
                parts=load(Path(a.file));require(isinstance(parts,list) and 2<=len(parts)<=10,'Give 2 to 10 parts');new=[]
                for x in parts:
                    require(isinstance(x,dict),'Each part must be a task object')
                    n=task_from({'deps':t['deps'],'phase':t['phase'],'model':t['model'],'risk':t['risk'],'priority':t['priority'],'why':'Split from '+a.id,**x});require(n['id'] not in ts and n['id'] not in [z['id'] for z in new],'Duplicate task: '+n['id']);n['split_from']=a.id;new.append(n)
                ids=[n['id'] for n in new]
                for n in new:ts[n['id']]=n
                for o in ts.values():
                    if a.id in o['deps']:o['deps']=list(dict.fromkeys([d for d in o['deps'] if d!=a.id]+[i for i in ids if i!=o['id']]))
                t.update(status='cancelled',lease=None,owner=None,updated=now(),split_into=ids);event(s,c,a.id,parts=ids);result['parts']=ids
            elif c=='merge':
                # A duplicate is folded into the task that stays: its dependents move over, its scope is added.
                keep,drop=ts[a.keep],ts[a.drop];require(a.keep!=a.drop,'Choose two different tasks')
                require(keep['status']!='cancelled' and drop['status'] in ('planned','blocked'),'Only a planned or blocked duplicate can be merged into a live task')
                for o in ts.values():
                    if a.drop in o['deps']:o['deps']=[d for d in dict.fromkeys(a.keep if x==a.drop else x for x in o['deps']) if d!=o['id']]
                if keep['status'] in ('planned','blocked'):
                    keep['deps']=[d for d in dict.fromkeys(keep['deps']+drop['deps']) if d not in (a.keep,a.drop)];keep['files']=list(dict.fromkeys(keep['files']+drop['files']));keep['acceptance']=list(dict.fromkeys(keep['acceptance']+drop['acceptance']))
                keep['updated']=now();drop.update(status='cancelled',lease=None,owner=None,updated=now(),merged_into=a.keep);event(s,c,a.drop,into=a.keep);result['merged']={'kept':a.keep,'dropped':a.drop}
            elif c=='supersede':
                # Replaces a task with another one, even while claimed: the lease is released here, so no agent has to be asked.
                # Dependents move to the new task; a planned/blocked replacement absorbs the old scope. A late submit from the old lease is refused.
                old,keep=ts[a.id],ts[a.keep];require(a.id!=a.keep,'Choose two different tasks');require(old['status']!='done','Done tasks cannot be superseded');require(keep['status']!='cancelled','Replacement task is cancelled')
                require(a.reason.strip(),'Give a --reason')
                for o in ts.values():
                    if a.id in o['deps']:o['deps']=[d for d in dict.fromkeys(a.keep if x==a.id else x for x in o['deps']) if d!=o['id']]
                if keep['status'] in ('planned','blocked'):
                    keep['deps']=[d for d in dict.fromkeys(keep['deps']+old['deps']) if d not in (a.keep,a.id)];keep['files']=list(dict.fromkeys(keep['files']+old['files']));keep['acceptance']=list(dict.fromkeys(keep['acceptance']+old['acceptance']));keep['updated']=now()
                old.update(status='cancelled',lease=None,owner=None,updated=now(),superseded_by=a.keep,superseded_reason=a.reason.strip()[:500])
                event(s,c,a.id,into=a.keep,reason=a.reason.strip()[:500]);result['superseded']={'old':a.id,'by':a.keep}
            elif c=='followup':
                # A non-blocking review note becomes a planned task instead of being dropped.
                src=ts[a.id];text=a.text.strip();require(0<len(text)<=500,'Give follow-up text of 1..500 characters')
                fid=f"{a.id}-F{sum(1 for k in ts if k.startswith(a.id+'-F'))+1}";require(ID.fullmatch(fid) and fid not in ts,'Follow-up ID collision')
                ts[fid]=task_from({'id':fid,'title':text[:120],'description':text,'why':'Follow-up from '+a.id+': non-blocking review note','acceptance':['Resolve the follow-up note from '+a.id],'files':src['files'],'model':src['model'],'risk':'normal','priority':src['priority'],'phase':src['phase']})
                event(s,c,a.id,followup=fid);result['followup']=fid
            else:
                t=ts[a.id];status=t['status'];t['updated']=now()
                if c=='priority':
                    priority=int(a.value);require(0<=priority<=100,'Priority must be 0..100');t['priority']=priority
                elif c=='claim':
                    from axonloop.core import setup_gate;gate=setup_gate.blocking();require(not gate,gate or '')  # no work before setup completes
                    open_deps=[d for d in t['deps'] if ts[d]['status'] not in dep_states()]
                    refuse(status!='planned' or not open_deps,'Task not ready: unfinished dependencies','work-dependencies',open_deps)
                    require(ready(s,t),'Task not ready');rq=review_queue(s);backlog=len(rq);hc=load(ENV).get('health',{});cap=hc.get('max_review_backlog',10)
                    refuse(not hc.get('enforce_review_limit',True) or backlog<=cap,f'Review backlog {backlog} exceeds limit {cap}; review or reopen tasks before claiming new work','review',rq)
                    refuse(capacity(s,t['model']),'Model/total quota exhausted','wait/finish',[r['id'] for r in active(s)])
                    clash=[r['id'] for r in active(s) if conflict(t['files'],r['files'])];refuse(not clash,'File ownership conflict','wait/finish',clash)
                    t.update(status='running',owner=a.owner,lease=secrets.token_hex(16),started_at=now());result['lease']=t['lease']
                elif c in ('release','submit','block'):
                    require(status=='running' and secrets.compare_digest(t['lease'],a.lease),'Invalid running lease')
                    if c=='submit':require(a.evidence.strip(),'Evidence required');t['evidence'].append({'at':now(),'text':a.evidence});t['reviews']=[];t['status']='review';t['submitted_at']=now()
                    elif c=='block':
                        # Missing work is not a reason to stop: it must exist as a task first (see protocols/execution.md).
                        if a.kind=='dependency':
                            require(a.fix and a.fix in ts and a.fix!=a.id,'Dependency block needs --fix TASK: create the missing work as a task first, delegate it, then block on it')
                            require(ts[a.fix]['status']!='cancelled','Fix task is cancelled');t['deps']=list(dict.fromkeys(t['deps']+[a.fix]))
                        t['blockers'].append({'at':now(),'reason':a.reason,'kind':a.kind,'fix':a.fix,'resolved':False});t['status']='blocked'
                    else:t['status']='planned'
                    t['lease']=None
                    if c=='release':t['owner']=None
                elif c=='review':
                    require(status=='review','Task not in review');require(a.reviewer!=t['owner'],'Owner cannot review own work');require(a.verdict in ('pass','fail') and a.evidence.strip(),'Review needs verdict and evidence')
                    # Reviewers cite where they looked, or the raw run result; a bare verdict is not evidence.
                    require(re.search(r'[\w./\\-]+\.\w+:\d+',a.evidence) or re.search(r'exit[ =:]*\d+|\b\d+ (tests?|passed|failed|assertions?)\b',a.evidence,re.I),'Review evidence needs a file:line reference or raw run output (exit code or test counts)');t['reviews'].append({'at':now(),'reviewer':a.reviewer,'verdict':a.verdict,'evidence':a.evidence})
                    if a.verdict=='fail':
                        # A failed review never leaves the task parked in review (the runner would loop on it): it goes back for rework,
                        # and after MAX_REWORK failed rounds it waits for the owner instead of cycling forever.
                        t['rework']=int(t.get('rework',0))+1;result['rework']=t['rework']
                        if t['rework']>=MAX_REWORK:rework_cap(s,t,a.evidence)
                        else:t.update(status='planned',owner=None,lease=None)
                elif c=='complete':
                    require(status=='review' and t['evidence'],'Submit evidence first');latest={r['reviewer']:r for r in t['reviews']};needed=quorum(load(ENV),t['risk']);require(len(latest)>=needed and all(r['verdict']=='pass' for r in latest.values()),'Review quorum not met or failed review remains');require(all(ts[d]['status']=='done' for d in t['deps']),'Unfinished dependency');
                    from axonloop.scripts.quality import assert_test_gate
                    assert_test_gate(s,t);t['status']='done';t['finished_at']=now()
                elif c=='unblock':
                    require(status=='blocked','Not blocked');require(not any(b.get('kind','dependency')=='dependency' and not b.get('resolved') for b in t['blockers']) or all(ts[d]['status']=='done' for d in t['deps']),'Dependencies unfinished');
                    for b in t['blockers']:
                        if not b.get('resolved') and b.get('reason'):
                            from axonloop.core import lessons;lessons.capture(f"Blocker on {a.id} ({b.get('kind','dependency')}): {b['reason'][:110]} -> resolved: {a.reason[:110]}",'errors',tags=b.get('kind','dependency'),task=a.id,kind='failed',confidence=0.5)
                    for b in t['blockers']:b.update(resolved=True,resolution=a.reason)
                    t.update(status='planned',owner=None)
                elif c=='recover':require(status=='running','Not running');t.update(status='planned',lease=None,owner=None)
                elif c=='attach-dep':require(status in ('planned','blocked'),'Only planned/blocked tasks can change deps');require(a.dependency in ts,'Unknown dependency');t['deps']=list(dict.fromkeys(t['deps']+[a.dependency]))
                elif c=='reopen':require(status=='review','Only review tasks may reopen');t.update(status='planned',owner=None,reviews=[])
                elif c=='rephase':require(status!='cancelled' and 0<len(a.phase.strip())<=60,'Give a phase of 1..60 characters on a live task');t['phase']=a.phase.strip()
                elif c=='assign':require(status in ('planned','blocked'),'Only planned/blocked tasks can change model');require(a.model in MODELS,'Model must be one of '+', '.join(MODELS));t['model']=a.model
                elif c=='cancel':require(status in ('planned','blocked'),'Only planned/blocked tasks may cancel');require(not any(a.id in z['deps'] and z['status']!='cancelled' for z in ts.values()),'Active dependent exists');t['status']='cancelled'
                event(s,c,a.id,actor=getattr(a,'owner',getattr(a,'reviewer',None)),reason=getattr(a,'reason',None));result['status']=t['status']
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except Refusal as e:
        out=json.dumps({'ok':False,'error':str(e),'next_action':e.next_action},ensure_ascii=False)
        print(out);print('ERROR: '+str(e)+chr(10)+out,file=sys.stderr);sys.exit(1)
    except (ValueError,KeyError,OSError,TypeError) as e:print('ERROR: '+str(e),file=sys.stderr);sys.exit(1)
