// Application shell: header, rail, docking workspace, status bar, menu, dialogs, toast.
import {useEffect} from 'react';
import {useStore} from './store.js';
import * as A from './actions.js';
import {P, PANEL_IDS, PRESETS, mb} from './util.js';
import {computeView, zoneOf} from './layout/view.js';
import {findPanel} from './layout/model.js';
import {allDiscoveredSessions, discoveredAgents} from './discovered.js';
import {useWorkspaceSocket} from './hooks/useWorkspaceSocket.js';
import {Icon, Dot, IconButton} from './components/Icons.jsx';
import {ThemeToggle} from './components/ThemeToggle.jsx';
import {UsagePill} from './components/UsagePill.jsx';
import {Workspace} from './components/Zones.jsx';
import {Menu} from './components/Menu.jsx';
import {Dialogs} from './components/Dialogs.jsx';
import {FilePreview} from './components/FilePreview.jsx';

const CONN = {connected: ['good', 'running', 'Connected'], reconnecting: ['warn', 'interrupted', 'Reconnecting…'], offline: ['danger', 'failed', 'Offline'], connecting: ['muted', 'unknown', 'Connecting…']};

function Header({st}) {
  const d = st.data, l = st.layout, conn = CONN[st.connection] || CONN.connecting, live = d.mode === 'live';
  return (
    <header className="top">
      <div className="brand"><Icon name="brand" size={16} className="accent" /> Claude Workspace</div>
      <span className={'pill ' + (live ? 'good' : 'warn')} title={live ? 'Reads Claude Code sessions from ~/.claude; no Agent SDK' : 'Simulated model; no Claude calls are made'}>{live ? 'Claude Code' : 'Demo AI'}</span>
      {live ? <UsagePill /> : null}
      <button type="button" className="search" aria-label="Search workspace (Ctrl+K)" title="Search workspace (Ctrl+K)" onClick={A.openSearch}>
        <Icon name="search" /><span className="search-text">Search workspace</span><kbd className="search-text">Ctrl K</kbd>
      </button>
      <span className="spacer" />
      <select aria-label="Workspace layout" title="Layout preset" value={l.preset} onChange={e => A.applyPreset(e.target.value)}>
        {Object.keys(PRESETS).map(k => <option key={k} value={k}>{PRESETS[k].label}</option>)}
        {l.preset === 'custom' || l.saved ? <option value="custom">Custom</option> : null}
      </select>
      <ThemeToggle />
      <button type="button" className="header-btn" title="Settings (theme, accent, density)" aria-label="Settings" onClick={e => A.reveal('settings', {invoker: e.currentTarget, focus: true})}><Icon name="settings" size={16} /><span className="theme-text">Settings</span></button>
      <span className={'conn ' + conn[0]} role="status" title={st.transport ? 'Realtime transport: ' + (st.transport === 'ws' ? 'WebSocket' : 'SSE fallback') : ''}><Dot status={conn[1]} /> {conn[2]}</span>
    </header>
  );
}

function Rail({st, v}) {
  return (
    <nav className="rail" aria-label="Panels">
      {PANEL_IDS.filter(id => id !== 'settings').map(id => {
        const z = zoneOf(v, id), on = !!findPanel(st.layout, id), open = on && z && v.shown[z];
        return <button key={id} type="button" className={(on ? 'on' : '') + (open ? ' open' : '')} title={P[id][1]} aria-label={P[id][1]} aria-pressed={on} onClick={e => A.railToggle(id, e)}><Icon name={P[id][0]} size={17} strokeWidth={1.5} /></button>;
      })}
      <span className="spacer" />
      <button type="button" className={findPanel(st.layout, 'settings') ? 'on' : ''} title="Settings" aria-label="Settings" aria-pressed={!!findPanel(st.layout, 'settings')} onClick={e => A.railToggle('settings', e)}><Icon name="settings" size={17} strokeWidth={1.5} /></button>
      <IconButton icon="keyboard" label="Keyboard shortcuts" onClick={() => A.openDialog({type: 'shortcuts'})} />
      <IconButton icon="reset" label="Reset layout to Classic" onClick={() => A.applyPreset('classic')} />
    </nav>
  );
}

