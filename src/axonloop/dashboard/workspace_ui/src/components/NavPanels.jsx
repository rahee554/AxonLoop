// Navigation panels: Sessions (flat, recency-sorted, filterable), Directory (read-only), Processes
// (workspace terminals + OS-discovered Claude processes from discovered.processes).
import {memo} from 'react';
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {byRecency, lastActivity, rel} from '../util.js';
import {Icon, Dot, IconButton} from './Icons.jsx';
import {sessionsForProject, allSubagentsOf} from '../discovered.js';
import {chatTitle} from '../markdown.jsx';

const regFor = (projects, path) => path && projects.find(p => String(p.path || '').toLowerCase() === String(path).toLowerCase());

// Claude Code sessions discovered on disk for the selected project (including ones started from VS Code), active first.
// Expandable "N subagents" row under a discovered session: all subagents (newest first, max 100), each opens read-only.
function SubagentGroup({x, discovered, collapsed}) {
  const subs = allSubagentsOf(discovered, x);
  if (!subs.length) return null;
  const k = 'dsub:' + x.folder + ':' + x.id, open = !!collapsed[k], act = subs.filter(a => a.state === 'active').length;
  const nl = String.fromCharCode(10);
  return (
    <>
      <button type="button" className="list-row ds-subgroup" aria-expanded={open} onClick={() => A.setCollapsed(k, !open)}
        title={subs.length + ' subagent transcripts' + (x.subagents > subs.length ? ' (newest ' + subs.length + ' of ' + x.subagents + ')' : '')}>
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={12} className="muted" /><Icon name="agent" size={12} className="syntax-purple" />
        <span className="name">{subs.length} subagent{subs.length === 1 ? '' : 's'}{x.subagents > subs.length ? ' (newest of ' + x.subagents + ')' : ''}</span>
        {act ? <span className="chip chip-active">{act} active</span> : null}
      </button>
      {open ? subs.map(a => (
        <button key={a.agentId} type="button" className="list-row ds-agent" title={'Subagent: ' + a.title + nl + 'Parent session: ' + a.parentTitle + nl + 'Click to open the read-only transcript'} onClick={() => A.openDiscoveredTranscript(a)}>
          <span className={'chip chip-' + (a.state === 'active' ? 'active' : 'idle')}>{a.state}</span><span className="name">{a.title}</span>
          <span className="time">{a.lastActivity ? rel(a.lastActivity) : '—'}</span>
        </button>
      )) : null}
    </>
  );
}

function DiscoveredSessions({d, q, project, collapsed}) {
  const dp = (d.discovered && d.discovered.projects) || {status: 'pending', items: []};
  const all = sessionsForProject(d.discovered, project);
  const list = q ? all.filter(x => [x.title, x.prompt, x.project, x.projectPath, x.id, x.state].some(v => v && String(v).toLowerCase().includes(q))) : all;
  const active = all.filter(x => x.state === 'active').length;
  let body;
  if (dp.status === 'unavailable') body = <p className="note">Session discovery is not provided by this server.</p>;
  else if (dp.status === 'error') body = <p className="note danger">Discovery failed: {String(dp.error || 'unknown error')}</p>;
  else if (dp.status === 'pending' || !dp.checkedAt) body = <p className="note">Scanning ~/.claude/projects…</p>;
  else if (!all.length) body = <p className="note">No Claude Code sessions found for {project.name} in ~/.claude/projects.</p>;
  else if (!list.length) body = <p className="note">No discovered sessions match “{q}”.</p>;
  else body = (
    <div className="list" role="list" aria-label="Discovered Claude Code sessions">
      {list.map(x => {
        const reg = regFor(d.projects, x.projectPath);
        const title = x.title + (x.promptDiffers ? '\nFirst prompt: ' + x.prompt : '') + '\n' + (x.projectPath || x.folder) + '\nSession ' + x.id + ' · ' + x.state +
          (x.subagents == null ? '' : ' · ' + x.subagents + ' subagent' + (x.subagents === 1 ? '' : 's')) + (x.lastActivity ? ' · last activity ' + x.lastActivity : '');
        return (
          <div key={x.folder + '/' + x.id} role="listitem">
            <button type="button" className="list-row ds-row" title={title + '\nClick to open the read-only transcript'} onClick={() => A.openDiscoveredTranscript(x)}>
              <span className={'chip chip-' + (x.state === 'active' ? 'active' : x.state === 'idle' ? 'idle' : 'other')}>{x.state}</span>
              <span className="ds-main">
                <span className={'name' + (x.untitled ? ' muted' : '')}>{x.title}</span>
                <span className="micro ds-project"><Icon name="folder" size={11} />{x.project}{reg ? ' · open' : ''}</span>
                {x.promptDiffers ? <span className="micro ds-prompt">{x.prompt}</span> : null}
              </span>
              <span className="badge syntax-purple" title={x.subagents == null ? 'Subagent count not reported' : x.subagents + ' subagent' + (x.subagents === 1 ? '' : 's')}>
                <Icon name="agent" size={11} />{x.subagents == null ? '—' : x.subagents}</span>
              <span className="time" title={x.lastActivity || 'Last activity not reported'}>{x.lastActivity ? rel(x.lastActivity) : '—'}</span>
            </button>
            <SubagentGroup x={x} discovered={d.discovered} collapsed={collapsed} />
          </div>
        );
      })}
    </div>
  );
  return (
    <section aria-label={'Claude Code sessions for ' + project.name}>
      <div className="section-title static" data-count={all.length}><span>Claude Code sessions ({q ? list.length + ' of ' : ''}{all.length}{active ? ', ' + active + ' active' : ''})</span><span className="spacer" />
        <span className="micro" title={dp.checkedAt ? 'Checked ' + dp.checkedAt : 'Not checked yet'}>{dp.checkedAt ? rel(dp.checkedAt) : ''}</span></div>
      {body}
    </section>
  );
}

