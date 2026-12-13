// Read-only transcript tabs for discovered Claude Code sessions and subagents.
// Server contract: GET /api/transcript?id=<transcriptId>&limit=200[&before=<nextCursor>] -> {id, kind, total, messages, nextCursor, offset};
// WebSocket: {type:'subscribe-transcript', id, offset} / {type:'unsubscribe-transcript', id}; server sends
// {type:'transcript-append', id, messages, offset}, {type:'transcript-subscribed', id, offset} or {type:'transcript-error', id, error}.
// Subscribing with the byte offset returned by the GET (or by the last append) gives gap-free, duplicate-free catch-up.
// Messages are bounded (MAX_MESSAGES) and rendered with the same Markdown/system-card renderer as workspace chats.
import {useSyncExternalStore} from 'react';
import {api} from './api.js';
import {ls, put, arr} from './util.js';

const MAX_MESSAGES = 2000, LIMIT = 200, KEY = 'cw-open-transcripts', MAX_TABS = 8; // server allows 8 subscriptions per socket

function createStore(initial) {
  let state = initial;
  const subs = new Set();
  return {get: () => state, set(p) { state = {...state, ...(typeof p === 'function' ? p(state) : p)}; subs.forEach(fn => fn()); }, subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }};
}
// tabs: [{id, kind, title, parentTitle, project, projectPath}] ; selected: id|null ; data: {[id]: {status, error, total, messages, nextCursor, loadingEarlier}}
const saved = arr(ls(KEY, [])).filter(t => t && typeof t.id === 'string').slice(-MAX_TABS);
export const txStore = createStore({tabs: saved, selected: null, data: {}});
export const useTx = () => useSyncExternalStore(txStore.subscribe, txStore.get);

/* ---------- socket wiring (set by useWorkspaceSocket) */
let sender = null;
const subscribed = new Set();
export function setTranscriptSender(fn) { // fn(packet) or null; called when a WebSocket becomes ready / goes away
  sender = fn;
  subscribed.clear();
  if (sender) for (const t of txStore.get().tabs) { const d = txStore.get().data[t.id]; if (d && d.status === 'ok') subscribe(t.id); } // resume from the last offset
}
export const liveAvailable = () => !!sender;
function subscribe(id) {
  const d = txStore.get().data[id];
  if (!sender || subscribed.has(id) || !d || d.status !== 'ok') return; // subscribe only after the tail is loaded (needs its offset)
  const p = {type: 'subscribe-transcript', id};
  if (Number.isInteger(d.offset)) p.offset = d.offset;
  sender(p); subscribed.add(id);
}
function unsubscribe(id) { if (sender && subscribed.has(id)) sender({type: 'unsubscribe-transcript', id}); subscribed.delete(id); }

/* ---------- data */
const norm = m => ({role: String(m.role || 'system'), text: typeof m.text === 'string' ? m.text : m.text == null ? '' : JSON.stringify(m.text, null, 2), time: m.time || null,
  tool: m.tool == null ? null : typeof m.tool === 'string' ? {name: m.tool, kind: 'use', error: false} : {name: m.tool.name ? String(m.tool.name) : null, kind: m.tool.kind === 'result' ? 'result' : 'use', error: m.tool.error === true}});
const patchData = (id, p) => txStore.set(s => ({data: {...s.data, [id]: {...(s.data[id] || {}), ...p}}}));

