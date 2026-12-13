// Compact project tree (role=tree): projects -> sessions -> agents / session terminals, project terminals,
// plus read-only "Discovered" Claude Code projects from the server snapshot (discovered.projects).
import {memo, useEffect, useState} from 'react';
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {api} from '../api.js';
import {byRecency, lastActivity, rel, arr} from '../util.js';
import {normSession, projectName, allSubagentsOf, sessionsForProject, discoveredAgents, normAgent} from '../discovered.js';
import {chatTitle} from '../markdown.jsx';
import {Icon, Dot} from './Icons.jsx';
import {ProjectPanel, SessionOpModal, BashKillModal} from './ProjectPanel.jsx';

function treeKey(e, o) {
  if (e.target !== e.currentTarget) return;
  const rows = [...e.currentTarget.closest('[role=tree]').querySelectorAll('[role=treeitem]')], i = rows.indexOf(e.currentTarget);
  const go = j => { if (rows[j]) { e.preventDefault(); rows[j].focus(); } };
  if (e.key === 'ArrowDown') go(i + 1); else if (e.key === 'ArrowUp') go(i - 1); else if (e.key === 'Home') go(0); else if (e.key === 'End') go(rows.length - 1);
  else if (e.key === 'ArrowRight') { if (o.toggle && !o.expanded) { e.preventDefault(); o.toggle(); } else go(i + 1); }
  else if (e.key === 'ArrowLeft') {
    if (o.toggle && o.expanded) { e.preventDefault(); o.toggle(); }
    else for (let j = i - 1; j >= 0; j--) if (+rows[j].getAttribute('aria-level') < o.level) { go(j); break; }
  } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (o.onActivate) o.onActivate(); }
  else if ((e.key === 'F10' && e.shiftKey) || e.key === 'ContextMenu') { if (o.menu) o.menu(e); }
}

function Row(o) {
  const guides = [];
  for (let i = 1; i < o.level; i++) guides.push(<span key={i} className="guide" aria-hidden="true" />);
  return (
    <div role="treeitem" aria-level={o.level} aria-expanded={o.toggle ? !!o.expanded : undefined} aria-selected={!!o.selected}
      tabIndex={o.tab ? 0 : -1} className={'tree-row ' + (o.cls || '') + (o.selected ? ' selected' : '')} title={o.title} data-folder={o.folder}
      onClick={o.onActivate} onKeyDown={e => treeKey(e, o)} onContextMenu={o.menu ? e => o.menu(e) : undefined}>
      {guides}
      <span className="chev" aria-hidden="true" onClick={o.toggle ? e => { e.stopPropagation(); o.toggle(); } : undefined}>
        {o.toggle ? <Icon name={o.expanded ? 'chevronDown' : 'chevronRight'} size={12} /> : null}
      </span>
      {o.icon || null}
      <span className="name">{o.label}</span>
      {o.after || null}
    </div>
  );
}

// Hover actions; also visible on keyboard focus. Keyboard path is the row context menu (Shift+F10).
const RowActions = ({items}) => (
  <span className="row-actions">
    {items.map(([icon, label, fn]) => <button key={label} type="button" className="icon" tabIndex={-1} title={label} aria-label={label} onClick={e => { e.stopPropagation(); fn(e); }}><Icon name={icon} /></button>)}
  </span>
);

const termRow = (t, level, selectedTerminal) => (
  <Row key={'t' + t.id} level={level} selected={selectedTerminal === t.id} title={(t.name || '') + ' · ' + (t.cwd || '')}
    icon={<><Dot status={t.status} /><Icon name="terminal" className="muted" /></>} label={t.name}
    after={<span className="time">{t.status}</span>} onActivate={() => A.selectTerminal(t)} menu={e => A.terminalMenu(e, t)} />
);