export const SessionsPanel = memo(function SessionsPanel() {
  const s = useStore(st => ({data: st.data, filter: st.filter, selectedProject: st.selectedProject, selectedSession: st.selectedSession, collapsed: st.collapsed})), d = s.data, q = s.filter.trim().toLowerCase(), p = A.project();
  if (!p) return <div className="empty-note">Select a project to see its sessions</div>;
  const own = d.sessions.filter(x => x.projectId === p.id);
  const list = own.filter(x => !q || chatTitle(x).toLowerCase().includes(q)).sort((a, b) => (a.archived === b.archived ? byRecency(a, b) : a.archived ? 1 : -1));
  return (
    <>
      <div className="toolbar"><input type="search" aria-label={'Filter sessions in ' + p.name} placeholder={'Filter ' + p.name + ' sessions'} value={s.filter} data-autofocus onChange={e => A.update({filter: e.target.value})} /></div>
      <div className="micro sessions-scope" title={p.path}><Icon name="project" size={11} /> {p.name}</div>
      <DiscoveredSessions d={d} q={q} project={p} collapsed={s.collapsed} />
      <div className="section-title static"><span>Workspace chats ({q ? list.length + ' of ' : ''}{own.length})</span></div>
      {list.length ? (
        <div className="list" role="list" aria-label="Workspace chats">
          {list.map(x => {
            const p = d.projects.find(y => y.id === x.projectId);
            return (
              <div key={x.id} role="listitem">
                <button type="button" className={'list-row' + (s.selectedSession === x.id ? ' selected' : '')} title={chatTitle(x) + (p ? ' · ' + p.name : '')}
                  onClick={() => A.selectSession(x)} onContextMenu={e => A.sessionMenu(e, x)}>
                  <Dot status={x.status} /><span className="name">{chatTitle(x)}{x.archived ? ' · archived' : ''}</span>
                  <span className="micro">{p ? p.name : ''}</span><span className="time">{rel(lastActivity(x))}</span>
                </button>
              </div>
            );
          })}
        </div>
      ) : <p className="note">{q ? 'No workspace chats match.' : 'No workspace chats yet. Start one with + Chat in Projects.'}</p>}
    </>
  );
});