function StatusBar({st}) {
  const d = st.data, conn = CONN[st.connection] || CONN.connecting;
  const openTerms = d.terminals.filter(t => t.status !== 'closed').length;
  // Agents running = subagents discovery reports as active (discovered.agents) + workspace chats whose turn is running.
  const discAgents = discoveredAgents(d.discovered), runningChats = d.sessions.filter(x => x.status === 'running').length;
  const agentsRunning = (discAgents ? discAgents.length : 0) + runningChats;
  const agentsTitle = (discAgents ? discAgents.length + ' active subagent(s) from Claude Code transcripts' : 'Subagent discovery not provided by this server') + ' + ' + runningChats + ' running workspace chat(s)';
  const activeSessions = allDiscoveredSessions(d.discovered).filter(x => x.state === 'active').length;
  const procs = d.discovered && d.discovered.processes;
  return (
    <footer className="status">
      <span className={conn[0]}>{conn[2]}{st.transport ? ' · ' + (st.transport === 'ws' ? 'WebSocket' : st.transport === 'poll' ? 'polling 2 s' : 'SSE') : ''}</span>
      <span>{d.projects.length} projects</span><span>{d.sessions.length} chats</span>
      <span title="Claude Code sessions with recent transcript activity (discovery)" data-stat="sessions">{activeSessions} active session{activeSessions === 1 ? "" : "s"}</span>
      <button type="button" className="status-btn" title={agentsTitle + '. Click to list and open them.'} data-stat="agents" aria-haspopup="menu" onClick={e => A.agentsMenu(e)}>{agentsRunning} agent{agentsRunning === 1 ? "" : "s"} running</button><span>{openTerms} terminals open</span>
      {procs && procs.status === 'ok' ? <span title="claude processes in the OS process table (read-only; one process can host a session and its subagents)" data-stat="processes">{procs.items.length} Claude processes (OS)</span> : null}
      <span className="spacer" />
      <span title={d.capabilities.pty ? 'node-pty installed' : 'node-pty not installed; terminals use pipes without a TTY'}>{d.capabilities.pty ? 'PTY' : 'Pipe fallback'}</span>
      <span>{d.capabilities.sdk ? 'SDK installed' : 'SDK unavailable'}</span>
      <span title="Resident memory of the local server process only">Server RAM {d.resources && d.resources.serverRss != null ? mb(d.resources.serverRss) : '—'}</span>
    </footer>
  );
}

export function App() {
  useWorkspaceSocket();
  const st = useStore(), v = computeView(st);
  useEffect(() => {
    let raf = 0;
    const resize = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; A.onResize(); }); };
    const dragEnd = () => A.endDrag();
    window.addEventListener('keydown', A.onGlobalKey, true); // capture: before xterm and inputs
    window.addEventListener('resize', resize);
    document.addEventListener('dragend', dragEnd);
    const timer = setInterval(() => { if (A.panelShown('resources')) A.refreshResources(); }, 10000);
    return () => { window.removeEventListener('keydown', A.onGlobalKey, true); window.removeEventListener('resize', resize); document.removeEventListener('dragend', dragEnd); clearInterval(timer); cancelAnimationFrame(raf); };
  }, []);
  return (
    <div className={'app mode-' + v.mode + (st.drag ? ' dragging' : '')} onDragOver={A.clearDragTargetIfUnhandled} onClick={() => { if (st.menu) A.closeMenu(false); }}>
      <Header st={st} />
      <div className="main"><Rail st={st} v={v} /><Workspace /></div>
      <StatusBar st={st} />
      {st.menu ? <Menu label={st.menu.label} items={st.menu.items} x={st.menu.x} y={st.menu.y} onClose={A.closeMenu} /> : null}
      <Dialogs />
      <FilePreview />
      <div className="toast-region" role="status" aria-live="polite">{st.toast ? <div className="toast">{st.toast}</div> : null}</div>
    </div>
  );
}
