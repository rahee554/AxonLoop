// Chat: open-chat tabs, header, transcript (user right / assistant left), collapsed activity cards,
// approvals pinned above the composer, composer (Enter sends, Shift+Enter newline; Send becomes Stop while busy).
import {memo} from 'react';
import {useStore, useStream} from '../store.js';
import * as A from '../actions.js';
import {STATUS_WORD} from '../util.js';
import {Icon, Dot, IconButton} from './Icons.jsx';
import {ScrollBox} from './ScrollBox.jsx';
import {Markdown, chatTitle, textOf, isSystemOnly} from '../markdown.jsx';
import {useTx, selectTranscript, closeTranscript, deselectTranscript} from '../transcripts.js';
import {TranscriptView} from './TranscriptView.jsx';

const Message = memo(function Message({m, model, streaming}) {
  const event = m.role === 'user' && !streaming && isSystemOnly(textOf(m.content)); // injected notifications: activity row, not a bubble
  return (
    <div className={'message ' + m.role + (event ? ' event' : '')}>
      <div className="message-label">{m.role === 'user' ? 'You' : <><Icon name="brand" className="accent" /> Claude{model ? ' · ' + model : ''}</>}</div>
      <div className="message-content"><Markdown text={textOf(m.content)} />{streaming ? <span className="caret" aria-hidden="true">▍</span> : null}</div>
    </div>
  );
});

// The only component subscribed to streaming text: a delta re-renders this bubble, nothing else.
function StreamBubble({sessionId, model}) {
  const text = useStream(sessionId);
  return text ? <Message m={{id: 'stream', role: 'assistant', content: text}} model={model} streaming /> : null;
}

const pick = st => ({sessions: st.data.sessions, agents: st.data.agents, projects: st.data.projects, mode: st.data.mode, openChats: st.openChats, approvals: st.approvals,
  drafts: st.drafts, model: st.model, effort: st.effort, selectedProject: st.selectedProject, selectedSession: st.selectedSession});

// Tab strip: workspace chats of the selected project, then read-only transcript tabs (discovered sessions/subagents).
function ChatTabs({st, p, s, tx}) {
  const d = st, open = p ? (st.openChats || []).filter(id => d.sessions.some(x => x.id === id && x.projectId === p.id)) : [];
  if (s && !open.includes(s.id)) open.push(s.id);
  return (
    <div className="chat-tabs" role="group" aria-label="Open chats">
      {open.map(id => {
        const x = d.sessions.find(y => y.id === id); if (!x) return null;
        const t = chatTitle(x), cur = !tx.selected && s && id === s.id;
        return (
          <span key={id} className={'chat-tab' + (cur ? ' selected' : '')}>
            <button type="button" title={t} aria-current={cur ? 'page' : undefined} onClick={() => { deselectTranscript(); A.selectSession(x); }}>{t}</button>
            <button type="button" className="close" title="Close tab" aria-label={'Close ' + t} onClick={() => A.closeChat(id)}><Icon name="close" size={12} /></button>
          </span>
        );
      })}
      {tx.tabs.map(t => {
        const cur = tx.selected === t.id, label = (t.kind === 'subagent' ? 'Subagent: ' : '') + (t.title || 'Untitled session');
        const tip = label + (t.kind === 'subagent' && t.parentTitle ? '\nParent session: ' + t.parentTitle : '') + (t.project ? '\nProject: ' + t.project : '') + '\nRead-only transcript';
        return (
          <span key={'tx' + t.id} className={'chat-tab tx-tab' + (cur ? ' selected' : '')}>
            <button type="button" title={tip} aria-current={cur ? 'page' : undefined} onClick={() => selectTranscript(t.id)}>
              <Icon name={t.kind === 'subagent' ? 'agent' : 'history'} size={12} className={t.kind === 'subagent' ? 'syntax-purple' : 'syntax-blue'} />{t.title || 'Untitled session'}</button>
            <button type="button" className="close" title="Close transcript (stops live updates)" aria-label={'Close ' + label} onClick={() => closeTranscript(t.id)}><Icon name="close" size={12} /></button>
          </span>
        );
      })}
      {p ? <IconButton icon="plus" label={'New chat in ' + p.name} onClick={() => { deselectTranscript(); A.newSession(p); }} /> : null}
    </div>
  );
}

