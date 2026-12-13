// Dialog host: project / chat / terminal / rename forms, read-only details, history import, shortcuts, search.
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {SHORTCUTS} from '../util.js';
import {Modal} from './Modal.jsx';
import {Icon} from './Icons.jsx';
import {chatTitle} from '../markdown.jsx';

export function Dialogs() {
  const st = useStore(), d = st.dialog;
  if (!d) return null;
  const field = (key, label, auto) => <><label htmlFor={'f-' + key}>{label}</label><input id={'f-' + key} type="text" aria-label={label} data-autofocus={auto || undefined} value={d[key] || ''} onChange={e => A.setDialog({[key]: e.target.value})} /></>;
  const select = (key, label, values) => <><label htmlFor={'f-' + key}>{label}</label><select id={'f-' + key} aria-label={label} value={d[key]} onChange={e => A.setDialog({[key]: e.target.value})}>{values.map(x => <option key={x} value={x}>{x || 'System default'}</option>)}</select></>;
  let content, title, form = true, wide = false;
  if (d.type === 'project') { title = 'Open project'; content = <>{field('path', 'Absolute local directory', true)}{field('name', 'Name (optional)')}<p className="note">The directory is resolved on the server computer.</p></>; }
  else if (d.type === 'session') { title = 'New chat'; content = <>{field('name', 'Chat name', true)}{select('model', 'Model', ['sonnet', 'opus', 'haiku'])}{select('effort', 'Effort', ['low', 'medium', 'high'])}</>; }
  else if (d.type === 'terminal') { title = 'New terminal'; content = <>{field('name', 'Terminal name', true)}{select('shell', 'Shell', ['', 'powershell', 'cmd', 'bash', 'sh'])}{field('relative', 'Working directory (relative to project)')}</>; }
  else if (d.type === 'rename') { title = 'Rename'; content = field('name', 'Name', true); }
  else if (d.type === 'info') { title = d.project.name; form = false; wide = true; content = <><div className="muted mono">{d.project.path}</div><pre className="code-block">{JSON.stringify(d.info, null, 2)}</pre></>; }
  else if (d.type === 'agent') { title = d.agent.name; form = false; content = <pre className="code-block">{JSON.stringify(d.agent, null, 2)}</pre>; }
  else if (d.type === 'history') {
    title = 'Claude session history'; form = false; wide = true;
    content = d.items && d.items.length
      ? <div className="search-list">{d.items.map(x => <button key={x.sessionId} type="button" title={x.sessionId} onClick={() => A.importHistory(d.project.id, x)}>{x.summary || x.firstPrompt || x.sessionId}</button>)}</div>
      : <p>No sessions found</p>;
  } else if (d.type === 'shortcuts') {
    title = 'Keyboard shortcuts'; form = false;
    content = <><dl className="kv">{SHORTCUTS.map(([k, v]) => <div key={k} className="kv-row"><dt><kbd>{k}</kbd></dt><dd>{v}</dd></div>)}</dl>
      <p className="note">While a terminal has focus, only Ctrl+` and F6 are handled by the app; all other keys go to the shell.</p></>;
  } else {
    title = 'Search workspace'; form = false;
    const q = st.query.toLowerCase(), data = st.data;
    const results = [
      ...data.projects.filter(x => x.name.toLowerCase().includes(q)).map(x => ({k: 'p' + x.id, icon: 'project', label: x.name, go: () => A.selectProject(x)})),
      ...data.sessions.filter(x => chatTitle(x).toLowerCase().includes(q)).map(x => ({k: 's' + x.id, icon: 'chat', label: chatTitle(x), go: () => A.selectSession(x)})),
      ...data.terminals.filter(x => (x.name || '').toLowerCase().includes(q)).map(x => ({k: 't' + x.id, icon: 'terminal', label: x.name, go: () => A.selectTerminal(x, false)}))].slice(0, 50);
    const pick = r => { A.closeDialog(); r.go(); };
    content = <>
      <input aria-label="Search projects, chats and terminals" data-autofocus placeholder="Project, chat or terminal…" value={st.query}
        onChange={e => A.update({query: e.target.value})} onKeyDown={e => { if (e.key === 'Enter' && results[0]) { e.preventDefault(); pick(results[0]); } }} />
      <div className="search-list" role="list">{results.length ? results.map(r => <button key={r.k} type="button" role="listitem" onClick={() => pick(r)}><Icon name={r.icon} className="muted" /> {r.label}</button>) : <p className="note">No matches</p>}</div>
    </>;
  }
  return <Modal key={d.type} title={title} form={form} wide={wide} onClose={A.closeDialog} onSubmit={e => (form ? A.submitDialog(e) : e.preventDefault())}>{content}</Modal>;
}
