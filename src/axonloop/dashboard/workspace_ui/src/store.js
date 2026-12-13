// Small external store (useSyncExternalStore) + pure reducers for server packets.
import {useSyncExternalStore, useRef} from 'react';
import {ls, put, upsert, byRecency, arr} from './util.js';
import {loadLayout} from './layout/model.js';

const EMPTY_DISCOVERED = {projects: {status: 'pending', checkedAt: null, items: []}, processes: {status: 'pending', checkedAt: null, items: []},
  agents: {status: 'pending', checkedAt: null, items: []}};
const DISCOVERED_KEYS = ['projects', 'processes', 'agents'];
export const emptyData = () => ({projects: [], sessions: [], agents: [], terminals: [], resources: {}, capabilities: {}, discovered: EMPTY_DISCOVERED});

function initialState() {
  const vw = window.innerWidth, vh = window.innerHeight;
  return {data: emptyData(), layout: loadLayout(vw), vw, vh,
    selectedProject: ls('cw-project', null), selectedSession: ls('cw-session', null), selectedTerminal: ls('cw-terminal', null),
    // Discovered (Claude Code folders) starts hidden; a stored choice always wins.
    collapsed: {'disc:projects': true, ...ls('cw-collapse', {})},openChats: ls('cw-open-chats', null), connection: 'connecting', transport: null,
    drafts: ls('cw-drafts', {}), menu: null, dialog: null, toast: '', max: null, drawer: null, drag: null,
    files: [], relative: '', filePreview: null, query: '', approvals: [], model: 'sonnet', effort: 'medium', filter: ''};
}

function createStore(initial) {
  let state = initial;
  const subs = new Set();
  return {
    get: () => state,
    set(patch) { // object or (state) => object|null
      const p = typeof patch === 'function' ? patch(state) : patch;
      if (!p) return;
      state = {...state, ...p};
      subs.forEach(fn => fn());
    },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }
  };
}
export const store = createStore(initialState());

// useStore() -> whole state (re-renders on every change). useStore(sel) -> re-renders only when the selected value
// changes; arrays/objects returned by the selector are compared shallowly, so `s => [s.a, s.b]` is fine.
const shallowEq = (a, b) => {
  if (Object.is(a, b)) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every(k => Object.is(a[k], b[k]));
};
export function useStore(sel) {
  const last = useRef(null);
  const get = sel ? () => {
    const v = sel(store.get());
    if (last.current && shallowEq(last.current.v, v)) return last.current.v;
    last.current = {v};
    return v;
  } : store.get;
  return useSyncExternalStore(store.subscribe, get);
}

// Streaming text lives in its own store so a delta re-renders only the bubble that shows it.
export const streamStore = createStore({});
export const useStream = sessionId => useSyncExternalStore(streamStore.subscribe, () => streamStore.get()[sessionId] || '');

// Terminal output is not part of the snapshot (server keeps it in memory only). It is fetched per terminal with
// GET /api/terminal-output when the terminal is shown, then extended by 'terminal-data' events. While a fetch is in
// flight, events are buffered and merged without duplicating bytes the fetch already contained.
export const termStore = createStore({});
export const useTermOutput = id => useSyncExternalStore(termStore.subscribe, () => (id ? termStore.get()[id] || '' : ''));
const termState = {}; // id -> 'loading' | 'loaded'
const termBuf = {};
const SCROLLBACK = 120000;
export const termLoadState = id => termState[id];
export function termLoadStart(id) { termState[id] = 'loading'; termBuf[id] = ''; }
export function termLoadDone(id, fetched) {
  const buf = termBuf[id] || '';
  let k = buf.length; // longest prefix of the buffered events that the fetched text already ends with
  while (k > 0 && !fetched.endsWith(buf.slice(0, k))) k--;
  termState[id] = 'loaded'; delete termBuf[id];
  termStore.set({[id]: (fetched + buf.slice(k)).slice(-SCROLLBACK)});
}
export function termLoadFailed(id) { termState[id] = 'failed'; delete termBuf[id]; } // no automatic retry until the next snapshot
export function termClear(id) { if (termState[id] === 'loading') termBuf[id] = ''; termStore.set({[id]: ''}); }
// After a reconnect the in-memory copies may have missed bytes: mark everything for refetch.
export function termInvalidateAll() { for (const id in termState) delete termState[id]; for (const id in termBuf) delete termBuf[id]; }

