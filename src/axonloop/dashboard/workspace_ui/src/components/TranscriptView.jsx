// Read-only view of a discovered Claude Code transcript (main session or subagent): header with kind, parent
// session and project, the loaded tail (with "Load earlier"), live appends over the WebSocket, and explicit
// loading / not-found / error states. Messages use the shared Markdown + system-card renderer. Main sessions get a
// composer that resumes them through the server; subagent transcripts stay read-only.
import {memo, useState} from 'react';
import {useStore, store} from '../store.js';
import {api} from '../api.js';
import {Icon} from './Icons.jsx';
import {ScrollBox} from './ScrollBox.jsx';
import {Markdown} from '../markdown.jsx';
import {loadTail, loadEarlier, liveAvailable} from '../transcripts.js';
import {rel} from '../util.js';

const TxMessage = memo(function TxMessage({m}) {
  if (m.tool) { // tool call (one line) or tool result (collapsed)
    if (m.tool.kind === 'use' && (m.tool.name === 'Agent' || m.tool.name === 'Task')) return (
      <div className="tx-agent-card"><Icon name="agent" size={13} className="syntax-purple" />
        <span className="tx-agent-title">Agent launched</span>
        <div className="micro tx-agent-body">{m.text || '(no description)'}</div></div>
    );
    if (m.tool.kind === 'use' && m.tool.name === 'Bash') return (
      <details className="tx-tool-block tx-bash-block"><summary className="tx-tool"><Icon name="terminal" size={12} className="syntax-blue" /><span className="tx-tool-name">Bash</span>
        <span className="micro">Show command</span></summary>
        <pre className="tx-bash mono"><span className="tx-prompt">$ </span>{m.text}</pre></details>
    );
    if (m.tool.kind === 'use') return (
      <div className="tx-tool-block">
        <div className="tx-tool"><Icon name="process" size={12} className="syntax-blue" /><span className="tx-tool-name">{m.tool.name || 'tool'}</span>
          <span className="mono tx-tool-arg" title={m.text}>{m.text}</span></div>
        {m.diff ? <pre className="tx-diff mono">{m.diff.map((l, i) => <div key={i} className={'tx-diff-line ' + (l.op === '+' ? 'add' : l.op === '-' ? 'del' : 'ctx')}><span className="tx-diff-op">{l.op}</span>{l.text}</div>)}</pre> : null}
      </div>
    );
    return (
      <details className={'tx-tool tx-result' + (m.tool.error ? ' danger' : '')}>
        <summary><Icon name={m.tool.error ? 'alert' : 'check'} size={12} className={m.tool.error ? 'danger' : 'muted'} /> {m.tool.error ? 'Tool error' : 'Tool result'}
          <span className="mono tx-tool-arg">{(m.text || '').split(/\r?\n/)[0].slice(0, 140)}</span></summary>
        <pre className="sys-pre">{m.text || '(empty)'}</pre>
      </details>
    );
  }
  if (m.thinking) return (
    <details className="tx-tool tx-thinking"><summary><Icon name="process" size={12} className="muted" /> Thinking</summary>
      <div className="message-content tx-thinking-body"><Markdown text={m.text} /></div></details>
  );
  const role = m.role === 'user' ? 'user' : m.role === 'assistant' ? 'assistant' : 'system';
  const who = role === 'user' ? 'You' : role === 'assistant' ? <><Icon name="brand" className="accent" /> Claude</> : <><Icon name="info" className="muted" /> {m.role}</>;
  return (
    <div className={'message ' + role}>
      <div className="message-label">{who}{m.model && role === 'assistant' ? <span className="micro mono" title="Model">{m.model}</span> : null}{m.time ? <span className="micro" title={m.time}>{rel(m.time)}</span> : null}</div>
      <div className="message-content"><Markdown text={m.text} /></div>
    </div>
  );
});

