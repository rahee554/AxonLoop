// Left rail: running sessions, projects (plan counts, sessions, their agents and Bash commands), other folders.
// Finished Bash commands leave the rail 60 seconds after this page first sees them finish; running ones always stay.
import {useEffect, useMemo, useState} from 'react';
import {app, useApp, toast, logAction} from '../store.js';
import {ensureLoaded} from '../transcripts.js';
import {projectsOf, allSessions, sessionsForProject, unmatchedSessions, liveAgents, agentTree, recentSubagents, planCounts, bashRows} from '../model.js';
import {Icon, StatusBadge} from './Icon.jsx';
import {SessionMenu, askRename, askTrash, askKill} from './Overlays.jsx';
import {statusOf, statusLabel, ago, MODEL_CLASS} from '../util.js';

const BASH_DONE_MS = 60000;
const bashSeen = new Map(); // "<transcript>:<index>" -> first time this page saw it finished

// Shared by the rail and the terminal pane: opens a session in the workspace (chat tab).
export function openSession(session) {
  if (!session || !session.transcriptId) return;
  const id = session.transcriptId;
  app.set(s => {
    const tabs = s.tabs.includes(id) ? s.tabs : [...s.tabs, id].slice(-10);
    return {selected: id, view: 'chat', tabs, projectId: projectIdFor(s.state, session) || s.projectId};
  });
  ensureLoaded(id);
}
export function projectIdFor(state, session) {
  const p = projectsOf(state).find(x => x.path && session.projectPath && x.path.toLowerCase().replace(/\\/g, '/') === session.projectPath.toLowerCase().replace(/\\/g, '/'));
  return p ? p.id : null;
}

function visibleBash(session) {
  const now = Date.now();
  return bashRows(session).filter(row => {
    if (row.state === 'running') return true;
    const key = session.transcriptId + ':' + row.index;
    if (!bashSeen.has(key)) bashSeen.set(key, now);
    return now - bashSeen.get(key) < BASH_DONE_MS;
  });
}

function AgentRows({nodes, depth, onFocus, focused}) {
  return nodes.map(n => (
    <div key={n.key}>
      <button className={'railrow agentrow ' + (focused === n.key ? 'selected' : '')} style={{paddingLeft: 10 + depth * 14}}
        onClick={() => onFocus(n.key)} title={(n.agentType ? n.agentType + ' · ' : '') + n.title}>
        <Icon name="agents" size={11} className="muted" />
        <span className="ellipsis grow">{n.title}</span>
        {n.model ? <span className={'model ' + MODEL_CLASS(n.model)}>{n.model}</span> : null}
        <StatusBadge status={statusOf(n.state)} label={statusLabel(n.state)} />
      </button>
      {n.children && n.children.length ? <AgentRows nodes={n.children} depth={depth + 1} onFocus={onFocus} focused={focused} /> : null}
    </div>
  ));
}

