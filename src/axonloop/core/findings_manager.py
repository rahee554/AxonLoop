"""Triage reproducible findings into planned fix tasks and independently verify them."""
import argparse,json,sys,uuid
from pathlib import Path
from axonloop.core.task_manager import read, transaction, event, require, task_from, now, load

def record(s, *, title, evidence, tasks, source, severity='medium', run_id=None):
    require(severity in ('low','medium','high','critical'),'Invalid severity')
    require(title.strip() and evidence.strip() and all(t in s['tasks'] for t in tasks),'Invalid finding')
    for f in s['findings'].values():
        if f['source']==source and f['title']==title and f['tasks']==tasks and f['status'] in ('new','confirmed','fixing'):
            if run_id and run_id not in f['runs']:f['runs'].append(run_id)
            f['updated']=now();return f['id']
    fid='F-'+uuid.uuid4().hex[:12];s['findings'][fid]={'id':fid,'title':title,'evidence':evidence,'tasks':tasks,'source':source,'severity':severity,'runs':[run_id] if run_id else [],'status':'new','reviews':[],'fix_task':None,'created':now(),'updated':now()};event(s,'finding-record',finding=fid);return fid

def triage(s,f,reviewer,verdict,evidence,fix=None):
    require(reviewer.strip() and evidence.strip(),'Reviewer and evidence required')
    require(f['status'] in ('new','confirmed'),'Finding already triaged')
    require(reviewer not in {s['tasks'][t]['owner'] for t in f['tasks']},'Source task owner cannot triage own finding')
    require(verdict in ('confirm','dismiss'),'Invalid verdict')
    f['reviews'].append({'at':now(),'reviewer':reviewer,'verdict':verdict,'evidence':evidence});f['updated']=now()
    if verdict=='dismiss':
        if f['severity'] not in ('high','critical') or len({r['reviewer'] for r in f['reviews'] if r['verdict']=='dismiss'})>=2:f['status']='dismissed'
        else:f['status']='new'
    elif fix:
        t=task_from(fix);require(t['id'] not in s['tasks'],'Duplicate fix ID');require(not set(t['deps'])&set(f['tasks']),'Fix must not depend on affected task completing');t['finding']=f['id'];s['tasks'][t['id']]=t;f.update(status='fixing',fix_task=t['id']);event(s,'fix-planned',t['id'],finding=f['id'])
    else:f['status']='confirmed'
    event(s,'finding-triage',finding=f['id'],verdict=verdict)

def verify(s,f,reviewer,evidence):
    require(f['status'] in ('confirmed','fixing'),'Confirm finding first');require(reviewer.strip() and evidence.strip(),'Reviewer and evidence required')
    owners={s['tasks'][t]['owner'] for t in f['tasks']};fix=f['fix_task']
    if fix:require(s['tasks'][fix]['status']=='done','Fix task not done');owners.add(s['tasks'][fix]['owner'])
    require(reviewer not in owners,'Independent verifier required')
    if f['source'].startswith('test:'):
        from axonloop.scripts.quality import digest
        x=s['tests'][f['source'][5:]];require(x['runs'],'No run');r=x['runs'][-1];require(r['status']=='pass' and r['fingerprint']==digest(x['paths']) and r['at']>=f['created'],'Fresh passing rerun required')
        if fix:require(r['at']>=s['tasks'][fix]['updated'],'Rerun after fix completion')
        f['verification_run']=r.get('id')
    else:
        import re
        migrated_fix=bool(f.get('migrated_from')) and re.search(r'\b[0-9a-f]{7,40}\b',evidence)
        require(fix is not None or migrated_fix,'Non-test finding requires a verified fix task (migrated findings: cite the fix commit SHA in the evidence)')
    f['reviews'].append({'at':now(),'reviewer':reviewer,'verdict':'verified','evidence':evidence});f.update(status='verified',updated=now());event(s,'finding-verified',finding=f['id'])

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    for name,args in {'list':[],'show':['id'],'add':['file'],'triage':['id','reviewer','verdict','evidence'],'verify':['id','reviewer','evidence']}.items():
        a=sub.add_parser(name)
        for k in args:a.add_argument(k)
        if name=='triage':a.add_argument('--fix',help='JSON task specification')
    a=p.parse_args()
    if a.cmd in ('list','show'):
        fs=read()['findings'];out=fs if a.cmd=='list' else fs[a.id]
    else:
        with transaction() as s:
            if a.cmd=='add':out={'id':record(s,**load(Path(a.file)))}
            elif a.cmd=='triage':triage(s,s['findings'][a.id],a.reviewer,a.verdict,a.evidence,load(Path(a.fix)) if a.fix else None);out=s['findings'][a.id]
            else:verify(s,s['findings'][a.id],a.reviewer,a.evidence);out=s['findings'][a.id]
    print(json.dumps(out,indent=2))
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,TypeError) as e:print('ERROR: '+str(e),file=sys.stderr);sys.exit(1)