// Sends a message to a main session: the server runs `claude -p --resume` in the session's folder and Claude Code
// writes the reply into the same transcript, which the live tail then shows.
// What to do with a message while the session is active in Claude Code: 'queue' waits until it is idle, 'now' sends at once.
const SEND_MODE_KEY = 'cw-send-mode';
const getSendMode = () => { try { return localStorage.getItem(SEND_MODE_KEY) === 'now' ? 'now' : 'queue'; } catch { return 'queue'; } };
function SendModeBar({mode, setMode, pending}) {
  const pick = m => { setMode(m); try { localStorage.setItem(SEND_MODE_KEY, m); } catch { /* private mode */ } };
  return (
    <div className="send-mode" role="radiogroup" aria-label="When this session is active in Claude Code">
      <span className="micro">While active in Claude Code:</span>
      <label className={'pill-radio' + (mode === 'queue' ? ' on' : '')}><input type="radio" name="sendmode" checked={mode === 'queue'} onChange={() => pick('queue')} /> Queue until idle</label>
      <label className={'pill-radio' + (mode === 'now' ? ' on' : '')}><input type="radio" name="sendmode" checked={mode === 'now'} onChange={() => pick('now')} /> Send now</label>
      {mode === 'now' ? <span className="micro warn">May mix with what you type in Claude Code.</span> : null}
      {pending ? <span className="badge" title="Messages waiting for the session to go idle">{pending} queued</span> : null}
    </div>
  );
}

function Composer({id, mode}) {
  const [text, setText] = useState(''), [busy, setBusy] = useState(false), [note, setNote] = useState(null);
  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setBusy(true); setNote(null);
    // Show the message in the chat at once; it is removed when the same text shows up in the transcript.
    const entry = {text: t, at: new Date().toISOString(), status: 'sending'};
    const addOutbox = status => { const ob = store.get().outbox || {}; store.set({outbox: {...ob, [id]: [...(ob[id] || []).filter(x => x.at !== entry.at), {...entry, status}]}}); };
    addOutbox('sending');
    try {
      const r = await api('transcript/send', {id, text: t, mode});
      setText('');
      if (r && r.queued) { addOutbox('queued'); setNote({ok: true, msg: 'Queued (' + r.queued + ' waiting). It is sent when the session goes idle.'}); }
      else setNote({ok: true, msg: 'Sent. Claude is replying; the answer streams in as Claude Code writes it.'});
    } catch (e) {
      const ob = store.get().outbox || {};
      store.set({outbox: {...ob, [id]: (ob[id] || []).filter(x => x.text !== t || x.at !== entry.at)}});
      setNote({ok: false, msg: String(e.message || e)});
    } finally { setBusy(false); }
  };
  return (
    <div className="composer tx-composer">
      <textarea aria-label="Message" value={text} disabled={busy} placeholder="Message this session (Enter to send, Shift+Enter for a new line)"
        onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
      <div className="composer-bar">
        <span className={'micro ' + (note && !note.ok ? 'danger' : 'muted')} role={note && !note.ok ? 'alert' : undefined}>{note ? note.msg : 'Runs in the session folder; only when the session is idle.'}</span>
        <span className="spacer" />
        <button type="button" className="primary" disabled={busy || !text.trim()} onClick={send}><Icon name="send" /><span>{busy ? 'Sending…' : 'Send'}</span></button>
      </div>
    </div>
  );
}

