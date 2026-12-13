"""Periodic maintenance, invoked by dashboard and Claude hooks; no detached service."""
import importlib.util, json, subprocess, time, sys
from axonloop.paths import ENGINE
from project import ROOT,P,ENV,load,read,atomic,transaction,event
from quality import clean_logs

def run(force=False,precommit=False,protect=()):
    cfg=load(ENV)['maintenance'];marker=P/'runtime/maintenance.json'
    with transaction() as s:
        prior=load(marker) if marker.exists() else {}
        if not force and time.time()-prior.get('epoch',0)<cfg['interval_seconds']:return prior
        if any(t['status']=='running' for t in s['tasks'].values()):return {'skipped':'active writers'}
        paths=list(protect)+cfg.get('protected_paths',[])+[p for t in s['tasks'].values() if t['status'] in ('review','blocked') for p in t['files']]
        # Never delete a file covered by a retained snapshot (including completed tasks).
        paths += [x['path'] for b in s['backups'].values() if b['status']=='retained' for x in b['files']]
        apply=cfg['stray_mode']=='delete' and (not precommit or cfg['before_commit'])
        spec=importlib.util.spec_from_file_location('stray',ENGINE/'scripts/clean-stray.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        try:result=m.clean(ROOT,apply,paths) if cfg['stray_mode']!='off' else {'skipped':'disabled'}
        except subprocess.CalledProcessError:result={'skipped':'not a Git repository'}
        logs=clean_logs(cfg['clean_old_logs']);record={'epoch':time.time(),'strays':result,'logs':logs,'precommit':precommit};atomic(marker,record)
        import lessons;pruned=lessons.prune(True)['pruned'];lessons.summary(True)
        from runlog import append
        append('maintenance.log',f"run{' (pre-commit)' if precommit else ''}: strays candidates={len(result.get('candidates',[]))} deleted={len(result.get('deleted',[]))}{' ('+result['skipped']+')' if result.get('skipped') else ''}; old logs={len(logs['files'])}")
        if result.get('deleted') or logs['files']:event(s,'maintenance',deleted=len(result.get('deleted',[])),logs=len(logs['files']))
        return record
if __name__=='__main__':print(json.dumps(run(force=True),indent=2))
