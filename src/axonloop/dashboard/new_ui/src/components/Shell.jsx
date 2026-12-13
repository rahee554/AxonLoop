// Page shell: header, activity bar, left rail, tabs, chat or page, terminal, inspector, footer, and the overlays.
import {useEffect, useMemo} from 'react';
import {app, useApp, save, closeDialog} from '../store.js';
import {startLive, refreshOverview, refreshSummary} from '../live.js';
import {projectsOf, allSessions} from '../model.js';
import {Icon} from './Icon.jsx';
import {Rail, openSession} from './Rail.jsx';
import {Chat} from './Chat.jsx';
import {Inspector} from './Inspector.jsx';
import {TerminalPane} from './Terminal.jsx';
import {Pages, PAGES} from './Pages.jsx';
import {Dialog, Palette, Toasts} from './Overlays.jsx';
import {fmtTokens, statusOf} from '../util.js';

const CONN = {
  connecting: ['waiting', 'Connecting…'],
  live: ['done', 'Live'],
  poll: ['waiting', 'Polling every 2 s'],
  reconnecting: ['blocked', 'Reconnecting…'],
  offline: ['failed', 'Hub unreachable']
};

function ActivityBar() {
  const view = useApp(s => s.view);
  const wide = useApp(s => s.activityWide);
  const rightOpen = useApp(s => s.rightOpen);
  const go = id => app.set({view: id});
  const toggleWide = () => { const v = !wide; save('wide', v); app.set({activityWide: v}); };
  return (
    <nav className={'activity ' + (wide ? 'wide' : '')} aria-label="Workspace and project pages">
      <button className="activity-item nav-toggle" onClick={toggleWide} aria-expanded={wide}
        aria-label={wide ? 'Collapse menu' : 'Expand menu'} title={wide ? 'Collapse menu' : 'Expand menu'}>
        <Icon name={wide ? 'collapse' : 'menu'} /><span className="nav-name">{wide ? 'Collapse menu' : ''}</span>
      </button>
      <div className="activity-scroll">
        <button className={'activity-item ' + (view === 'chat' ? 'active' : '')} onClick={() => go('chat')} aria-current={view === 'chat' ? 'page' : undefined} title="Chat">
          <Icon name="chat" /><span className="nav-name">Chat</span>
        </button>
        <div className="activity-divider" />
        {PAGES.map(([id, label, icon]) => (
          <button key={id} className={'activity-item ' + (view === id ? 'active' : '')} onClick={() => go(id)}
            aria-current={view === id ? 'page' : undefined} title={label}>
            <Icon name={icon} /><span className="nav-name">{label}</span>
          </button>
        ))}
      </div>
      <div className="activity-footer">
        <button className={'activity-item ' + (view === 'settings' ? 'active' : '')} onClick={() => go('settings')} title="Settings">
          <Icon name="settings" /><span className="nav-name">Settings</span>
        </button>
        <button className={'activity-item ' + (rightOpen ? 'dock-open' : '')} onClick={() => { save('right', !rightOpen); app.set({rightOpen: !rightOpen}); }}
          title="Toggle inspector" aria-pressed={rightOpen}>
          <Icon name="panel" /><span className="nav-name">Inspector</span>
        </button>
      </div>
    </nav>
  );
}

function Tabs({session, sessions, page}) {
  const tabs = useApp(s => s.tabs);
  const selected = useApp(s => s.selected);
  const view = useApp(s => s.view);
  const close = id => {
    const next = tabs.filter(t => t !== id);
    save('tabs', next);
    const nextSel = selected === id ? (next[next.length - 1] || null) : selected;
    app.set({tabs: next, selected: nextSel, view: nextSel === null && view === 'chat' ? 'chat' : view});
  };
  return (
    <div className="tabs" role="tablist">
      {tabs.map(id => {
        const s = sessions.find(x => x.transcriptId === id);
        const label = s ? s.title : 'Session ' + id.slice(0, 8);
        const active = view === 'chat' && selected === id;
        return (
          <div key={id} className={'tab ' + (active ? 'active' : '')} role="tab" aria-selected={active}>
            <button onClick={() => s && openSession(s)} className="tabbtn" title={label}>
              <i className={'dot ' + (s ? statusOf(s.state) : 'waiting')} /><span className="ellipsis">{label}</span>
            </button>
            <button className="close" aria-label={'Close ' + label} onClick={() => close(id)}>×</button>
          </div>
        );
      })}
      {view !== 'chat' ? <div className="tab active" role="tab" aria-selected="true"><Icon name="file" /> {page}</div> : null}
      {!tabs.length && view === 'chat' ? <div className="tab muted">No open session. Pick one in the left rail.</div> : null}
    </div>
  );
}