export const DirectoryPanel = memo(function DirectoryPanel() {
  const s = useStore(st => ({files: st.files, relative: st.relative, filePreview: st.filePreview, selectedProject: st.selectedProject, projects: st.data.projects})), p = A.project();
  if (!p) return <div className="empty-note">No project selected</div>;
  return (
    <>
      <div className="toolbar">
        <IconButton icon="up" label="Parent directory" disabled={!s.relative && !s.filePreview} onClick={() => A.loadFiles(s.relative.split(/[\\/]/).slice(0, -1).join('/'))} />
        <IconButton icon="refresh" label="Refresh" onClick={() => A.loadFiles()} />
        <span className="micro path" title={s.relative || p.path}>{s.relative || p.name}</span>
      </div>
      {s.files.length ? (
        <div className="list" role="list" aria-label="Files (read-only)">
          {s.files.map(f => (
            <div key={f.name} role="listitem">
              <button type="button" className="list-row" title={f.name} onClick={() => A.loadFiles([s.relative, f.name].filter(Boolean).join('/'))}>
                <Icon name={f.directory ? 'folder' : 'file'} className={f.directory ? 'accent' : 'muted'} /><span className="name">{f.name}</span>
              </button>
            </div>
          ))}
        </div>
      ) : <div className="empty-note">Empty folder</div>}
    </>
  );
});

function ClaudeProcesses({dp}) {
  const items = dp.items || [];
  let body;
  if (dp.status === 'unavailable') body = <p className="note">Process discovery is not provided by this server.</p>;
  else if (dp.status === 'unsupported') body = <p className="note">{dp.reason || 'Process discovery is not supported on this platform.'}</p>;
  else if (dp.status === 'error') body = <p className="note danger">Process scan failed: {String(dp.error || 'unknown error')}</p>;
  else if (dp.status === 'pending' || !dp.checkedAt) body = <p className="note">Scanning running processes…</p>;
  else if (!items.length) body = <p className="note">No running Claude processes found.</p>;
  else body = (
    <div className="list" role="list" aria-label="Claude processes on this computer">
      {items.map(it => (
        <div key={it.pid} role="listitem" className="proc-row" title={it.commandLine || ''}>
          <Icon name="process" className="muted" />
          <span className="name">{it.name}</span>
          <span className="micro mono">pid {it.pid}</span>
          <span className="time" title={it.startTime || 'Start time unknown'}>{it.startTime ? rel(it.startTime) : '—'}</span>
          <div className="proc-cmd mono">{it.commandLine || '(command line unavailable)'}</div>
        </div>
      ))}
    </div>
  );
  return (
    <section aria-label="Claude processes">
      <div className="section-title static"><span>Claude processes (OS)</span><span className="spacer" />
        <span className="micro" title={dp.checkedAt ? 'Checked ' + dp.checkedAt : 'Not checked yet'}>{dp.checkedAt ? rel(dp.checkedAt) : ''}</span></div>
      {body}
      <p className="note">Read-only list from the OS process table; secrets in command lines are redacted by the server. CPU/RAM per process is not measured. Listing a process does not attach to it.</p>
    </section>
  );
}

export const ProcessesPanel = memo(function ProcessesPanel() {
  const s = useStore(st => ({data: st.data, selectedTerminal: st.selectedTerminal, selectedProject: st.selectedProject})), d = s.data;
  return (
    <>
      <div className="toolbar">
        <button type="button" onClick={() => A.newTerminal()} title="New terminal in selected project">+ Terminal</button>
        <span className="micro" title="Status is a heuristic until process evidence is available">Status: input heuristic</span>
      </div>
      <div className="section-title static"><span>Workspace terminals</span></div>
      {d.terminals.length ? (
        <div className="list" role="list">
          {d.terminals.map(t => {
            const p = d.projects.find(y => y.id === t.projectId);
            return (
              <div key={t.id} role="listitem">
                <button type="button" className={'list-row' + (s.selectedTerminal === t.id ? ' selected' : '')} title={(t.cwd || '') + ' · ' + t.kind}
                  onClick={() => A.selectTerminal(t)} onContextMenu={e => A.terminalMenu(e, t)}>
                  <Dot status={t.status} /><span className="name">{t.name}</span><span className="micro">{(p ? p.name : '') + ' · ' + (t.kind || '?')}</span><span className="time">{t.status}</span>
                </button>
              </div>
            );
          })}
        </div>
      ) : <p className="note">No workspace terminals.</p>}
      <ClaudeProcesses dp={(d.discovered && d.discovered.processes) || {status: 'pending', items: []}} />
    </>
  );
});