// Sessions of a discovered project, from discovered.projects[i].sessions. Field names are read defensively:
// id|sessionId, state|status ('active'|'idle'), subagentCount|subagents (number or array), lastActivity, firstPrompt|summary.
// Nothing is inferred: a missing value is shown as an em dash with a tooltip.
const note = (key, text, cls) => <Row key={key} level={2} cls={'disc-note ' + (cls || '')} label={text} title={text} />;
function discoveredSessions(it, reg, discovered, collapsed) {
  if (it.sessionsError || it.sessionsStatus === 'error') return [note('e' + it.folder, 'Could not read sessions: ' + String(it.sessionsError || 'error'), 'danger')];
  if (!Array.isArray(it.sessions)) return [note('n' + it.folder, `Session details not provided by the server (${it.sessionCount} transcript${it.sessionCount === 1 ? '' : 's'} on disk).`, 'muted')];
  if (!it.sessions.length) return [note('z' + it.folder, it.sessionCount ? `No readable sessions (${it.sessionCount} transcript file${it.sessionCount === 1 ? '' : 's'} on disk).` : 'No sessions in this project.', 'muted')];
  const rows = it.sessions.map((raw, i) => {
    const s = normSession(raw, i, it), id = s.id, state = s.state, subs = s.subagents, when = s.lastActivity, prompt = s.prompt;
    const row = (
      <Row key={'ds' + it.folder + id} level={2} cls="disc-session" title={s.title + (s.promptDiffers ? '\nFirst prompt: ' + prompt : '') + '\nSession ' + id}
        icon={<span className={'chip chip-' + (state === 'active' ? 'active' : state === 'idle' ? 'idle' : 'other')} title={'State reported by discovery: ' + state}>{state}</span>}
        label={s.untitled ? <span className="muted">{s.title}</span> : s.title}
        onActivate={() => A.openDiscoveredTranscript(s)} menu={e => A.transcriptMenu(e, s)}
        after={<>
          <span className="badge syntax-purple" title={subs == null ? 'Subagent count not reported' : subs + ' subagent' + (subs === 1 ? '' : 's')}><Icon name="agent" size={11} />{subs == null ? '—' : subs}</span>
          <span className="time" title={when || 'Last activity not reported'}>{when ? rel(when) : '—'}</span>
          <RowActions items={[['more', 'Session actions', e => A.transcriptMenu(e, s)]]} />
          {reg ? <button type="button" className="small" title="Resume this Claude session as a workspace chat (imports its history)" onClick={e => { e.stopPropagation(); A.importHistory(reg.id, {sessionId: id, summary: s.untitled ? prompt : s.title}); }}>Resume</button> : null}
        </>} />
    );
    // Every subagent of this session (newest first, max 100) behind an expandable "N subagents" row; each opens read-only.
    const subsAll = allSubagentsOf(discovered, s), sk = 'dsub:' + it.folder + ':' + id, subOpen = !!collapsed[sk];
    const agentRows = !subsAll.length ? [] : [
      <Row key={'dsg' + it.folder + id} level={3} cls="disc-subgroup" expanded={subOpen} toggle={() => A.setCollapsed(sk, !subOpen)} onActivate={() => A.setCollapsed(sk, !subOpen)}
        title={subsAll.length + ' subagent transcript' + (subsAll.length === 1 ? '' : 's') + (s.subagents > subsAll.length ? ' (newest ' + subsAll.length + ' of ' + s.subagents + ')' : '')}
        icon={<Icon name="agent" size={13} className="syntax-purple" />}
        label={subsAll.length + ' subagent' + (subsAll.length === 1 ? '' : 's') + (s.subagents > subsAll.length ? ' (newest of ' + s.subagents + ')' : '')}
        after={subsAll.some(a => a.state === 'active') ? <span className="chip chip-active">{subsAll.filter(a => a.state === 'active').length} active</span> : null} />,
      ...(subOpen ? subsAll.map(a => (
        <Row key={'da' + it.folder + id + a.agentId} level={4} cls="disc-agent" title={'Subagent: ' + a.title + String.fromCharCode(10) + 'Parent session: ' + a.parentTitle + String.fromCharCode(10) + 'Open read-only transcript'}
          icon={<span className={'chip chip-' + (a.state === 'active' ? 'active' : 'idle')}>{a.state}</span>} label={a.title} onActivate={() => A.openDiscoveredTranscript(a)}
          after={<>{modelLabel(a.model) ? <span className="badge" title="Model">{modelLabel(a.model)}</span> : null}<span className="time" title={a.lastActivity || ''}>{a.lastActivity ? rel(a.lastActivity) : '—'}</span></>} />
      )) : [])
    ];
    return agentRows.length ? [row, ...agentRows] : row;
  }).flat();
  const total = typeof it.sessionTotal === 'number' ? it.sessionTotal : it.sessionCount;
  if (total > it.sessions.length) rows.push(note('m' + it.folder, `Showing the ${it.sessions.length} most recent of ${total} sessions.`, 'muted'));
  return rows;
}

