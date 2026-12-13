// Session chat. Messages come from the transcript (tail + live appends over the socket). Replies streamed by the hub
// arrive as chat-delta packets and are shown as "Streaming" until the transcript records the final message.
// Drafts, scroll position and the send mode are kept per session. Enter sends; Shift+Enter inserts a newline.
import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {app, useApp, useTx, toast, logAction} from '../store.js';
import {wsApi, newApi} from '../api.js';
import {loadEarlier, ensureLoaded} from '../transcripts.js';
import {Markdown} from '../markdown.jsx';
import {Icon, StatusBadge} from './Icon.jsx';
import {askRename, askTrash} from './Overlays.jsx';
import {statusOf, statusLabel, clock, clean, arr} from '../util.js';

const NONE = [];                // shared empty list for selectors
const drafts = new Map();       // transcript id -> unsent text (memory only, never stored)
const scrollMemo = new Map();   // transcript id -> {top, follow}
let outboxSeq = 0;

export const familyOf = model => {
  const m = String(model || '').toLowerCase();
  if (m.includes('opus')) return 'Opus';
  if (m.includes('sonnet')) return 'Sonnet';
  if (m.includes('haiku')) return 'Haiku';
  return model ? String(model) : '';
};

// Pair each tool call with the result that follows it, keep thinking and text in order.
function items(messages) {
  const out = [];
  for (let i = 0; i < messages.length; i++) {
    const m = messages[i];
    if (m.thinking) { out.push({kind: 'thinking', m, key: i}); continue; }
    if (m.tool && m.tool.kind === 'use') {
      const next = messages[i + 1];
      const output = next && next.tool && next.tool.kind === 'result' ? next : null;
      if (output) i++;
      out.push({kind: 'tool', m, output, key: i});
      continue;
    }
    if (m.tool && m.tool.kind === 'result') { out.push({kind: 'result', m, key: i}); continue; }
    out.push({kind: m.role === 'user' ? 'user' : 'assistant', m, key: i});
  }
  return out;
}

function Diff({lines}) {
  const adds = lines.filter(l => l.op === '+').length, dels = lines.filter(l => l.op === '-').length;
  return (
    <div className="diffwrap">
      <div className="diffheader">{<Icon name="diff" />} Changes <span className="running">+{adds}</span><span className="failed">−{dels}</span></div>
      <div className="code">
        {lines.map((l, i) => <div key={i} className={'coderow ' + (l.op === '+' ? 'add' : l.op === '-' ? 'del' : '')}><span className="ln">{i + 1}</span>{l.text}</div>)}
      </div>
    </div>
  );
}

function ToolCard({m, output}) {
  const [open, setOpen] = useState(false);
  const name = m.tool.name || 'Tool';
  const isBash = name === 'Bash';
  const isAgent = name === 'Agent' || name === 'Task';
  const failed = output && output.tool && output.tool.error;
  const ref = useRevealOnOpen(open);
  return (
    <div ref={ref} className="tool">
      <button className="toolsummary" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <Icon name={open ? 'down' : 'chev'} />
        <Icon name={isBash ? 'terminal' : isAgent ? 'agents' : 'file'} />
        <span className="toolname">{name}</span>
        <span className="detail ellipsis">{isBash ? (open ? 'Command' : 'Show command') : clean(m.text, 110)}</span>
        <StatusBadge status={output ? (failed ? 'failed' : 'done') : 'waiting'} label={output ? (failed ? 'error' : 'done') : 'called'} />
      </button>
      {open ? (
        <div className="toolcontent">
          <div className="tiny muted">{isBash ? 'Command' : 'Input'}</div>
          <pre className="mdcode"><code>{m.text}</code></pre>
          {m.diff ? <Diff lines={m.diff} /> : null}
          {output ? <><div className="tiny muted">Output</div><pre className="mdcode"><code>{output.text || '(no output)'}</code></pre></> : null}
        </div>
      ) : null}
    </div>
  );
}

// When a block expands, scroll the chat down just enough to show the bottom of its body. Never scrolls up.
function useRevealOnOpen(open) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    const chat = el && el.closest('.chat');
    if (!open || !el || !chat) return;
    const overflow = el.getBoundingClientRect().bottom - chat.getBoundingClientRect().bottom;
    if (overflow > 0) chat.scrollBy({top: overflow + 12, behavior: 'smooth'});
  }, [open]);
  return ref;
}

