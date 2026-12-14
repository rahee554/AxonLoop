"""Detect toolchains, generate a conservative setup plan, optionally execute local installs."""
import argparse,json,os,platform,shutil,subprocess,sys,time
from pathlib import Path
from axonloop.core.task_manager import ROOT, P, ENV, scan, atomic, load, require, now
TOOLS={'Rust':['cargo','rustc','rustup'],'Go':['go'],'PHP':['php','composer'],'Laravel':['php','composer'],'JavaScript/TypeScript':['node','npm','pnpm','yarn','bun'],'Python':['python'],'Docker':['docker'],'JVM':['java'],'Java':['java'],'C/C++':['cmake'],'Ruby':['ruby','bundle'],'Flutter':['flutter'],'.NET':['dotnet']}
def inventory():
    info=scan(); names={'git','claude','python','docker','wsl','node','npm','sccache'}|{x for s in info['stack'] for x in TOOLS.get(s,[])}
    tools={x:shutil.which(x) for x in sorted(names)};tools['python']=sys.executable
    actions=[];missing=[]
    def add(cwd,argv,reason):actions.append({'cwd':cwd.relative_to(ROOT).as_posix(),'argv':argv,'reason':reason})
    for rel in info['manifests']:
        f=ROOT/rel;d=f.parent;n=f.name
        if n=='package.json':
            if (d/'pnpm-lock.yaml').is_file():name,argv='pnpm',['pnpm','install','--frozen-lockfile']
            elif (d/'yarn.lock').is_file():missing.append(f'{rel}: inspect Yarn version and locked install flag');continue
            elif (d/'bun.lock').is_file() or (d/'bun.lockb').is_file():name,argv='bun',['bun','install','--frozen-lockfile']
            elif (d/'package-lock.json').is_file():name,argv='npm',['npm','ci','--no-audit','--no-fund']
            else:missing.append(f'{rel}: choose package manager and authorize first lockfile resolution');continue
            if tools.get(name):add(d,argv,'Locked JS dependencies')
            else:missing.append(f'{name} missing for {rel}')
        elif n=='composer.json':
            if not (d/'composer.lock').is_file():missing.append(f'{rel}: composer.lock missing; resolve explicitly')
            elif tools.get('composer') and tools.get('php'):add(d,['composer','install','--no-interaction','--prefer-dist'],'Locked PHP dependencies')
            else:missing.append('Install PHP and Composer for '+rel)
        elif n=='Cargo.toml':
            if not tools.get('cargo'):missing.append('Install Rust toolchain for '+rel)
            elif (d/'Cargo.lock').is_file():add(d,['cargo','fetch','--locked'],'Fetch locked Rust dependencies')
            else:missing.append(f'{rel}: inspect workspace root/lockfile; authorize first resolution if needed')
        elif n=='go.mod':
            if tools.get('go'):add(d,['go','mod','download'],'Go module download; verify go.mod/go.sum diff')
            else:missing.append('Install Go for '+rel)
        elif n=='requirements.txt':
            v=d/'.venv';exe=v/('Scripts/python.exe' if os.name=='nt' else 'bin/python');add(d,[sys.executable,'-m','venv','.venv'],'Isolated Python environment');add(d,[str(exe),'-m','pip','install','-r','requirements.txt'],'Review Python requirements and hashes first')
        elif n=='pyproject.toml':missing.append(f'{rel}: inspect build backend and lockfile before choosing uv/Poetry/pip')
    unique=[];seen=set()
    for x in actions:
        k=(x['cwd'],tuple(x['argv']))
        if k not in seen:seen.add(k);unique.append(x)
    disk=shutil.disk_usage(ROOT)
    return {'at':now(),'stack':info['stack'],'platform':platform.platform(),'architecture':platform.machine(),'cpu_count':os.cpu_count(),'disk_free_gib':round(disk.free/2**30,2),'tools':tools,'actions':unique,'unresolved':sorted(set(missing)),'context':{'wsl':bool(os.environ.get('WSL_DISTRO_NAME')),'container':Path('/.dockerenv').exists(),'virtual_machine':'unknown; verify target and benchmark'},'build_policy':load(ENV).get('build',{})}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--authorized',action='store_true');a=p.parse_args();x=inventory();x['results']=[]
    if a.apply:
        require(a.authorized,'Dependency scripts execute project code; review plan and supply --authorized only after approval or explicit isolated dev authorization')
        for action in x['actions']:
            start=time.monotonic();name='setup-'+str(time.time_ns())+'.log';log=P/'logs'/name;log.parent.mkdir(exist_ok=True)
            with log.open('wb') as out:
                try:r=subprocess.run(action['argv'],cwd=ROOT/action['cwd'],stdout=out,stderr=subprocess.STDOUT,timeout=900);rc=r.returncode
                except (OSError,subprocess.TimeoutExpired):rc=-1
            x['results'].append({**action,'exit_code':rc,'seconds':round(time.monotonic()-start,2),'log':name})
            if rc:break
    atomic(P/'runtime/environment-report.json',x);print(json.dumps(x,indent=2));return 1 if any(y['exit_code'] for y in x['results']) else 0
if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,OSError) as exc:print(str(exc),file=sys.stderr);sys.exit(1)