// Finished Bash commands leave the rail a minute after the UI first sees them done (running ones always stay).
const BASH_DONE_MS = 60000;
const bashDoneSeen = new Map();
function visibleBash(x) {
  const now = Date.now();
  return (x.bash || []).filter((c, i) => {
    if (c.state === 'running') return true;
    const key = x.id + ':' + (typeof c.index === 'number' ? c.index : i);
    if (!bashDoneSeen.has(key)) bashDoneSeen.set(key, now);
    return now - bashDoneSeen.get(key) < BASH_DONE_MS;
  });
}

function DiscoveredSection({discovered, registered, collapsed}) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick(n => n + 1), 5000); return () => clearInterval(t); }, []);
  const dp = discovered.projects || {status: 'pending', items: []}, open = !collapsed['disc:projects'];
  const items = dp.items || [];
  let body;
  if (dp.status === 'unavailable') body = <p className="note">Project discovery is not provided by this server.</p>;
  else if (dp.status === 'error') body = <p className="note danger">Discovery failed: {String(dp.error || 'unknown error')}</p>;
  else if (dp.status === 'pending' || !dp.checkedAt) body = <p className="note">Scanning ~/.claude/projects…</p>;
  else if (!items.length) body = <p className="note">No Claude Code projects found in ~/.claude/projects.</p>;
  else body = (
    <div role="tree" aria-label="Discovered Claude Code projects" className="tree">
      {items.map(it => {
        const reg = it.path && registered.find(p => String(p.path || '').toLowerCase() === String(it.path).toLowerCase());
        const name = projectName(it), active = arr(it.sessions).filter(x => (x.state || x.status) === 'active').length;
        // Projects with an active session start expanded; an explicit user toggle is remembered either way.
        const k = 'dpopen:' + it.folder, open = k in collapsed ? !!collapsed[k] : active > 0, toggle = () => A.setCollapsed(k, !open);
        const rows = [
          <Row key={'dp' + it.folder} level={1} cls="disc-project" folder={it.folder} expanded={open} toggle={toggle} onActivate={toggle}
            title={it.path || it.folder + ' (path could not be decoded unambiguously)'} label={name}
            icon={<Icon name={open ? 'folderOpen' : 'folder'} className="syntax-blue" />}
            after={<>
              {active ? <span className="chip chip-active" title={active + ' active session' + (active === 1 ? '' : 's') + ' (recent transcript writes)'}>{active} active</span> : null}
              <span className="badge" title={'Sessions (transcripts) on disk: ' + it.sessionCount}><Icon name="session" size={11} />{it.sessionCount}</span>
              <span className="time" title={it.lastActivity || 'No transcript timestamp'}>{it.lastActivity ? rel(it.lastActivity) : '—'}</span>
              {reg ? <span className="badge good" title="Already open in the workspace"><Icon name="check" size={11} /></span>
                : <button type="button" className="small" disabled={!it.path} title={it.path ? 'Open ' + it.path + ' as a workspace project' : 'Path unknown; use + Project'}
                  onClick={e => { e.stopPropagation(); A.act(() => A.registerProject(it.path)); }}>Open</button>}
            </>} />
        ];
        if (open) rows.push(...discoveredSessions(it, reg, discovered, collapsed));
        return rows;
      })}
      {dp.truncated ? <p className="note">Showing the first {items.length} of {dp.total} folders.</p> : null}
    </div>
  );
  return (
    <section className="disc" aria-label="Discovered Claude Code projects">
      <button type="button" className="section-title" aria-expanded={open} onClick={() => A.collapse('disc:projects')}>
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={12} /> Discovered ({items.length})
        <span className="spacer" />
        <span className="micro" title={dp.checkedAt ? 'Checked ' + dp.checkedAt : 'Not checked yet'}>{dp.checkedAt ? rel(dp.checkedAt) : ''}</span>
      </button>
      {open ? body : null}
    </section>
  );
}