export function TranscriptView({meta, data}) {
  const transport = useStore(st => st.transport), d = data || {status: 'loading', messages: []};
  const streaming = useStore(st => (st.streams || {})[meta.id]);
  const [mode, setMode] = useState(getSendMode);
  const pending = useStore(st => (st.queues || {})[meta.id] || 0);
  const outboxAll = useStore(st => (st.outbox || {})[meta.id]);
  const streamErr = useStore(st => (st.streamError && st.streamError.id === meta.id) ? st.streamError : null);
  const sub = meta.kind === 'subagent', msgs = d.messages || [];
  // Sent-from-here messages that the transcript does not show yet (matched by text against the loaded user messages).
  const seenUser = new Set(msgs.filter(m => m.role === 'user').map(m => (m.text || '').trim()));
  const outbox = (outboxAll || []).filter(x => !seenUser.has(x.text.trim()));
  let body;
  if (d.status === 'loading' && !msgs.length) body = <div className="empty-note">Loading transcript…</div>;
  else if (d.status === 'notfound') body = (
    <div className="empty-note tx-error" role="alert">
      <p><Icon name="alert" className="warn" /> This transcript is not known to the server.</p>
      <p className="micro mono">{meta.id}</p>
      <p className="note">It may have been moved or deleted, or the server does not provide transcripts yet.</p>
      <button type="button" onClick={() => loadTail(meta.id)}>Retry</button>
    </div>
  );
  else if (d.status === 'error') body = (
    <div className="empty-note tx-error" role="alert"><p><Icon name="alert" className="warn" /> Could not load transcript: {String(d.error || 'error')}</p>
      <button type="button" onClick={() => loadTail(meta.id)}>Retry</button></div>
  );
  else if (!msgs.length) body = <div className="empty-note">No messages in this transcript yet.</div>;
  const live = transport === 'ws' && liveAvailable();
  return (
    <>
      <div className="chat-head">
        <Icon name={sub ? 'agent' : 'history'} className={sub ? 'syntax-purple' : 'syntax-blue'} />
        {sub ? <span className="pill tx-kind" title="Subagent transcript">Subagent</span> : null}
        <strong title={meta.title}>{meta.title || 'Untitled session'}</strong>
        {sub && meta.parentTitle ? <span className="micro" title={'Parent session: ' + meta.parentTitle}>of {meta.parentTitle}</span> : null}
        {meta.project ? <span className="micro" title={meta.projectPath || meta.project}>{meta.project}</span> : null}
        {sub ? <span className="pill" title="Subagent transcripts are read-only">Read-only</span> : null}
        <span className="spacer" />
        <span className={'micro ' + (live ? 'good' : 'muted')} title={live ? 'New lines are appended live over the WebSocket' : 'Live updates need the WebSocket connection; reopen or retry to refresh'}>
          {d.liveError ? 'Live updates unavailable: ' + d.liveError : live ? '● Live' : 'Not live'}</span>
        <span className="micro" title="Messages loaded / total in transcript">{msgs.length}{typeof d.total === 'number' && d.total > msgs.length ? ' of ' + d.total : ''}</span>
      </div>
      {sub ? null : <SendModeBar mode={mode} setMode={setMode} pending={pending} />}
      <ScrollBox memoKey={'tx:' + meta.id} contentKey={msgs.length + ':' + d.status}>
        {d.nextCursor != null ? <button type="button" className="small tx-earlier" disabled={!!d.loadingEarlier} onClick={() => loadEarlier(meta.id)}>{d.loadingEarlier ? 'Loading…' : 'Load earlier messages'}</button> : null}
        {body}
        <div className="tx-list">{msgs.map((m, i) => <TxMessage key={(typeof d.total === "number" && d.total >= msgs.length ? d.total - msgs.length : 0) + i} m={m} />)}
          {outbox.map((x, i) => <div key={'ob' + x.at + i} className="message user tx-outbox">
            <div className="message-label">You <span className="micro">{x.status === 'queued' ? 'queued · sends when idle' : 'sending…'}</span></div>
            <div className="message-content">{x.text}</div></div>)}
          {streaming ? <div className="message assistant tx-streaming" aria-live="polite">
            <div className="message-label"><Icon name="brand" className="accent" /> Claude <span className="micro">streaming…</span></div>
            <div className="message-content"><Markdown text={streaming} /></div></div> : null}
          {streamErr ? <div className="micro danger" role="alert">{streamErr.error}</div> : null}</div>
      </ScrollBox>
      {sub ? <div className="tx-footer micro">Read-only transcript of a subagent.</div> : <Composer id={meta.id} mode={mode} />}
    </>
  );
}
