// Two small external stores (no global state library):
//   app  - layout, selection, send state, toasts, dialogs, and the page's own action log
//   tx   - transcript data per open session (see transcripts.js)
// Components subscribe with useApp(selector) / useTx(selector). Selectors must return stable values (no new objects).
import {useSyncExternalStore} from 'react';

function createStore(initial) {
  let s = initial;
  const subs = new Set();
  return {
    get: () => s,
    set(patch) {
      s = {...s, ...(typeof patch === 'function' ? patch(s) : patch)};
      subs.forEach(fn => fn());
    },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }
  };
}

// Preferences are the only things kept in localStorage: layout and send mode. Never tokens, never chat text.
const KEY = 'nui-';
const load = (k, fallback) => {
  try { const v = localStorage.getItem(KEY + k); return v === null ? fallback : JSON.parse(v); } catch { return fallback; }
};
export const save = (k, v) => { try { localStorage.setItem(KEY + k, JSON.stringify(v)); } catch { /* storage unavailable */ } };

export const app = createStore({
  conn: 'connecting',         // connecting | live | poll | reconnecting | offline
  connNote: '',
  state: null,                // workspace state: projects, discovered, capabilities, resources
  usage: null,                // /api/usage (estimate from transcript token counts)
  overviews: {},              // projectId -> project/overview
  summaries: {},              // projectId -> axonloop/summary
  selected: null,             // selected transcript id (session chat)
  view: 'chat',               // 'chat' or a page id
  projectId: null,            // project shown in the rail and pages
  tabs: load('tabs', []),     // open session transcript ids
  leftOpen: load('left', true),
  rightOpen: load('right', true),
  bottomOpen: load('bottom', true),
  activityWide: load('wide', false),
  inspector: load('inspector', 'Agents'),
  theme: load('theme', 'dark'),
  sendMode: load('sendMode', 'queue'),
  streams: {},                // transcript id -> text streamed so far (chat-delta)
  queues: {},                 // transcript id -> messages waiting for the session to go idle (server)
  questions: {},              // transcript id -> [{qid, questions}] waiting for the user's answers (AskUserQuestion)
  outbox: {},                 // transcript id -> [{key, text, status}] sent from this page, not yet in the transcript
  streamError: null,
  toasts: [],
  dialog: null,               // {title, target, body, confirm, danger, render?, onConfirm}
  palette: false,
  log: [],                    // this page's actions, newest first (Activity page)
});

export const useApp = sel => useSyncExternalStore(app.subscribe, () => sel(app.get()));

let toastSeq = 0;
export function toast(text, kind = 'info') {
  const id = ++toastSeq;
  app.set(s => ({toasts: [...s.toasts, {id, text, kind}].slice(-4)}));
  setTimeout(() => app.set(s => ({toasts: s.toasts.filter(t => t.id !== id)})), kind === 'error' ? 6000 : 3500);
}

export function logAction(text, kind = 'action') {
  const time = new Date().toLocaleTimeString();
  app.set(s => ({log: [{time, text, kind}, ...s.log].slice(0, 200)}));
}

export function openDialog(spec) { app.set({dialog: spec}); }
export function closeDialog() { app.set({dialog: null}); }

export const tx = createStore({data: {}});
export const useTx = sel => useSyncExternalStore(tx.subscribe, () => sel(tx.get()));