export async function loadTail(id) {
  patchData(id, {status: 'loading', error: null});
  try {
    const r = await api('transcript?id=' + encodeURIComponent(id) + '&limit=' + LIMIT);
    const msgs = arr(r && r.messages).map(norm).slice(-MAX_MESSAGES);
    subscribed.delete(id); // (re)subscribe from this tail's offset
    patchData(id, {status: 'ok', total: typeof r.total === 'number' ? r.total : msgs.length, messages: msgs, nextCursor: r.nextCursor == null ? null : r.nextCursor,
      offset: Number.isInteger(r.offset) ? r.offset : null, kind: r.kind || null, error: null});
    subscribe(id);
  } catch (e) {
    const notFound = /404|not found|unknown/i.test(e.message);
    patchData(id, {status: notFound ? 'notfound' : /invalid/i.test(e.message) ? 'notfound' : 'error', error: e.message});
  }
}
export async function loadEarlier(id) {
  const cur = txStore.get().data[id];
  if (!cur || cur.nextCursor == null || cur.loadingEarlier) return;
  patchData(id, {loadingEarlier: true});
  try {
    const r = await api('transcript?id=' + encodeURIComponent(id) + '&limit=' + LIMIT + '&before=' + encodeURIComponent(cur.nextCursor));
    const now = txStore.get().data[id] || {};
    patchData(id, {messages: [...arr(r && r.messages).map(norm), ...(now.messages || [])].slice(0, MAX_MESSAGES), nextCursor: r.nextCursor == null ? null : r.nextCursor, loadingEarlier: false});
  } catch (e) { patchData(id, {loadingEarlier: false, error: e.message}); }
}
// Live append from the WebSocket ({type:'transcript-append', id, messages}); data may be nested under .data.
export function applyTranscriptAppend(p) {
  const id = p && p.id, add = arr(p && p.messages).map(norm);
  if (!id || !add.length) return;
  const cur = txStore.get().data[id];
  if (!cur || cur.status !== 'ok') return; // not open, or the tail fetch (which re-subscribes from its offset) is pending
  patchData(id, {messages: [...cur.messages, ...add].slice(-MAX_MESSAGES), total: (cur.total || 0) + add.length, lastAppend: Date.now(),
    offset: Number.isInteger(p.offset) ? p.offset : cur.offset});
}
// {type:'transcript-error', id, error}: unknown id or subscription limit.
export function applyTranscriptError(p) {
  const id = p && p.id; if (!id) return;
  subscribed.delete(id);
  const nf = /not found|invalid/i.test(String(p.error || ''));
  if (nf) patchData(id, {status: 'notfound', error: String(p.error)});
  else patchData(id, {liveError: String(p.error || 'Live updates unavailable')});
}

/* ---------- tabs */
const persist = tabs => put(KEY, tabs.map(({id, kind, title, parentTitle, project, projectPath}) => ({id, kind, title, parentTitle, project, projectPath})));
export function openTranscript(meta) { // meta: {id, kind, title, parentTitle?, project?, projectPath?}
  if (!meta || !meta.id) return;
  const s = txStore.get(), exists = s.tabs.find(t => t.id === meta.id);
  let tabs = exists ? s.tabs.map(t => (t.id === meta.id ? {...t, ...meta} : t)) : [...s.tabs, meta];
  while (tabs.length > MAX_TABS) { const drop = tabs.find(t => t.id !== meta.id); unsubscribe(drop.id); tabs = tabs.filter(t => t !== drop); } // oldest tab closes
  persist(tabs);
  txStore.set({tabs, selected: meta.id});
  if (!s.data[meta.id] || s.data[meta.id].status === 'error' || s.data[meta.id].status === 'notfound') loadTail(meta.id); else subscribe(meta.id);
}
export function selectTranscript(id) { txStore.set({selected: id}); const d = txStore.get().data[id]; if (!d) loadTail(id); else subscribe(id); }
export function deselectTranscript() { if (txStore.get().selected) txStore.set({selected: null}); }
export function closeTranscript(id) {
  unsubscribe(id);
  const s = txStore.get(), tabs = s.tabs.filter(t => t.id !== id), data = {...s.data};
  delete data[id];
  persist(tabs);
  txStore.set({tabs, data, selected: s.selected === id ? null : s.selected});
}
// Kept for compatibility: reconnect resumes from the last offset via setTranscriptSender, so no reload is needed.
export function reloadOpenTranscripts() {}