function SessionRow({session, state, onMenu, nowTick}) {
  const selected = useApp(s => s.selected === session.transcriptId && s.view === 'chat');
  const focused = useApp(s => s.agentFocus);
  const [showOld, setShowOld] = useState(false);
  const agents = liveAgents(state, session.sessionId);
  const live = agents.filter(a => a.state !== 'done');
  const liveIds = new Set(agents.map(a => a.agentId).filter(Boolean));
  const older = recentSubagents(session, liveIds);
  const bash = visibleBash(session);
  const running = bash.filter(b => b.state === 'running').length;
  const kind = statusOf(session.state);
  return (
    <div className="sessrow">
      <div className={'railrow ' + (selected ? 'selected' : '')} onContextMenu={e => { e.preventDefault(); onMenu(e, session); }}>
        <button className="railmain" onClick={() => openSession(session)} title={session.title + (session.prompt && session.prompt !== session.title ? '\n' + session.prompt : '')}>
          <i className={'dot ' + kind} />
          <span className="text"><span className="ellipsis block">{session.title}</span></span>
          <span className="tiny muted">{kind === 'running' ? 'working' : ago(session.lastActivity)}</span>
        </button>
        <button className="iconbtn" title="Session actions" aria-label="Session actions" onClick={e => onMenu(e, session)}><Icon name="more" size={12} /></button>
      </div>
      {live.length ? <div className="indent"><AgentRows nodes={agentTree(live)} depth={0} focused={focused} onFocus={key => app.set({agentFocus: key, inspector: 'Agents', rightOpen: true})} /></div> : null}
      {older.length ? (
        <div className="indent">
          <button className="railrow muted tiny" onClick={() => setShowOld(o => !o)}>
            <Icon name={showOld ? 'down' : 'chev'} size={10} /> {older.length} earlier agent{older.length === 1 ? '' : 's'}
          </button>
          {showOld ? older.map(a => (
            <div key={a.key} className="railrow agentrow muted" style={{paddingLeft: 24}} title={a.agentType || ''}>
              <span className="ellipsis grow">{a.title}</span>
              {a.model ? <span className={'model ' + MODEL_CLASS(a.model)}>{a.model}</span> : null}
              <StatusBadge status="done" label="done" />
            </div>
          )) : null}
        </div>
      ) : null}
      {bash.length ? (
        <div className="indent">
          <div className="tiny muted" style={{padding: '2px 8px'}}><Icon name="terminal" size={10} /> Bash · {running} running</div>
          {bash.map(row => (
            <div key={row.index} className="railrow bashrow" title={row.command}>
              <i className={'dot ' + row.state} />
              <span className="mono ellipsis grow">{row.command}</span>
              {row.state === 'running' ? <button className="btn small" onClick={() => askKill(session, row)}>Kill</button> : <span className="tiny muted">done</span>}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function Rail() {
  const state = useApp(s => s.state);
  const summaries = useApp(s => s.summaries);
  const projectId = useApp(s => s.projectId);
  const [open, setOpen] = useState({});
  const [menu, setMenu] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick(n => n + 1), 5000); return () => clearInterval(t); }, []);

  const projects = projectsOf(state);
  const everything = useMemo(() => allSessions(state), [state]);
  const running = everything.filter(s => statusOf(s.state) === 'running');
  const others = useMemo(() => unmatchedSessions(state), [state]);
  const isOpen = id => (id in open ? open[id] : true);

  const menuFor = (e, session) => {
    e.stopPropagation();
    const r = e.currentTarget.getBoundingClientRect ? e.currentTarget.getBoundingClientRect() : {left: e.clientX, bottom: e.clientY};
    const x = e.type === 'contextmenu' ? e.clientX : r.left, y = e.type === 'contextmenu' ? e.clientY : r.bottom;
    setMenu({x, y, session});
  };
  const menuItems = session => [
    {label: 'Open chat', run: () => openSession(session)},
    {label: 'Rename…', run: () => askRename(session)},
    {label: 'Copy session id', run: () => navigator.clipboard && navigator.clipboard.writeText(session.sessionId).then(() => toast('Copied'), () => toast('Clipboard unavailable', 'error'))},
    {label: 'Move to trash…', danger: true, run: () => askTrash(session)}
  ];

  return (
    <div className="railinner" data-tick={tick}>
      <div className="panehead">SESSIONS<span className="grow" /></div>
      <div className="section">
        <div className="sectionlabel"><i className="dot running" /> Running now <span className="count">{running.length}</span></div>
        {running.length ? running.map(s => (
          <button key={s.transcriptId} className="railrow" onClick={() => openSession(s)}>
            <i className="dot running" /><span className="ellipsis grow">{s.title}</span><span className="tiny muted">{s.folderLabel}</span>
          </button>
        )) : <div className="empty tiny">No Claude Code session is running right now.</div>}
      </div>

      <div className="section">
        <div className="sectionlabel">Projects <span className="count">{projects.length}</span></div>
        {projects.map(p => {
          const sessions = sessionsForProject(state, p);
          const pc = planCounts(summaries[p.id]);
          const expanded = isOpen(p.id);
          return (
            <div key={p.id}>
              <button className={'projectname ' + (projectId === p.id ? 'selected' : '')} aria-expanded={expanded}
                onClick={() => { setOpen(o => ({...o, [p.id]: !expanded})); app.set({projectId: p.id}); }}>
                <Icon name={expanded ? 'down' : 'chev'} /><Icon name="folder" /><span className="ellipsis grow">{p.name}</span>
                <span className="tiny muted">{sessions.length}</span>
              </button>
              <div className="statsline">
                {pc ? (
                  <><span className="done">{pc.done} done</span><span className="running">{pc.running} running</span>
                    <span className="blocked">{pc.blocked} blocked</span><span>{pc.ready} ready</span></>
                ) : <span className="muted">{summaries[p.id] && summaries[p.id].error ? 'Plan unavailable' : p.source === 'axonloop' ? 'Plan loading…' : 'No AxonLoop plan'}</span>}
              </div>
              {expanded ? (
                <div className="indent">
                  {sessions.length ? sessions.map(s => (
                    <SessionRow key={s.transcriptId || s.sessionId} session={s} state={state} onMenu={menuFor} nowTick={tick} />
                  )) : <div className="empty tiny">No Claude Code sessions in this folder yet. Start one in Claude Code.</div>}
                </div>
              ) : null}
            </div>
          );
        })}
        {!projects.length ? <div className="empty tiny">No projects yet. Open a folder from the Projects page.</div> : null}
      </div>

      {others.length ? (
        <div className="section">
          <div className="sectionlabel">Other folders <span className="count">{others.length}</span></div>
          {others.slice(0, 30).map(s => (
            <div key={s.transcriptId || s.sessionId} className="sessrow">
              <div className="railrow" onContextMenu={e => { e.preventDefault(); menuFor(e, s); }}>
                <button className="railmain" onClick={() => openSession(s)} title={s.projectPath || s.folder}>
                  <i className={'dot ' + statusOf(s.state)} /><span className="text"><span className="ellipsis block">{s.title}</span>
                  <span className="tiny muted ellipsis block">{s.folderLabel}</span></span>
                </button>
                <button className="iconbtn" aria-label="Session actions" onClick={e => menuFor(e, s)}><Icon name="more" size={12} /></button>
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {menu ? <SessionMenu x={menu.x} y={menu.y} items={menuItems(menu.session)} onClose={() => setMenu(null)} /> : null}
    </div>
  );
}
