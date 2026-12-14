"""Generate real Claude settings from project policy; run before a new session."""
import argparse,json,sys
from axonloop.core.task_manager import ROOT, ENV, load, atomic, require
from axonloop.paths import ENGINE
p=argparse.ArgumentParser();p.add_argument('--mode',choices=['standard','dev','autonomous']);p.add_argument('--isolated',action='store_true');p.add_argument('--total',type=int);p.add_argument('--haiku',type=int);p.add_argument('--sonnet',type=int);p.add_argument('--opus',type=int);p.add_argument('--depth',type=int);p.add_argument('--teams',action='store_true');p.add_argument('--light',action='store_true',help='low-friction defaults: supervisor decisions, review in proportion to risk, small question budget');p.add_argument('--full',action='store_true',help='full autonomy: grant everything, autonomous mode, no permission prompts');p.add_argument('--bypass',choices=['on','off']);p.add_argument('--apply',action='store_true');a=p.parse_args()
try:
    e=load(ENV);l=e['limits'];
    if a.mode:e['mode']=a.mode
    if a.full:
        from axonloop.core import autonomy as _au;_au.enable_full(e)
    elif a.light:
        from axonloop.core import autonomy as _au;_au.light(e)
    if a.bypass:e.setdefault('runner',{})['bypass_permissions']=a.bypass=='on'
    if e['mode']=='dev':require(a.isolated,'Dev mode requires explicit --isolated confirmation; use a disposable VM/container')
    for m in ('haiku','sonnet','opus'):
        if getattr(a,m) is not None:l['models'][m]=getattr(a,m)
    if a.total is not None:l['total']=a.total
    if a.depth is not None:l['spawn_depth']=a.depth
    if a.teams:e['execution']['experimental_agent_teams']=True
    require(l['total']>0 and all(v>=0 for v in l['models'].values()) and sum(l['models'].values())>=l['total'],'Model quotas must cover positive total')
    require(1<=l['spawn_depth']<=3,'Depth must be 1..3')
    auto=e['mode']=='autonomous'
    if auto:
        from axonloop.core import autonomy
        miss=[n for n in autonomy.REQUIRED if n not in autonomy.granted(e)]
        require(not miss,'Autonomous mode needs the owner grants first: python .axonloop/axonloop.py autonomy request, then grant '+' '.join(miss))
    cfg=load(ENGINE/'integrations/claude/profiles'/f"{'standard' if auto else e['mode']}.json")
    if auto:cfg['permissions']=autonomy.permissions(e)
    cfg['env']={'CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS':str(l['total']),'CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH':str(l['spawn_depth']),'CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS':'1' if e['execution']['experimental_agent_teams'] else '0'}
    target=ROOT/'.claude/settings.json'
    if target.exists():
        current=load(target)
        permissions=current.get('permissions',{})
        for k in ('allow','ask','deny'):
            if auto and k=='ask':cfg['permissions']['ask']=[];continue  # autonomous: nothing is asked, ungranted is denied
            if k in permissions or k in cfg['permissions']:
                cfg['permissions'][k]=list(dict.fromkeys(permissions.get(k,[])+cfg['permissions'].get(k,[])))
        hooks=current.get('hooks',{})
        ours=lambda c:'axonloop/integrations/claude/hooks/' in c or '.axonloop/axonloop.py" hook' in c or '.axonloop/fl.py" hook' in c
        # The AxonLoop source repo runs its hooks from src/ (axonloop/__main__.py hook ...): keep those, add none.
        dev=any('axonloop/__main__.py" hook' in x.get('command','') for v in hooks.values() for h in v for x in h.get('hooks',[]))
        if dev:cfg['hooks']={}
        for k,v in hooks.items():
            extra=[h for h in v if not any(ours(x.get('command','')) for x in h.get('hooks',[]))]
            cfg['hooks'][k]=extra+cfg['hooks'].get(k,[])
        for k in ('allow','ask','deny'):
            if k in cfg['permissions']:cfg['permissions'][k]=[r for r in cfg['permissions'][k] if '.axonloop/scripts/' not in r]  # 0.5 paths
        cfg={**current,**cfg,'env':{**current.get('env',{}),**cfg['env']},'permissions':{**permissions,**cfg['permissions']}}
    P=cfg['permissions']
    if auto:
        lift={r for n,rs in autonomy.DENY_UNLESS.items() if n in autonomy.granted(e) for r in rs}
        P['deny']=[r for r in P.get('deny',[]) if r not in lift];P['defaultMode']='bypassPermissions' if autonomy.bypass(e) else 'acceptEdits'
        if autonomy.bypass(e):cfg['skipDangerousModePermissionPrompt']=True
    else:
        # leaving autonomous mode: drop its blanket allows so prompts come back
        P['allow']=[r for r in P.get('allow',[]) if r not in ('Bash','PowerShell','Edit','Write','NotebookEdit','Agent','Task','WebFetch')]
        if P.get('defaultMode') in ('acceptEdits','bypassPermissions'):P['defaultMode']='default'
        cfg.pop('skipDangerousModePermissionPrompt',None)
    try:mcp_ok='axonloop' in (load(ROOT/'.mcp.json').get('mcpServers') or {})
    except (OSError,ValueError):mcp_ok=False
    if mcp_ok:cfg['enabledMcpjsonServers']=list(dict.fromkeys([*cfg.get('enabledMcpjsonServers',[]),'axonloop']))  # approve the project's own server without a prompt
    # Hooks run through `python`; where that is the Windows Store stub, use this interpreter's real path instead.
    from axonloop.paths import python_cmd
    py=python_cmd()
    if py!='python':
        for v in cfg.get('hooks',{}).values():
            for h in v:
                for x in h.get('hooks',[]):
                    c=x.get('command','')
                    if c.startswith('python ') and ('.axonloop/axonloop.py' in c or '.axonloop/fl.py' in c):x['command']=py+c[len('python'):]
    from axonloop.core import perms as _perms
    P['deny']=list(dict.fromkeys([*P.get('deny',[]),*_perms.SELF_EDIT_DENY]))  # agents never edit their own permissions
    _perms.apply_extras(P,e)  # the owner's rules (perms allow|ask|deny|remove|mode) survive every regeneration
    if auto:cfg['env']['AXONLOOP_MODE']='autonomous'
    else:cfg['env'].pop('AXONLOOP_MODE',None)
    if a.apply:
        if target.exists():atomic(ROOT/'.claude/settings.backup.json',load(target))
        atomic(ENV,e);_perms.force_write(target,cfg);_perms.settle_local(ROOT)
    print(json.dumps({'applied':a.apply,'policy':e,'settings':cfg},indent=2))
except (ValueError,OSError,KeyError) as exc:print(exc,file=sys.stderr);sys.exit(1)