const pickTree = st => ({data: st.data, collapsed: st.collapsed, selectedProject: st.selectedProject, selectedSession: st.selectedSession, selectedTerminal: st.selectedTerminal, projectPanel: st.projectPanel});
// Working status of a registered project from Claude Code discovery: its folder's sessions (active/idle) and the
// subagents still running under them. Nothing is inferred beyond the server's transcript state.
function projectWork(discovered, p) {
  const sessions = sessionsForProject(discovered, p);
  const ids = new Set(sessions.map(x => x.id));
  const want = String(p.path || '').toLowerCase();
  const running = (discoveredAgents(discovered) || []).filter(a => ids.has(a.sessionId) || (want && String(a.project || '').toLowerCase() === want))
    .map(a => normAgent(a, discovered));
  const active = sessions.filter(x => x.state === 'active').length;
  return {sessions, active, running, status: active ? 'active' : sessions.length ? 'idle' : 'none'};
}

// AxonLoop plan status of one registered project (read-only server summary, refreshed every 15 s).
function PlanRow({p, level}) {
  const [sum, setSum] = useState(null);
  useEffect(() => {
    let off = false;
    const load = () => api('axonloop/summary?projectId=' + encodeURIComponent(p.id))
      .then(v => { if (!off) setSum(v); }).catch(e => { if (!off) setSum({error: String((e && e.message) || e)}); });
    load();
    const t = setInterval(load, 15000);
    return () => { off = true; clearInterval(t); };
  }, [p.id]);
  let label = 'Plan · loading…', badge = null;
  if (sum && sum.error) label = 'Plan · unavailable'; // full message in the tooltip below
  else if (sum && sum.installed === false) label = 'Plan · not set up (run axonloop install)';
  else if (sum && sum.counts) {
    const c = sum.counts;
    label = 'Plan · ' + (c.done || 0) + ' done · ' + (c.running || 0) + ' running · ' + (c.blocked || 0) + ' blocked · ' + (c.review || 0) + ' review';
    badge = (sum.ready || 0) ? <span className="badge good" title="Tasks ready to start">{sum.ready} ready</span> : null;
  }
  return (
    <Row level={level} cls="muted-row" label={label} icon={<Icon name="history" size={11} className="muted agent-mini" />} title={'AxonLoop plan of ' + p.name + (sum && sum.error ? '\n' + sum.error : '')}
      after={badge} />
  );
}

// "claude-haiku-5-5" -> "Haiku 5.5", "opus" -> "Opus"; unknown names are shown as they are.
const modelLabel = m => {
  if (!m) return null;
  const x = /(haiku|sonnet|opus|fable)(?:-(\d+))?(?:-(\d+))?/i.exec(m);
  if (!x) return m;
  return x[1][0].toUpperCase() + x[1].slice(1).toLowerCase() + (x[2] ? ' ' + x[2] + (x[3] ? '.' + x[3] : '') : '');
};

// Running agents of one session as a tree. An agent whose launcher is not running is shown at the top level.
function agentTreeRows(running, level, rows, projectId, seen = new Set()) {
  const ids = new Set(running.map(a => a.agentId));
  const childrenOf = parent => running.filter(a => parent ? a.parentAgentId === parent : (!a.parentAgentId || !ids.has(a.parentAgentId)));
  const walk = (parent, lvl) => childrenOf(parent).forEach(a => {
    if (seen.has(a.agentId)) return;
    seen.add(a.agentId);
    const badge = modelLabel(a.model);
    rows.push(<Row key={'ra' + projectId + a.agentId} level={lvl} icon={<Icon name="agent" size={11} className="muted agent-mini" />} label={a.title}
      title={a.title + (a.agentType ? '\nType: ' + a.agentType : '') + (a.parentAgentId ? '\nLaunched by another agent (depth ' + (a.spawnDepth || '?') + ')' : '\nLaunched by the session') + '\nClick to open the read-only transcript'}
      after={<>{badge ? <span className="badge" title="Model">{badge}</span> : null}<span className="time">{rel(a.lastActivity)}</span></>}
      onActivate={() => A.openDiscoveredTranscript(a)} />);
    walk(a.agentId, lvl + 1);
  });
  walk(null, level);
}