export { Message };
export const ChatPanel = memo(function ChatPanel() {
  const st = useStore(pick), d = st, p = A.project(), s = A.session(), tx = useTx();
  if (tx.selected && tx.tabs.some(t => t.id === tx.selected)) {
    return <div className="chat"><ChatTabs st={st} p={p} s={s} tx={tx} /><TranscriptView meta={tx.tabs.find(t => t.id === tx.selected)} data={tx.data[tx.selected]} /></div>;
  }
  if (!p || !s) {
    const empty = !p ? <div className="empty-note">Open a local project in the Projects panel to start a chat.</div>
      : <div className="empty-note"><button type="button" className="primary" onClick={() => A.newSession(p)} title={'New chat in ' + p.name}>New chat</button></div>;
    return tx.tabs.length ? <div className="chat"><ChatTabs st={st} p={p} s={s} tx={tx} />{empty}</div> : empty;
  }
  const busy = s.status === 'running' || s.status === 'approval', demo = d.mode !== 'live';
  const agents = d.agents.filter(a => a.sessionId === s.id), approvals = st.approvals.filter(a => a.sessionId === s.id);
  const events = s.events || [], messages = s.messages || [];
  const onKeyDown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); if (!busy) A.send(); }
  };
  return (
    <div className="chat">
      <ChatTabs st={st} p={p} s={s} tx={tx} />
      <div className="chat-head">
        <Dot status={s.status} /><strong title={chatTitle(s)}>{chatTitle(s)}</strong><span className="micro" title={p.path}>{p.name}</span>
        {demo ? <span className="pill warn" title="Simulated responses; no model is called">Demo AI</span> : null}
        {s.archived ? <span className="pill">Archived</span> : null}
        <span className="spacer" />
        <IconButton icon="terminal" label="New session terminal" onClick={() => A.newTerminal(p, s)} />
        <IconButton icon="more" label="Chat actions" aria-haspopup="menu" onClick={e => A.sessionMenu(e, s)} />
      </div>
      <ScrollBox memoKey={s.id} contentKey={messages.length + ':' + (s.error ? 1 : 0) + ':' + events.length}>
        {messages.length || busy ? null : <div className="empty-note">Start a new conversation</div>}
        {messages.map(m => <Message key={m.id} m={m} model={m.role === 'assistant' ? s.model : null} />)}
        <StreamBubble sessionId={s.id} model={s.model} />
        {agents.length ? (
          <details className="tool-card">
            <summary><Icon name="agent" /> Agents · {agents.length} <span className="micro">{agents.filter(a => a.status === 'running').length} running</span></summary>
            {agents.map(a => <div key={a.id} className="card-row"><Dot status={a.status} /><span className="name">{a.name}</span><span className="micro">{(a.model || '') + ' ' + (STATUS_WORD[a.status] || a.status || '')}</span></div>)}
          </details>
        ) : null}
        {events.length ? (
          <details className="tool-card">
            <summary><Icon name="process" /> Activity · {events.length}</summary>
            {events.slice(-20).map((e, i) => <div key={i} className="card-row"><span className="micro">{e.time ? new Date(e.time).toLocaleTimeString() : ''}</span><span className="name">{e.label}</span></div>)}
          </details>
        ) : null}
        {s.available ? <details className="tool-card"><summary><Icon name="inspector" /> SDK session info</summary><pre className="code-block">{JSON.stringify(s.available, null, 2)}</pre></details> : null}
        {s.error ? <div className="danger error-line" role="alert"><Icon name="alert" /> {s.error}</div> : null}
      </ScrollBox>
      {approvals.map(a => (
        <div className="approval" key={a.id} role="group" aria-label={'Permission request: ' + a.tool}>
          <div className="approval-title"><Icon name="alert" className="warn" /> Permission requested: <strong>{a.tool}</strong></div>
          <pre className="code-block">{JSON.stringify(a.input, null, 2)}</pre>
          <div className="actions">
            <button type="button" onClick={() => A.answerApproval(a.id, false)}>Deny</button>
            <button type="button" className="primary" title="Allow this tool call" onClick={() => A.answerApproval(a.id, true)}>Allow</button>
          </div>
        </div>
      ))}
      <div className="composer">
        <textarea aria-label="Message" data-autofocus placeholder={s.archived ? 'Archived chat' : 'Ask Claude…  (Enter to send, Shift+Enter for a new line)'} disabled={!!s.archived}
          value={st.drafts[s.id] || ''} onChange={e => A.draft(e.target.value)} onKeyDown={onKeyDown} />
        <div className="composer-bar">
          <select aria-label="Model" title="Model" value={st.model} onChange={e => A.update({model: e.target.value})}>{['sonnet', 'haiku', 'opus'].map(x => <option key={x}>{x}</option>)}</select>
          <select aria-label="Effort" title="Effort" value={st.effort} onChange={e => A.update({effort: e.target.value})}>{['low', 'medium', 'high'].map(x => <option key={x}>{x}</option>)}</select>
          <span className="micro" title="Default permission mode; tool calls may ask for approval. Bypass is not enabled.">Default permissions</span>
          <span className="spacer" />
          {busy
            ? <button type="button" className="stop" title="Interrupt the running turn" onClick={() => A.interrupt(s)}><Icon name="stop" /><span>Stop</span></button>
            : <button type="button" className="primary" title="Send (Enter)" onClick={() => A.send()}><Icon name="send" /><span>Send</span></button>}
        </div>
      </div>
    </div>
  );
});
