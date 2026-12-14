#!/usr/bin/env python3
"""Report or delete untracked, non-ignored, zero-byte regular Git files."""
import argparse, os, stat, subprocess, sys
from pathlib import Path
ALLOW_NAMES={'.gitkeep','__init__.py','.keep','.nojekyll','.nomedia','py.typed'}
PROTECTED={'.git','.project','.claude','.log','.axonloop'}
def git(root,*args):
    return subprocess.run(['git','-C',str(root),*args],capture_output=True,check=True).stdout

def repo_root():
    return Path(os.fsdecode(git(Path.cwd(),'rev-parse','--show-toplevel')).strip()).resolve()

def untracked(root):
    return {os.fsdecode(p) for p in git(root,'ls-files','-o','--exclude-standard','-z').split(b'\0') if p}

def candidate(root,rel):
    p=Path(rel)
    if p.is_absolute() or '..' in p.parts or p.name in ALLOW_NAMES or p.name.startswith('.') or any(part in PROTECTED for part in p.parts):return None
    if any((root/Path(*p.parts[:i])).is_symlink() for i in range(1,len(p.parts)+1)):return None
    full=root/p
    try:
        s=full.lstat()
        if stat.S_ISREG(s.st_mode) and s.st_size==0 and s.st_nlink==1 and full.resolve().is_relative_to(root):return s
    except OSError:pass
    return None

def clean(root,delete=False,protected=()):
    root=Path(root).resolve(); found=[]; removed=[]; skipped=[]
    def excluded(rel):return any(p in ('.','*') or rel==p.rstrip('/') or rel.startswith(p.rstrip('/')+'/') for p in protected)
    for rel in sorted(untracked(root)):
        if excluded(rel):continue
        before=candidate(root,rel)
        if before is None:continue
        found.append(rel)
        if delete:
            # Recheck Git eligibility, inode and size just before unlink. Do not run during writers.
            after=candidate(root,rel)
            if rel not in untracked(root) or after is None or (before.st_dev,before.st_ino,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_mtime_ns):skipped.append(rel);continue
            try:(root/rel).unlink();removed.append(rel)
            except OSError:skipped.append(rel)
    return {'candidates':found,'deleted':removed,'skipped':skipped,'applied':delete}

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--delete',action='store_true');x=a.parse_args()
    root=repo_root();protected=[]
    # Protect declared files of active/reviewing work even on manual invocation.
    from axonloop.core.task_manager import ROOT, read
    if root==ROOT.resolve():
        s=read();protected=[p for t in s['tasks'].values() if t['status'] in ('running','review','blocked') for p in t['files']];protected += [x['path'] for b in s['backups'].values() if b['status']=='retained' for x in b['files']]
    result=clean(root,x.delete,protected)
    for rel in result['candidates']:print(('delete ' if rel in result['deleted'] else 'stray  ')+repr(rel))
    print(f"{len(result['candidates'])} candidate(s); {len(result['deleted'])} deleted; {len(result['skipped'])} skipped.")
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,ValueError,subprocess.CalledProcessError) as e:print('Cleaner error: '+str(e),file=sys.stderr);sys.exit(1)