// Frame batching: deltas and terminal output are queued and applied at most once per animation frame (with a timer
// fallback for background tabs, where requestAnimationFrame is paused).
let qDelta = {}, qTerm = {}, scheduled = false, raf = 0, timer = 0;
export function flushQueued() {
  if (!scheduled) return;
  scheduled = false; cancelAnimationFrame(raf); clearTimeout(timer);
  const deltas = qDelta, terms = qTerm; qDelta = {}; qTerm = {};
  if (Object.keys(deltas).length) {
    const cur = streamStore.get(), patch = {};
    for (const id in deltas) patch[id] = (cur[id] || '') + deltas[id];
    streamStore.set(patch);
  }
  const tp = {}, cur = termStore.get();
  for (const id in terms) {
    if (termState[id] === 'loaded') tp[id] = ((cur[id] || '') + terms[id]).slice(-SCROLLBACK);
    else if (termState[id] === 'loading') termBuf[id] += terms[id];
    // not loaded yet: ignored; the full output is fetched when the terminal is shown
  }
  if (Object.keys(tp).length) termStore.set(tp);
}
function schedule() {
  if (scheduled) return;
  scheduled = true;
  raf = requestAnimationFrame(flushQueued);
  timer = setTimeout(flushQueued, 250);
}

// A snapshot without `discovered` means the server does not provide discovery: show that explicitly, never "scanning".
const UNAVAILABLE = {status: 'unavailable', checkedAt: null, items: []};
function normaliseDiscovered(raw, prev, fromSnapshot) {
  const base = prev || EMPTY_DISCOVERED, out = {...base};
  // A live 'discovered' event carries only the parts that changed ({projects} | {processes} | {agents}); merge them.
  for (const k of DISCOVERED_KEYS) {
    if (raw && raw[k] && typeof raw[k] === 'object') out[k] = {...raw[k], items: arr(raw[k].items)};
    else if (fromSnapshot) out[k] = UNAVAILABLE;
  }
  return out;
}

export function applySnapshot(raw) {
  if (!raw || typeof raw !== 'object') return;
  const data = {...emptyData(), ...raw};
  for (const k of ['projects', 'sessions', 'agents', 'terminals']) data[k] = arr(data[k]);
  data.discovered = normaliseDiscovered(raw.discovered, EMPTY_DISCOVERED, true);
  // A snapshot is authoritative: drop queued deltas/output and replace the streaming text.
  qDelta = {}; qTerm = {}; scheduled = false; cancelAnimationFrame(raf); clearTimeout(timer);
  termInvalidateAll();
  const partial = data.partialText && typeof data.partialText === 'object' ? data.partialText : {};
  const cur = streamStore.get(), reset = {};
  for (const id of new Set([...Object.keys(cur), ...Object.keys(partial)])) reset[id] = String(partial[id] || '');
  streamStore.set(reset);
  store.set(s => {
    const p = data.projects.find(x => x.id === s.selectedProject) || data.projects[0], pid = p && p.id;
    const session = data.sessions.find(x => x.id === s.selectedSession && x.projectId === pid) || data.sessions.find(x => x.projectId === pid);
    const terminal = data.terminals.find(x => x.id === s.selectedTerminal && x.projectId === pid) || data.terminals.find(x => x.projectId === pid);
    const out = {data, selectedProject: pid || null, selectedSession: session ? session.id : null, selectedTerminal: terminal ? terminal.id : null,
      approvals: arr(data.pendingApprovals)};
    if (!Array.isArray(s.openChats)) { out.openChats = data.sessions.filter(x => !x.archived).sort(byRecency).slice(0, 6).map(x => x.id); put('cw-open-chats', out.openChats); }
    return out;
  });
}

// Packets have the same {type, data, seq} shape over WebSocket and SSE.
export function applyEvent(e) {
  const type = e && e.type, data = e && e.data;
  if (!data) return;
  if (type === 'snapshot') return applySnapshot(data);
  if (type === 'delta') { qDelta[data.sessionId] = (qDelta[data.sessionId] || '') + data.text; return schedule(); }
  if (type === 'terminal-data') { qTerm[data.id] = (qTerm[data.id] || '') + data.text; return schedule(); }
  flushQueued(); // keep ordering: queued deltas/output land before any other event
  store.set(s => {
    const d = s.data;
    if (type === 'message') {
      const sessions = d.sessions.map(x => (x.id === data.sessionId && !x.messages.some(m => m.id === data.message.id) ? {...x, messages: [...x.messages, data.message]} : x));
      return {data: {...d, sessions}};
    }
    if (type === 'approval') return {approvals: [...s.approvals.filter(a => a.id !== data.id), data]};
    if (type === 'approval-resolved') return {approvals: s.approvals.filter(a => a.id !== data.id)};
    if (type === 'discovered') return {data: {...d, discovered: normaliseDiscovered(data, d.discovered)}};
    const list = {project: 'projects', session: 'sessions', agent: 'agents', terminal: 'terminals'}[type];
    return list ? {data: {...d, [list]: upsert(d[list], data)}} : null;
  });
  // Clear the streaming bubble only after the final assistant message is in the transcript (no blank frame).
  if (type === 'message' && data.message && data.message.role === 'assistant') streamStore.set({[data.sessionId]: ''});
}
