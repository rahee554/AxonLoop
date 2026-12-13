// Per-session transcript data. Server contract (workspace routes, unchanged):
//   GET  /api/transcript?id=<transcriptId>&limit=200[&before=<nextCursor>] -> {id, kind, total, messages, nextCursor, offset}
//   WS   {type:'subscribe-transcript', id, offset} / {type:'unsubscribe-transcript', id}
//        server pushes {type:'transcript-append', id, messages, offset} and {type:'transcript-error', id, error}
// Subscribing with the offset from the last read gives gap-free, duplicate-free catch-up after a reconnect.
import {tx} from './store.js';
import {wsApi} from './api.js';
import {arr} from './util.js';

const LIMIT = 200, MAX = 2000;
let sender = null;
const subscribed = new Set();

export function setSender(fn) { // fn(packet) while the socket is authenticated, else null
  sender = fn;
  subscribed.clear();
  if (sender) for (const id of Object.keys(tx.get().data)) subscribe(id);
}
function subscribe(id) {
  const d = tx.get().data[id];
  if (!sender || !d || d.status !== 'ok' || subscribed.has(id)) return;
  const p = {type: 'subscribe-transcript', id};
  if (Number.isInteger(d.offset)) p.offset = d.offset;
  sender(p);
  subscribed.add(id);
}
export function unsubscribe(id) {
  if (sender && subscribed.has(id)) sender({type: 'unsubscribe-transcript', id});
  subscribed.delete(id);
}

// Keep only what the chat renders. Text is plain data; Markdown is rendered later, without raw HTML.
export const normMessage = m => ({
  role: String(m.role || 'system'),
  text: typeof m.text === 'string' ? m.text : m.text == null ? '' : JSON.stringify(m.text, null, 2),
  time: m.time || null,
  model: typeof m.model === 'string' ? m.model : null,
  thinking: m.thinking === true,
  tool: m.tool == null ? null : {name: m.tool.name ? String(m.tool.name) : null, kind: m.tool.kind === 'result' ? 'result' : 'use', error: m.tool.error === true},
  diff: Array.isArray(m.diff) ? m.diff : null
});

const patch = (id, p) => tx.set(s => ({data: {...s.data, [id]: {...(s.data[id] || {}), ...p}}}));

export async function loadTail(id) {
  patch(id, {status: 'loading', error: null});
  try {
    const r = await wsApi('transcript?id=' + encodeURIComponent(id) + '&limit=' + LIMIT);
    const messages = arr(r && r.messages).map(normMessage).slice(-MAX);
    unsubscribe(id); // re-subscribe from this tail's offset
    patch(id, {status: 'ok', messages, total: typeof r.total === 'number' ? r.total : messages.length,
      nextCursor: r.nextCursor == null ? null : r.nextCursor, offset: Number.isInteger(r.offset) ? r.offset : null, error: null});
    subscribe(id);
  } catch (e) {
    patch(id, {status: e.status === 404 || /not found|invalid/i.test(e.message) ? 'notfound' : 'error', error: e.message});
  }
}

export async function loadEarlier(id) {
  const cur = tx.get().data[id];
  if (!cur || cur.nextCursor == null || cur.loadingEarlier) return;
  patch(id, {loadingEarlier: true});
  try {
    const r = await wsApi('transcript?id=' + encodeURIComponent(id) + '&limit=' + LIMIT + '&before=' + encodeURIComponent(cur.nextCursor));
    const now = tx.get().data[id] || {};
    patch(id, {messages: [...arr(r && r.messages).map(normMessage), ...(now.messages || [])].slice(0, MAX),
      nextCursor: r.nextCursor == null ? null : r.nextCursor, loadingEarlier: false});
  } catch (e) {
    patch(id, {loadingEarlier: false, error: e.message});
  }
}

// Live append from the socket. Ignored until the tail is loaded (the tail read sets the offset to resume from).
export function appendMessages(id, messages, offset) {
  const cur = tx.get().data[id];
  const add = arr(messages).map(normMessage);
  if (!cur || cur.status !== 'ok' || !add.length) return;
  patch(id, {messages: [...cur.messages, ...add].slice(-MAX), total: (cur.total || 0) + add.length,
    offset: Number.isInteger(offset) ? offset : cur.offset});
}

export function transcriptError(id, error) {
  unsubscribe(id);
  if (/not found|invalid/i.test(String(error || ''))) patch(id, {status: 'notfound', error: String(error)});
  else patch(id, {liveError: String(error || 'Live updates unavailable')});
}

// Load a session on first open, or re-subscribe when it is already loaded (switching tabs keeps its data).
export function ensureLoaded(id) {
  const d = tx.get().data[id];
  if (!d || d.status === 'error' || d.status === 'notfound') loadTail(id);
  else subscribe(id);
}

export function forget(id) {
  unsubscribe(id);
  tx.set(s => { const data = {...s.data}; delete data[id]; return {data}; });
}
