"""Inventory existing AI configuration/docs and archive explicitly approved stale files.
Never infers staleness from age, never silently overwrites or permanently deletes.
"""
import argparse, hashlib, json, os, shutil, sys, uuid
from pathlib import Path
from axonloop.core.task_manager import ROOT, P, atomic, now, require, transaction, event

ARCHIVE = P / 'archive' / 'migration'
PROTECTED = {'CLAUDE.md', '.claude/CLAUDE.md', '.claude/settings.json', '.axonloop/config/environment.json', '.gitignore', 'README.md'}

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def allowed(rel):
    require(isinstance(rel, str) and '\\' not in rel, 'Use repository-relative POSIX path')
    parts = rel.split('/')
    require(all(x not in ('', '.', '..') for x in parts), 'Unsafe path')
    require(rel not in PROTECTED, 'Protected root/config file: merge manually')
    require(rel.startswith(('docs/', '.claude/agents/', '.claude/skills/', '.claude/hooks/', '.claude/commands/', '.claude/rules/')), 'Only explicit documentation or AI configuration files may be archived')
    p = ROOT / rel
    require(not any((ROOT / Path(*parts[:i])).is_symlink() for i in range(1,len(parts)+1)), 'Symlink refused')
    return p

def audit():
    items=[]
    for folder in ('docs','.claude/agents','.claude/skills','.claude/hooks','.claude/commands','.claude/rules'):
        d=ROOT/folder
        if not d.is_dir() or d.is_symlink(): continue
        for base, dirs, names in os.walk(d, followlinks=False):
            dirs[:]=sorted(x for x in dirs if x != '__pycache__' and not (Path(base)/x).is_symlink())
            for name in sorted(names):
                p=Path(base)/name
                if p.is_symlink() or not p.is_file() or p.suffix=='.pyc':continue
                rel=p.relative_to(ROOT).as_posix();items.append({'path':rel,'sha256':digest(p),'bytes':p.stat().st_size})
    by_hash={}
    for x in items:by_hash.setdefault(x['sha256'],[]).append(x['path'])
    return {'at':now(),'files':items,'exact_duplicate_groups':[g for g in by_hash.values() if len(g)>1], 'note':'Duplicate content is only a candidate, not permission to remove. Inspect dependencies, references, purpose and user instructions.'}

def archive(manifest):
    require(isinstance(manifest,list) and manifest,'Expected a non-empty array of approved files')
    require(len({x['path'] for x in manifest})==len(manifest),'Duplicate entries')
    aid=uuid.uuid4().hex; dest=ARCHIVE/aid
    with transaction() as s:
        require(not any(t['status']=='running' for t in s['tasks'].values()),'Stop active workers before configuration migration')
        for x in manifest:
            p=allowed(x['path']);require(p.is_file() and digest(p)==x['sha256'],'Missing or changed since audit: '+x['path']);require(isinstance(x.get('reason'),str) and x['reason'].strip(),'Reason required')
        # Copy and verify all files before removing any source. Partial failures retain all backups.
        for x in manifest:
            p=allowed(x['path']);q=dest/'files'/x['path'];q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q);require(digest(q)==x['sha256'],'Archive verification failed')
        atomic(dest/'manifest.json',{'id':aid,'at':now(),'files':manifest})
        for x in manifest:
            p=allowed(x['path']);require(digest(p)==x['sha256'],'Source changed during migration; archive retained');p.unlink()
        event(s,'migration-archive',archive=aid,paths=[x['path'] for x in manifest])
    return {'archive':aid,'files':len(manifest),'restore':'axonloop.py migrate restore '+aid}

def restore(aid):
    require(len(aid)==32 and all(c in '0123456789abcdef' for c in aid),'Invalid archive ID')
    dest=ARCHIVE/aid; m=json.loads((dest/'manifest.json').read_text(encoding='utf-8'))
    with transaction() as s:
        require(not any(t['status']=='running' for t in s['tasks'].values()),'Stop active workers before restore')
        for x in m['files']:
            p=allowed(x['path']);q=dest/'files'/x['path'];require(not p.exists() or (p.is_file() and digest(p)==x['sha256']),'Restore collision: '+x['path']);require(q.is_file() and digest(q)==x['sha256'],'Archive corrupt')
        for x in m['files']:
            p=allowed(x['path']);p.parent.mkdir(parents=True,exist_ok=True)
            if not p.exists():
                with p.open('xb') as f:f.write((dest/'files'/x['path']).read_bytes())
        event(s,'migration-restore',archive=aid)
    return {'restored':aid,'archive_retained':True}

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True);a=sub.add_parser('audit');a.add_argument('--save',action='store_true');a=sub.add_parser('archive');a.add_argument('manifest');a.add_argument('--approved',action='store_true');a=sub.add_parser('restore');a.add_argument('id');a.add_argument('--approved',action='store_true');a=p.parse_args()
    if a.cmd=='audit':
        out=audit()
        if a.save:atomic(P/'archive'/'migration-audit.json',out);out={'files':len(out['files']),'duplicate_groups':len(out['exact_duplicate_groups']),'report':'.axonloop/archive/migration-audit.json'}
    else:
        require(a.approved,'Explicit user approval required for migration/restore')
        out=archive(json.loads(Path(a.manifest).read_text(encoding='utf-8'))) if a.cmd=='archive' else restore(a.id)
    print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError) as e:sys.exit(str(e))
