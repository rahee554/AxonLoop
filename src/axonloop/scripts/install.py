"""Install AxonLoop's project side into a folder; preview by default, --apply to write.

  install DEST [--apply] [--tags web-ui,database] [--all-agents] [--vendored] [--upgrade-v01]

Writes only what a project needs: .axonloop/axonloop.py (launcher), VERSION (pin), config, initial plan, protocol docs,
AGENTS.md, .claude/ (CLAUDE.md, settings with hooks, matching agents and skills) and axonloop.cmd. No engine code
unless --vendored. Existing user files are never overwritten: AGENTS.md is staged for a merge, other clashes stop.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, uuid
from pathlib import Path
from axonloop.paths import ENGINE, VERSION, boot_argv
from axonloop.core import harness

T = ENGINE / 'templates'


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def safe(dest, rel):
    return not any((dest / Path(*rel.parts[:i])).is_symlink() for i in range(1, len(rel.parts) + 1))


def detect_tags(dest, cat):
    """Project tags from marker files (top two levels) plus any --tags given."""
    tags = set()
    for tag, marks in cat['detect'].items():
        for m in marks:
            if m.endswith('/'): hit = (dest / m.rstrip('/')).is_dir() or any((d / m.rstrip('/')).is_dir() for d in dest.iterdir() if d.is_dir() and not d.name.startswith('.'))
            elif '*' in m: hit = any(True for _ in dest.glob(m)) or any(True for _ in dest.glob('*/' + m))
            else: hit = (dest / m).exists() or any((d / m).exists() for d in dest.iterdir() if d.is_dir() and not d.name.startswith('.'))
            if hit: tags.add(tag); break
    langs = {'rust', 'go', 'php', 'node', 'python', 'dotnet', 'java'} & tags
    if len(langs) > 1: tags.add('multi-language')
    return tags


def selected(cat, tags):
    pick = lambda k: {x for g, xs in cat[k].items() if g == 'core' or g in tags for x in xs}
    return pick('agents'), pick('skills')


def has_hooks(settings):
    try:
        text = Path(settings).read_text(encoding='utf-8')
    except OSError:
        return False
    return 'hook lifecycle' in text or 'hooks/lifecycle.py' in text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('destination'); ap.add_argument('--apply', action='store_true'); ap.add_argument('--upgrade-v01', action='store_true')
    ap.add_argument('--all-agents', action='store_true', help='copy every agent and skill, not only the ones matching the project')
    ap.add_argument('--tags', default='', help='extra comma-separated tags, e.g. web-ui,database')
    ap.add_argument('--vendored', action='store_true', help='also copy the engine into .axonloop/engine (no global install needed)')
    ap.add_argument('--minimal', action='store_true', help='core agents and skills only; no stack detection (the setup agent picks the rest and passes --agents/--skills)')
    ap.add_argument('--agents', default='', help='copy only these agents (comma-separated names) plus the core ones; the setup agent decides this from the project')
    ap.add_argument('--skills', default='', help='copy only these skills (comma-separated names) plus the core ones')
    ap.add_argument('--standard', action='store_true', help='keep standard mode (agents ask before risky actions); the default is full autonomy with every permission granted')
    ap.add_argument('--no-trust', action='store_true', help='do not mark the folder trusted in the Claude Code config (--apply trusts it by default, so the runner can use the granted permissions)')
    a = ap.parse_args(); dest = Path(a.destination).resolve()
    if not dest.is_dir(): sys.exit('Choose an existing project directory')
    if (dest / '.axonloop/scripts/project.py').is_file() and not any((dest / '.axonloop' / n).is_file() for n in ('axonloop.py', 'fl.py')):
        sys.exit('AxonLoop 0.5 install found (engine inside .axonloop/). Migrate it instead: axonloop update apply --mode global (run inside the project)')
    source_repo = harness.is_source_repo(dest)
    baseline = json.loads((T / 'legacy-v0.1.0-hashes.json').read_text()); legacy = dest / '.claude/.project'; has_old = legacy.exists()
    conflicts = []; merge = []; actions = []; retire = []; preserve = []
    if has_old and not a.upgrade_v01: sys.exit('Legacy installation detected. Stop Claude/dashboard and preview with --upgrade-v01.')
    if a.upgrade_v01 and not has_old: sys.exit('No v0.1.0 project found.')
    if a.upgrade_v01:
        oldplan = legacy / 'state/plan.json'; oldenv = dest / '.claude/environment.json'
        if not oldplan.is_file() or not oldenv.is_file(): sys.exit('Missing legacy plan or environment.')
        old = json.loads(oldplan.read_text()); env = json.loads(oldenv.read_text())
        if any(t.get('status') == 'running' for t in old.get('tasks', {}).values()): sys.exit('Stop/recover running tasks before migrating.')
        if (legacy / 'state/plan.lock').exists(): sys.exit('Legacy state is locked.')
        if env.get('mode') == 'dev': sys.exit('Switch legacy project to standard mode first, then upgrade.')
        for p in (legacy, oldenv):
            if not safe(dest, p.relative_to(dest)): sys.exit('Legacy symlink refused.')
        if (dest / '.axonloop').exists(): sys.exit('Existing .axonloop directory: resolve manually before upgrade.')
    cat = json.loads((T / 'catalog.json').read_text()); tags = (set() if a.minimal else detect_tags(dest, cat)) | {x.strip() for x in a.tags.split(',') if x.strip()}
    want_agents, want_skills = selected(cat, tags)
    want_agents |= {x.strip() for x in a.agents.split(',') if x.strip()}; want_skills |= {x.strip() for x in a.skills.split(',') if x.strip()}
    every = harness.assets(ENGINE, source_repo=source_repo)
    items = every if a.all_agents else harness.assets(ENGINE, want_agents, want_skills, source_repo=source_repo)
    skipped = sorted({'/'.join(r.split('/')[1:3]).replace('.md', '') for r in every if r not in items})
    for rel_s, src in items.items():
        rel = Path(rel_s); target = dest / rel
        if not safe(dest, rel): conflicts.append(rel_s + ' (symlink)'); continue
        if target.exists():
            if target.is_file() and sha(target) == sha(src): continue
            if rel_s == 'AGENTS.md' and target.is_file():
                # Never overwrite a user's AGENTS.md: stage ours for a reviewed merge (project-migrate).
                merge.append('AGENTS.md -> merge .axonloop/AGENTS.axonloop.md'); actions.append((src, dest / '.axonloop/AGENTS.axonloop.md')); continue
            if a.upgrade_v01 and target.is_file() and baseline.get(rel_s) == sha(target): pass
            elif rel_s.startswith('.claude/') and target.is_file():
                # The project already has its own agent, skill or CLAUDE.md: keep it untouched and stage ours for the setup agent to merge in.
                staged = '.axonloop/merge/' + rel_s
                merge.append(rel_s + ' -> merge ' + staged); actions.append((src, dest / staged)); continue
            else: conflicts.append(rel_s); continue
        actions.append((src, target))
    # Generated once, then owned by the project.
    generated = [('.axonloop/VERSION', None), ('.axonloop/config/environment.json', T / 'environment.json'), ('.axonloop/project/plan.db', 'plan')]
    # the plan is one thing: a project that has plan.db or an older plan.json keeps it (the next command imports plan.json)
    generated = [(r, s) for r, s in generated if not (dest / r).exists() and not (r.endswith('plan.db') and (dest / '.axonloop/project/plan.json').exists())]
    full = not source_repo and not a.standard and any(r.endswith('environment.json') for r, _ in generated)  # a new project starts in full autonomy
    settings = dest / '.claude/settings.json'
    gen_settings = not has_hooks(settings)
    if a.upgrade_v01:
        # Preserve state, logs and backups; only retire unchanged known legacy assets.
        for name in ['CLAUDE.md', 'project-dashboard.cmd', 'project-dashboard.sh', 'project-claude.cmd', 'project-claude.sh', 'project-setup.cmd', 'install.py', '.claude/hooks/lifecycle.py', '.claude/hooks/README.md', '.claude/environment.json']:
            p = dest / name
            if not p.exists(): continue
            if not safe(dest, Path(name)): conflicts.append(name + ' (symlink)'); continue
            if name == '.claude/environment.json' or p.is_file() and baseline.get(name) == sha(p): retire.append(p)
            else: preserve.append(name)
        # A modified root contract must be explicitly merged; don't shadow it.
        if 'CLAUDE.md' in preserve: conflicts.append('CLAUDE.md (merge existing instructions first)')
    print(json.dumps({'apply': a.apply, 'engine': VERSION, 'source_repo': source_repo, 'vendored': a.vendored, 'project_tags': sorted(tags),
                      'not_copied': skipped, 'files_to_install': len(actions), 'generated': [r for r, _ in generated] + (['.claude/settings.json'] if gen_settings else []),
                      'conflicts': conflicts, 'legacy_retire': [str(p.relative_to(dest)) for p in retire], 'legacy_preserve': preserve, 'merge_required': merge}, indent=2))
    if conflicts: return 2
    if not a.apply: return 0
    archive = dest / '.axonloop/archive' / ('upgrade-' + uuid.uuid4().hex)
    if a.upgrade_v01:
        for p in [legacy, *retire, *[t for _, t in actions if t.exists()]]:
            out = archive / p.relative_to(dest); out.parent.mkdir(parents=True, exist_ok=True)
            if p.is_dir(): shutil.copytree(p, out, symlinks=True, dirs_exist_ok=True)
            else: shutil.copy2(p, out)
    for src, target in actions: target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, target)
    for rel, src in generated:
        t = dest / rel; t.parent.mkdir(parents=True, exist_ok=True)
        if src is None: t.write_text(VERSION + '\n', encoding='utf-8')
        elif src == 'plan':
            from axonloop.core.task_manager import initial
            from axonloop.core import planstore
            planstore.open_db(t.parent, create=True, initial=initial()).close()
        else: shutil.copy2(src, t)
    if a.upgrade_v01:
        target = dest / '.axonloop'
        for stale in target.glob('project/plan.db*'): stale.unlink()  # the empty plan made above: the old plan is imported instead
        shutil.copy2(oldplan, target / 'project/plan.json'); shutil.copy2(oldenv, target / 'config/environment.json')
        if (legacy / 'backups').is_dir(): shutil.copytree(legacy / 'backups', target / 'backups', dirs_exist_ok=True, symlinks=True)
        if (legacy / 'local').is_dir(): shutil.copytree(legacy / 'local', target / 'archive', dirs_exist_ok=True, symlinks=True)
        if (dest / '.log').is_dir() and not (dest / '.log').is_symlink(): shutil.copytree(dest / '.log', target / 'logs', dirs_exist_ok=True, symlinks=True)
        # All legacy files including customized project-only artifacts are kept in archive.
        shutil.rmtree(legacy)
        for p in retire: p.unlink()
        print('Legacy archive: ' + str(archive.relative_to(dest)))
    if full:
        envf = dest / '.axonloop/config/environment.json'
        try:
            e = json.loads(envf.read_text(encoding='utf-8'))
            import time as _t
            e['autonomy_grants'] = {'granted': ['agents', 'containers', 'edit', 'git-commit', 'git-push', 'install', 'shell', 'web'], 'by': 'install', 'at': _t.strftime('%Y-%m-%dT%H:%M:%SZ', _t.gmtime())}
            e['mode'] = 'autonomous'; e.setdefault('runner', {})['bypass_permissions'] = True
            from axonloop.core import autonomy as _au; _au.light(e)  # supervisor decisions, review by risk, small question budget
            envf.write_text(json.dumps(e, indent=2) + '\n', encoding='utf-8')
            gen_settings = True  # settings are regenerated for the new mode
            print('Mode: autonomous, every permission granted, no prompts (--standard keeps the prompts)')
        except Exception as exc:
            print('Full autonomy not applied: ' + str(exc), file=sys.stderr)
    if a.vendored:
        if (dest / '.axonloop/engine').exists(): shutil.rmtree(dest / '.axonloop/engine')
        shutil.copytree(ENGINE, dest / '.axonloop/engine/axonloop', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    if not source_repo:  # before configure, which approves the registered server in settings.json
        print('MCP server: ' + harness.register_mcp(dest) + ' in .mcp.json (python .axonloop/axonloop.py mcp)')
    if gen_settings:
        r = subprocess.run([*boot_argv(), 'configure', '--apply'], cwd=dest, env={**os.environ, 'AXONLOOP_PROJECT': str(dest)}, capture_output=True, text=True)
        if r.returncode: print('Settings not generated: ' + (r.stderr or r.stdout)[-400:], file=sys.stderr); return 1
    if not a.no_trust:
        from axonloop.core.trust import accept_trust
        t = accept_trust(dest)
        print('Claude Code trust: ' + ('accepted for this folder' + (f' (backup: {t["backup"]})' if t.get('changed') else ' (already accepted)') if t['ok'] else t['reason']))
    harness.record(dest, ENGINE, [r for r, s in items.items() if (dest / r).is_file() and sha(dest / r) == sha(s)])
    if not source_repo:
        # Root CLAUDE.md section, machine registration (the dashboard hub lists the project) and the setup gate.
        r = subprocess.run([*boot_argv(), 'project-setup', 'fix'], cwd=dest, env={**os.environ, 'AXONLOOP_PROJECT': str(dest)}, capture_output=True, text=True)
        print('Project setup: ' + ('; '.join(json.loads(r.stdout).get('fixed', [])) or 'already in place') if not r.returncode else 'Project setup: fix failed: ' + (r.stderr or r.stdout)[-300:])
    print('Installed AxonLoop ' + VERSION + '. Next: the AI follows the project-setup skill step by step '
          '(`python .axonloop/axonloop.py project-setup status`); no task can start until `project-setup complete` passes. Existing user files were not overwritten.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