function ThinkingBlock({m}) {
  const [open, setOpen] = useState(false);
  const ref = useRevealOnOpen(open);
  return (
    <div ref={ref} className="tool thinking">
      <button className="toolsummary" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <Icon name={open ? 'down' : 'chev'} /><span className="toolname">Thinking</span><span className="detail muted">{open ? '' : 'Show reasoning summary'}</span>
      </button>
      {open ? <div className="toolcontent"><div className="muted">{m.text}</div></div> : null}
    </div>
  );
}

function ResultBlock({m}) {
  const [open, setOpen] = useState(false);
  const ref = useRevealOnOpen(open);
  const lines = String(m.text || '').split('\n').length;
  return (
    <div ref={ref} className="tool">
      <button className="toolsummary" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <Icon name={open ? 'down' : 'chev'} /><span className="toolname">Output</span><span className="detail muted">{lines} line{lines === 1 ? '' : 's'}</span>
      </button>
      {open ? <div className="toolcontent"><pre className="mdcode"><code>{m.text}</code></pre></div> : null}
    </div>
  );
}

function Message({it, sessionId, onEdit}) {
  const {m} = it;
  if (it.kind === 'user') {
    return (
      <article className="msg user-msg">
        <div className="msghead"><div className="avatar">Y</div><strong>You</strong><span>{clock(m.time)}</span></div>
        <div className="userbox">{m.text}</div>
        <div className="messageactions">
          <button className="btn small" onClick={() => navigator.clipboard && navigator.clipboard.writeText(m.text).then(() => toast('Copied'), () => toast('Clipboard unavailable', 'error'))}>Copy</button>
          <button className="btn small" onClick={() => onEdit(m.text)}>Edit as draft</button>
        </div>
      </article>
    );
  }
  if (it.kind === 'thinking') return <ThinkingBlock m={m} />;
  if (it.kind === 'tool') return <ToolCard m={m} output={it.output} />;
  if (it.kind === 'result') return <ResultBlock m={m} />;
  return (
    <article className="msg assistant-msg" data-session={sessionId}>
      <div className="msghead">
        <div className="avatar ai">✳</div><strong>Claude</strong>
        {m.model ? <span className={'model ' + familyOf(m.model).toLowerCase()}>{familyOf(m.model)}</span> : null}
        <span>{clock(m.time)}</span>
      </div>
      <div className="msgbody"><Markdown text={m.text} /></div>
    </article>
  );
}