export const ProjectTree = memo(function ProjectTree() {
  const s = useStore(pickTree), d = s.data, c = s.collapsed, rows = [];
  const sel = d.sessions.find(x => x.id === s.selectedSession);
  const selVisible = sel && !c[sel.projectId] && (!sel.archived || c['showarch:' + sel.projectId]);
  d.projects.forEach((p, pi) => {
    const ss = d.sessions.filter(x => x.projectId === p.id), live = ss.filter(x => !x.archived).sort(byRecency), arch = ss.filter(x => x.archived).sort(byRecency);
    const tt = d.terminals.filter(t => t.projectId === p.id), open = !c[p.id];
    const agents = d.agents.filter(a => a.projectId === p.id && a.status === 'running').length;
    const active = tt.filter(t => t.status === 'active').length, idle = tt.filter(t => t.status === 'idle').length;
    const badges = (
      <span className="counts">
        {agents ? <span className="badge good" title="Running agents (SDK task events)"><Icon name="agent" size={11} />{agents}</span> : null}
        {active ? <span className="badge good" title="Terminals with recent input (heuristic: input activity)"><Icon name="terminal" size={11} />{active}</span> : null}
        {idle ? <span className="badge" title="Idle terminals (heuristic: input activity)"><Icon name="idle" size={11} />{idle}</span> : null}
      </span>
    );
    rows.push(<Row key={'p' + p.id} level={1} cls={'tree-project' + (s.selectedProject === p.id ? ' current' : '')} expanded={open} toggle={() => A.collapse(p.id)}
      tab={!selVisible && (s.selectedProject ? s.selectedProject === p.id : pi === 0)} title={p.path} label={p.name}
      icon={<Icon name="project" className="accent" />} onActivate={() => { A.selectProject(p); if (p.source === 'axonloop') A.openProjectPanel(p); }} menu={e => A.projectMenu(e, p)}
      after={<>{badges}<RowActions items={[['inspector', 'Project panel', () => A.openProjectPanel(p)], ['plus', 'New chat in ' + p.name, () => A.newSession(p)], ['more', 'Project actions', e => A.projectMenu(e, p)]]} /></>} />);
    if (!open) return;
    // AxonLoop plan status for registered AxonLoop projects.
    if (p.source === 'axonloop') rows.push(<PlanRow key={'pl' + p.id} p={p} level={2} />);
    // Working status and running subagents, directly under the project.
    const work = projectWork(d.discovered, p);
    if (work.status !== 'active') rows.push(<Row key={'w' + p.id} level={2} cls="muted-row" label={work.status === 'idle' ? 'Idle' : 'No Claude Code sessions yet'}
      icon={<Dot status="idle" />} title={work.sessions.length + ' Claude Code session(s) in this folder'} after={<span className="time">{work.sessions.length} sess.</span>} />);
    // Each working main session, then its running agents as a tree: nested agents sit under the agent that launched them.
    work.sessions.filter(x => x.state === 'active').forEach(x => {
      const label = x.title || x.firstPrompt || 'Untitled session'; // discovered sessions carry title/firstPrompt, not messages
      rows.push(<Row key={'ws' + x.id} level={2} title={label + '\nWorking in Claude Code'} label={label} icon={<Dot status="active" />}
        after={<><span className="badge good">Working</span><RowActions items={[['more', 'Session actions', e => A.transcriptMenu(e, x)]]} /></>}
        onActivate={() => A.openDiscoveredTranscript(x)} menu={e => A.transcriptMenu(e, x)} />);
      agentTreeRows(work.running.filter(a => a.sessionId === x.id), 3, rows, p.id);
      // Bash commands this session ran in its folder, newest first; running until their tool call has a result.
      const bash = visibleBash(x);
      if (bash.length) {
        rows.push(<Row key={'bh' + x.id} level={3} cls="muted-row" label={'Bash · ' + bash.filter(c => c.state === 'running').length + ' running'} icon={<Icon name="terminal" size={11} className="muted" />} />);
        // c.index is the backend's position of the command in the session (needed to find its process); newest first here.
        bash.map((c, i) => [c, typeof c.index === 'number' ? c.index : i]).reverse().forEach(([c, idx]) => rows.push(<Row key={'bc' + x.id + idx} level={4} label={c.command} title={c.command + '\n' + (c.state === 'running' ? 'Running' : 'Done')}
          icon={<Icon name="terminal" size={11} className={c.state === 'running' ? 'good' : 'muted'} />}
          after={<>{c.state === 'running' ? <button type="button" className="small" title="Find and kill the process of this command (asks first)" onClick={e => { e.stopPropagation(); A.openBashKill(x, c, idx); }}>Kill</button> : null}
            <span className={'badge' + (c.state === 'running' ? ' good' : '')}>{c.state === 'running' ? 'running' : 'done'}</span></>} />));
      }
    });
    const sessionRows = x => {
      const agentsOf = d.agents.filter(a => a.sessionId === x.id), termsOf = tt.filter(t => t.sessionId === x.id), kids = agentsOf.length + termsOf.length, sOpen = kids > 0 && !c[x.id];
      rows.push(<Row key={'s' + x.id} level={2} selected={s.selectedSession === x.id} tab={selVisible && sel.id === x.id} title={chatTitle(x)} label={chatTitle(x)}
        expanded={sOpen} toggle={kids ? () => A.collapse(x.id) : null} icon={<Dot status={x.status} />} onActivate={() => A.selectSession(x)} menu={e => A.sessionMenu(e, x)}
        after={<><span className="time" title={lastActivity(x)}>{rel(lastActivity(x))}</span>
          <RowActions items={[['terminal', 'New session terminal', () => A.newTerminal(p, x)], ['more', 'Chat actions', e => A.sessionMenu(e, x)]]} /></>} />);
      if (!sOpen) return;
      agentsOf.forEach(a => rows.push(<Row key={'a' + a.id} level={3} icon={<Dot status={a.status} />} label={a.name} title={a.name}
        after={<span className="time">{a.model || ''}</span>} onActivate={() => A.openDialog({type: 'agent', agent: a})} />));
      termsOf.forEach(t => rows.push(termRow(t, 3, s.selectedTerminal)));
    };
    live.forEach(sessionRows);
    if (arch.length) {
      const k = 'showarch:' + p.id, shown = !!c[k];
      rows.push(<Row key={'ar' + p.id} level={2} cls="muted-row" expanded={shown} toggle={() => A.collapse(k)} label={'Archived (' + arch.length + ')'}
        icon={<Icon name="archive" className="muted" />} onActivate={() => A.collapse(k)} />);
      if (shown) arch.forEach(sessionRows);
    }
    const projectTerms = tt.filter(t => !t.sessionId);
    if (projectTerms.length) {
      const k = 'pt:' + p.id, tOpen = !c[k];
      rows.push(<Row key={'pt' + p.id} level={2} cls="muted-row" expanded={tOpen} toggle={() => A.collapse(k)} label="Terminals"
        icon={<Icon name="terminal" className="muted" />} onActivate={() => A.collapse(k)} after={<span className="time">{projectTerms.length}</span>} />);
      if (tOpen) projectTerms.forEach(t => rows.push(termRow(t, 3, s.selectedTerminal)));
    }
  });
  const panelProject = d.projects.find(x => x.id === s.projectPanel);
  let stats = null;
  if (panelProject) {
    const w = projectWork(d.discovered, panelProject);
    stats = {sessions: w.sessions.length, working: w.active, agents: w.running.length};
  }
  return (
    <>
      {panelProject ? <ProjectPanel stats={stats} /> : null}
      <SessionOpModal />
      <BashKillModal />
      <div className="toolbar">
        <button type="button" onClick={() => A.newProject()} title="Open a local project">+ Project</button>
        <button type="button" onClick={() => A.newSession()} title="New chat in selected project">+ Chat</button>
        <button type="button" className="icon" onClick={() => A.newTerminal()} title="New project terminal" aria-label="New project terminal"><Icon name="terminal" /></button>
      </div>
      {d.projects.length
        ? <div className="tree" role="tree" aria-label="Projects">{rows}</div>
        : <div className="empty-note">No workspace projects yet. Use + Project, or open one from Discovered below.</div>}
      <DiscoveredSection discovered={d.discovered} registered={d.projects} collapsed={c} />
    </>
  );
});