export function App() {
  const state = useApp(s => s.state);
  const conn = useApp(s => s.conn);
  const connNote = useApp(s => s.connNote);
  const usage = useApp(s => s.usage);
  const view = useApp(s => s.view);
  const selected = useApp(s => s.selected);
  const projectId = useApp(s => s.projectId);
  const leftOpen = useApp(s => s.leftOpen);
  const rightOpen = useApp(s => s.rightOpen);
  const bottomOpen = useApp(s => s.bottomOpen);
  const activityWide = useApp(s => s.activityWide);
  const theme = useApp(s => s.theme);
  const sendMode = useApp(s => s.sendMode);
  const summaries = useApp(s => s.summaries);
  const palette = useApp(s => s.palette);

  useEffect(() => startLive(), []);
  useEffect(() => { document.body.classList.toggle('light', theme === 'light'); }, [theme]);
  useEffect(() => { save('sendMode', sendMode); }, [sendMode]);

  const projects = projectsOf(state);
  const sessions = useMemo(() => allSessions(state), [state]);
  const session = sessions.find(s => s.transcriptId === selected) || null;
  const project = projects.find(p => p.id === projectId) || projects[0] || null;
  const runningCount = sessions.filter(s => statusOf(s.state) === 'running').length;
  const bashRunning = sessions.reduce((n, s) => n + (s.bash || []).filter(b => b.state === 'running').length, 0);

  // Ensure the project is selected once the workspace state arrives; refresh its overview and plan on change.
  useEffect(() => {
    if (!projectId && project) app.set({projectId: project.id});
  }, [projectId, project && project.id]);
  useEffect(() => { if (project) { refreshOverview(project.id); refreshSummary(project.id); } }, [project && project.id]);

  // Ctrl+K opens the palette from anywhere.
  useEffect(() => {
    const k = e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); app.set({palette: !app.get().palette}); } };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, []);

  const paletteItems = useMemo(() => [
    ...sessions.slice(0, 200).map(s => ({id: 's:' + s.transcriptId, label: s.title, sub: s.folderLabel + ' · session', icon: 'chat', run: () => openSession(s)})),
    ...projects.map(p => ({id: 'p:' + p.id, label: p.name, sub: 'Project', icon: 'folder', run: () => app.set({projectId: p.id, view: 'overview'})})),
    ...PAGES.map(([id, label, icon]) => ({id: 'v:' + id, label, sub: 'Page', icon, run: () => app.set({view: id})})),
    {id: 'v:chat', label: 'Chat', sub: 'Page', icon: 'chat', run: () => app.set({view: 'chat'})}
  ], [sessions, projects]);

  const [cls, label] = CONN[conn] || CONN.connecting;
  const cols = `${activityWide ? 174 : 44}px ${leftOpen ? 238 : 0}px minmax(0,1fr) ${rightOpen ? 324 : 0}px`;
  const pageName = (PAGES.find(([id]) => id === view) || [view, view])[1];
  const usageTitle = usage && usage.note ? usage.note : 'Estimated from local transcript token counts. Plan limits are not visible to local tools.';

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><Icon name="logo" size={16} className="brandmark" /> AxonLoop <span className="muted brandsub">Workspace</span></div>
        <div className="sep" />
        <span className="pill" title={usageTitle}>
          <span className="dot waiting" /> Usage <b>5h {usage ? fmtTokens(usage.fiveHour) : '—'}</b>
          <span className="muted"> · 24h {usage ? fmtTokens(usage.day) : '—'} (estimate)</span>
        </span>
        <span className="pill muted" title="Plan and weekly limits are not exposed to local tools">Plan limits: not available</span>
        <button className="search" onClick={() => app.set({palette: true})}><Icon name="search" /> Find <kbd>Ctrl K</kbd></button>
        <div className="grow" />
        <span className={'status ' + cls} title={connNote}><i className={'dot ' + cls} /> {label}</span>
        <button className="iconbtn" aria-label="Toggle sidebar" title="Toggle sidebar"
          onClick={() => { save('left', !leftOpen); app.set({leftOpen: !leftOpen}); }}><Icon name="layout" /></button>
        <button className="iconbtn" aria-label="Toggle terminal" title="Toggle terminal"
          onClick={() => { save('bottom', !bottomOpen); app.set({bottomOpen: !bottomOpen}); }}><Icon name="terminal" /></button>
        <button className="iconbtn" aria-label="Toggle inspector" title="Toggle inspector"
          onClick={() => { save('right', !rightOpen); app.set({rightOpen: !rightOpen}); }}><Icon name="panel" /></button>
        <button className="iconbtn" aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'} title="Switch theme"
          onClick={() => { const t = theme === 'dark' ? 'light' : 'dark'; save('theme', t); app.set({theme: t}); }}><Icon name="shield" /></button>
      </header>

      <main className="body" style={{gridTemplateColumns: cols}}>
        <ActivityBar />
        <aside className="rail" hidden={!leftOpen} aria-label="Sessions and projects">
          {leftOpen ? <Rail /> : null}
        </aside>
        <section className="workspace">
          <Tabs session={session} sessions={sessions} page={pageName} />
          {view === 'chat' ? (
            session ? (
              <Chat id={selected} session={session} title={session.title} projectName={session.folderLabel} />
            ) : selected ? (
              <Chat id={selected} session={null} title={'Session ' + selected.slice(0, 8)} projectName="" />
            ) : (
              <div className="empty fill">
                <Icon name="chat" size={22} />
                <div>Pick a session in the left rail, or press Ctrl+K.</div>
                <div className="tiny muted">Sessions are created in Claude Code; they appear here as they run.</div>
              </div>
            )
          ) : (
            <Pages view={view} project={project} state={state} summaries={summaries} />
          )}
          {bottomOpen ? <TerminalPane session={session} /> : null}
        </section>
        <aside className="inspector" hidden={!rightOpen} aria-label="Inspector">
          {rightOpen ? <Inspector session={session} project={project} /> : null}
        </aside>
      </main>

      <footer className="bottom">
        <span className={'status ' + cls}><i className={'dot ' + cls} /> {label}</span>
        <span>{projects.length} project{projects.length === 1 ? '' : 's'}</span>
        <span>{runningCount} running session{runningCount === 1 ? '' : 's'}</span>
        <span>{bashRunning} Bash running</span>
        <div className="grow" />
        <span className="muted">Plan limits: not available</span>
        <span className="muted">UTF-8</span>
        <span className="muted">AxonLoop Workspace · /hub/new</span>
      </footer>

      <Dialog />
      <Palette items={paletteItems} onPick={item => item.run()} />
      <Toasts />
    </div>
  );
}