// One AskUserQuestion request from Claude (through the hub's permission bridge). Answers go back to the waiting run.
function QuestionCard({sessionId, item}) {
  const [picked, setPicked] = useState({});  // question text -> label (single) or [labels] (multi)
  const [other, setOther] = useState({});    // question text -> typed answer; overrides the picks when present
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const answerOf = q => {
    const typed = (other[q.question] || '').trim();
    if (typed) return typed;
    const p = picked[q.question];
    return Array.isArray(p) ? p.join(', ') : (p || '');
  };
  const toggle = (q, label) => setPicked(p => {
    if (!q.multiSelect) return {...p, [q.question]: label};
    const cur = arr(p[q.question]);
    return {...p, [q.question]: cur.includes(label) ? cur.filter(x => x !== label) : [...cur, label]};
  });
  const submit = async () => {
    const answers = {};
    for (const q of item.questions) answers[q.question] = answerOf(q);
    if (Object.values(answers).some(v => !v.trim())) { setErr('Answer every question first.'); return; }
    setBusy(true); setErr('');
    try {
      await newApi('question/answer', {qid: item.qid, answers});
      app.set(s => ({questions: {...s.questions, [sessionId]: arr(s.questions[sessionId]).filter(x => x.qid !== item.qid)}}));
      logAction('Answered a question from Claude');
    } catch (e) {
      setErr(e.message || 'Could not send the answer.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="qcard" aria-label="Claude is asking you a question">
      <div className="qhead tiny muted">Claude is asking</div>
      {item.questions.map(q => (
        <fieldset key={q.question} className="qblock">
          <legend>{q.header ? <span className="tiny muted">{q.header}: </span> : null}{q.question}</legend>
          {q.options.map(o => {
            const checked = q.multiSelect ? arr(picked[q.question]).includes(o.label) : picked[q.question] === o.label;
            return (
              <label key={o.label} className="qopt">
                <input type={q.multiSelect ? 'checkbox' : 'radio'} name={item.qid + ':' + q.question} checked={checked}
                  onChange={() => toggle(q, o.label)} />
                <span><b>{o.label}</b>{o.description ? <span className="muted tiny"> · {o.description}</span> : null}</span>
              </label>
            );
          })}
          <input className="qother" aria-label={'Other answer: ' + q.question} placeholder="Other (type your own answer)"
            value={other[q.question] || ''} onChange={e => setOther(o => ({...o, [q.question]: e.target.value}))} />
        </fieldset>
      ))}
      {err ? <div className="error tiny" role="alert">{err}</div> : null}
      <div className="qactions">
        <button className="btn primary small" disabled={busy} onClick={submit}>{busy ? 'Sending…' : 'Send answers'}</button>
      </div>
    </section>
  );
}

export function Chat({id, session, title, projectName}) {
  const data = useTx(s => s.data[id]);
  const streamText = useApp(s => s.streams[id]);
  const queued = useApp(s => s.queues[id] || 0);
  const outbox = useApp(s => s.outbox[id] || NONE); // stable reference: selectors must not allocate
  const questions = useApp(s => s.questions[id] || NONE);
  const sendMode = useApp(s => s.sendMode);
  const [draft, setDraft] = useState(drafts.get(id) || '');
  const [jump, setJump] = useState(false);
  const [sending, setSending] = useState(false);
  const scrollRef = useRef(null);
  const follow = useRef(true);
  const messages = (data && data.messages) || [];
  const list = items(messages);
  const family = [...messages].reverse().find(m => m.role === 'assistant' && m.model);
  const busy = session && statusOf(session.state) === 'running';

  useEffect(() => {
    if (id) ensureLoaded(id);
    setDraft(drafts.get(id) || '');
    // A question can still be waiting from before this page was opened: show it again.
    if (id) newApi('questions?id=' + encodeURIComponent(id))
      .then(r => app.set(s => ({questions: {...s.questions, [id]: arr(r.questions)}})))
      .catch(() => {});
  }, [id]);

  // Restore this session's scroll position: following the end, or where the reader left it.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const saved = scrollMemo.get(id);
    if (!saved || saved.follow) { el.scrollTop = el.scrollHeight; follow.current = true; setJump(false); }
    else { el.scrollTop = saved.top; follow.current = false; setJump(true); }
  }, [id, data && data.status]);

  // Keep the newest content in view while following; never move the reader who scrolled up.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [messages.length, streamText, outbox.length]);

  const onScroll = e => {
    const el = e.currentTarget;
    const atBottom = el.scrollHeight - el.clientHeight - el.scrollTop <= 64;
    follow.current = atBottom;
    setJump(!atBottom);
    scrollMemo.set(id, {top: el.scrollTop, follow: atBottom});
  };
  const jumpLatest = () => {
    const el = scrollRef.current;
    if (!el) return;
    follow.current = true; setJump(false);
    el.scrollTo({top: el.scrollHeight, behavior: 'smooth'});
  };

  const setOutbox = (key, status, error) => app.set(s => ({
    outbox: {...s.outbox, [id]: arr(s.outbox[id]).map(x => (x.key === key ? {...x, status, error} : x))}
  }));

  const submit = async () => {
    const text = draft.trim();
    if (!text || sending) return;
    const mode = sendMode;
    const key = 'o' + (++outboxSeq);
    drafts.delete(id); setDraft(''); setSending(true);
    follow.current = true; setJump(false);
    app.set(s => ({outbox: {...s.outbox, [id]: [...arr(s.outbox[id]), {key, text, status: 'sending'}]}}));
    try {
      const r = await wsApi('transcript/send', {id, text, mode});
      setOutbox(key, r && r.started ? 'sent' : 'queued');
      logAction((mode === 'now' ? 'Sent now' : 'Queued') + ' to ' + title + ': ' + clean(text, 60));
    } catch (e) {
      setOutbox(key, 'failed', e.message);
      drafts.set(id, text); setDraft(text);
      toast(e.message, 'error');
    } finally {
      setSending(false);
    }
  };

  const onKey = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };

  const onEdit = text => { drafts.set(id, text); setDraft(text); document.getElementById('compose')?.focus(); };

  if (!id) return <div className="empty fill">Select a session in the left rail, or press Ctrl+K.</div>;
  if (!data || data.status === 'loading' || !data.status) return <div className="empty fill">Loading the transcript…</div>;
  if (data.status === 'notfound') return <div className="empty fill">This transcript is no longer available. It may have been moved or trashed.</div>;
  if (data.status === 'error') return (
    <div className="empty fill">
      <div>Could not read this transcript.</div><div className="tiny muted">{data.error}</div>
      <button className="btn small" onClick={() => ensureLoaded(id)}>Try again</button>
    </div>
  );

  const send = !busy ? 'Send' : sendMode === 'now' ? 'Send now' : 'Queue';
  return (
    <>
      <div className="sessionhead">
        <div className="avatar ai"><Icon name="chat" /></div>
        <div className="grow">
          <div className="sessiontitle ellipsis">{title}</div>
          <div className="sub ellipsis">{projectName} <span className="muted">·</span> {family ? familyOf(family.model) + ' · ' : ''}{session ? session.sessionId.slice(0, 8) : id.slice(0, 8)}</div>
        </div>
        {session ? <StatusBadge status={statusOf(session.state)} label={statusLabel(session.state)} /> : null}
        <button className="iconbtn" title="Rename session" aria-label="Rename session" onClick={() => session && askRename(session)}><Icon name="edit" /></button>
        <button className="iconbtn" title="Move session to trash" aria-label="Move session to trash" onClick={() => session && askTrash(session)}><Icon name="archive" /></button>
      </div>
      {data.liveError ? <div className="banner">Live updates unavailable for this session: {data.liveError}</div> : null}
      <div className="chat" ref={scrollRef} onScroll={onScroll} tabIndex={0} aria-label="Session conversation" data-chat-session={id}>
        <div className="thread">
          {data.nextCursor != null ? (
            <div className="center"><button className="btn small" disabled={data.loadingEarlier} onClick={() => loadEarlier(id)}>
              {data.loadingEarlier ? 'Loading…' : 'Load earlier messages'}</button></div>
          ) : null}
          {messages.length === 0 ? <div className="empty">No messages in this transcript yet.</div> : null}
          {list.map(it => <Message key={it.key} it={it} sessionId={id} onEdit={onEdit} />)}
          {streamText ? (
            <article className="msg assistant-msg">
              <div className="msghead"><div className="avatar ai">✳</div><strong>Claude</strong><span className="model sonnet">{familyOf(family && family.model) || 'Claude'}</span></div>
              <div className="msgbody"><div className="live-text">{streamText}</div><div className="stream-status"><span className="stream-caret" /> Streaming from this hub</div></div>
            </article>
          ) : null}
          {outbox.map(o => (
            <article key={o.key} className="msg user-msg pending">
              <div className="msghead"><div className="avatar">Y</div><strong>You</strong><span className="tiny muted">{o.status === 'sending' ? 'sending…' : o.status === 'queued' ? 'queued' : o.status === 'sent' ? 'sent' : 'not sent'}</span></div>
              <div className="userbox">{o.text}</div>
              {o.status === 'failed' ? <div className="err">{o.error}</div> : null}
            </article>
          ))}
          {busy && !streamText ? <div className="muted tiny"><span className="dot running pulse" /> Claude Code is working in this session.</div> : null}
          {queued > 0 ? <div className="muted tiny">{queued} message{queued === 1 ? '' : 's'} waiting for the session to go idle.</div> : null}
        </div>
      </div>
      {jump ? <button className="btn small chat-follow" onClick={jumpLatest}>↓ Jump to latest</button> : null}
      {questions.length ? questions.map(q => <QuestionCard key={q.qid} sessionId={id} item={q} />) : null}
      <div className="composerarea">
        <div className="composer">
          <textarea id="compose" rows={2} value={draft} aria-label={'Message ' + title} placeholder={'Message ' + title + '…'}
            onChange={e => { drafts.set(id, e.target.value); setDraft(e.target.value); }} onKeyDown={onKey} />
          <div className="composertool">
            <span className="tiny muted">{family ? 'Model: ' + familyOf(family.model) : ''}</span>
            <div className="grow" />
            <div className="seg" role="group" aria-label="When to send">
              <button className={sendMode === 'queue' ? 'on' : ''} aria-pressed={sendMode === 'queue'} onClick={() => { app.set({sendMode: 'queue'}); }}>Queue</button>
              <button className={sendMode === 'now' ? 'on' : ''} aria-pressed={sendMode === 'now'} onClick={() => { app.set({sendMode: 'now'}); }}>Send now</button>
            </div>
            <button className="btn primary" onClick={submit} disabled={!draft.trim() || sending}>
              <Icon name="send" />{send}
            </button>
          </div>
        </div>
        <div className="composehint">
          <span>{busy
            ? (sendMode === 'now' ? 'Busy in Claude Code · Send now starts a reply right away, even while this session is running' : 'Busy in Claude Code · Queue waits until the session is idle')
            : 'Idle · sends right away'}</span>
          <span>Enter to send · Shift+Enter newline</span>
        </div>
      </div>
    </>
  );
}
