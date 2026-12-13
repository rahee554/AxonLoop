// Realtime transport. WebSocket at /hub/workspace/ws (the token is sent in the first message, never in the URL).
// Reconnects with backoff. If the socket cannot open, the page polls the state every 2 s and reloads the selected
// transcript every 4 s instead, and shows that mode in the footer. Nothing is faked: the footer says which mode is live.
import {app, toast} from './store.js';
import {bootstrap, wsApi, getToken, setToken} from './api.js';
import {setSender, appendMessages, transcriptError, loadTail} from './transcripts.js';
import {arr} from './util.js';

const WS_OPEN_MS = 4000;
let ws = null, retryTimer = null, refreshTimer = null, pollTimer = null, periodic = null;
let attempt = 0, wsFailures = 0, disposed = false;

export async function refreshState() {
  try { app.set({state: await wsApi('state')}); } catch { /* the next signal or poll retries */ }
}
function refreshSoon() { // the server saw the session list change: coalesce bursts into one read
  if (refreshTimer) return;
  refreshTimer = setTimeout(() => { refreshTimer = null; refreshState(); }, 300);
}
export async function refreshUsage() {
  try { app.set({usage: await wsApi('usage')}); } catch { /* keep the last value */ }
}
export async function refreshOverview(pid) {
  if (!pid) return;
  try {
    const o = await wsApi('project/overview?projectId=' + encodeURIComponent(pid));
    app.set(s => ({overviews: {...s.overviews, [pid]: o}}));
  } catch (e) { app.set(s => ({overviews: {...s.overviews, [pid]: {error: e.message}}})); }
}
export async function refreshSummary(pid) {
  if (!pid) return;
  try {
    const sm = await wsApi('axonloop/summary?projectId=' + encodeURIComponent(pid));
    app.set(s => ({summaries: {...s.summaries, [pid]: sm}}));
  } catch (e) { app.set(s => ({summaries: {...s.summaries, [pid]: {error: e.message}}})); }
}
export function refreshProjectData() {
  const projects = arr(app.get().state && app.get().state.projects);
  projects.forEach(p => { refreshSummary(p.id); refreshOverview(p.id); });
}

function setConn(conn, note = '') { if (app.get().conn !== conn || app.get().connNote !== note) app.set({conn, connNote: note}); }

// Server packets. Chat deltas and queue counts are per session, so a streamed reply goes to its own session only.
function packet(raw) {
  let p;
  try { p = JSON.parse(raw); } catch { return; } // malformed packets are ignored
  if (!p || typeof p !== 'object') return;
  switch (p.type) {
    case 'transcript-append': {
      const id = p.id || (p.data && p.data.id), messages = p.messages || (p.data && p.data.messages), offset = p.offset ?? (p.data && p.data.offset);
      appendMessages(id, messages, offset);
      // A user message in the transcript confirms the page's optimistic bubble with the same text.
      const sent = arr(messages).filter(m => m && m.role === 'user' && !(m.tool));
      if (sent.length) app.set(s => {
        const list = arr(s.outbox[id]).filter(x => !sent.some(m => m.text === x.text));
        return {outbox: {...s.outbox, [id]: list}};
      });
      return;
    }
    case 'transcript-error': return transcriptError(p.id, p.error);
    case 'transcript-subscribed': return;
    case 'changed': return refreshSoon();
    case 'chat-delta':
      return app.set(s => ({streams: {...s.streams, [p.id]: (s.streams[p.id] || '') + (p.text || '')}}));
    case 'chat-queue':
      return app.set(s => ({queues: {...s.queues, [p.id]: p.pending || 0}}));
    case 'chat-question': // Claude asked the user something (AskUserQuestion); answered in the chat card
      return app.set(s => ({questions: {...s.questions, [p.id]: [...arr(s.questions[p.id]).filter(q => q.qid !== p.qid), {qid: p.qid, questions: arr(p.questions)}]}}));
    case 'chat-done': {
      app.set(s => {
        const streams = {...s.streams};
        delete streams[p.id];
        const questions = {...s.questions};
        delete questions[p.id]; // a finished run cannot take answers any more
        const out = {streams, questions};
        if (p.error) { // the run failed before the transcript recorded the message: drop its "sending" bubble
          out.streamError = {id: p.id, error: p.error};
          out.outbox = {...s.outbox, [p.id]: arr(s.outbox[p.id]).filter(x => x.status !== 'sending')};
        }
        return out;
      });
      return;
    }
    default: return;
  }
}

function startPolling() {
  stopPolling();
  setSender(null);
  setConn('poll', 'Polling every 2 s: live socket unavailable');
  pollTimer = setInterval(() => {
    refreshState();
    const sel = app.get().selected;
    if (sel) loadTail(sel);
  }, 2000);
}
function stopPolling() { clearInterval(pollTimer); pollTimer = null; }

function closeSocket() {
  setSender(null);
  if (ws) { ws.onclose = null; try { ws.close(); } catch { /* already closed */ } ws = null; }
}
function schedule(ms) {
  clearTimeout(retryTimer);
  if (!disposed) retryTimer = setTimeout(connect, ms);
}

function openSocket() {
  let opened = false;
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  try { ws = new WebSocket(proto + '//' + location.host + '/hub/workspace/ws'); } catch { wsFailures++; return startPolling(); }
  const timer = setTimeout(() => {
    if (!opened) { wsFailures++; closeSocket(); startPolling(); }
  }, WS_OPEN_MS);
  ws.onopen = () => {
    opened = true;
    clearTimeout(timer);
    ws.send(JSON.stringify({type: 'auth', token: getToken()}));
  };
  ws.onmessage = e => {
    if (typeof e.data !== 'string') return;
    if (app.get().conn !== 'live') {
      attempt = 0; wsFailures = 0; stopPolling();
      setConn('live', 'Live socket');
      const sock = ws;
      setSender(p => { if (sock && sock.readyState === 1) sock.send(JSON.stringify(p)); }); // (re)subscribe open sessions
    }
    packet(e.data);
  };
  ws.onclose = ev => {
    clearTimeout(timer);
    ws = null;
    setSender(null);
    if (disposed) return;
    if (!opened) { wsFailures++; return startPolling(); }
    setConn('reconnecting', 'Reconnecting');
    schedule(ev.code === 4401 ? 1000 : Math.min(15000, 1000 * 2 ** attempt++)); // 4401: token rotated, re-bootstrap
  };
}

async function connect() {
  if (disposed) return;
  closeSocket();
  try {
    const state = await bootstrap();
    if (disposed) return;
    app.set({state});
    refreshUsage();
    refreshProjectData();
    if (wsFailures < 3 && typeof WebSocket !== 'undefined') openSocket(); else startPolling();
    attempt = 0;
  } catch (e) {
    setConn('offline', e.message);
    schedule(Math.min(15000, 2000 * 2 ** attempt++));
  }
}

export function startLive() {
  disposed = false;
  connect();
  periodic = setInterval(() => { refreshUsage(); refreshProjectData(); }, 30000);
  return () => {
    disposed = true;
    clearTimeout(retryTimer); clearTimeout(refreshTimer); clearInterval(periodic); stopPolling();
    closeSocket();
  };
}

// Used when a write answers 401/403: the token may have rotated after a hub restart.
export async function rebootstrap() {
  try { setToken(''); const state = await bootstrap(); app.set({state}); return true; } catch { toast('Could not reconnect to the hub', 'error'); return false; }
}
