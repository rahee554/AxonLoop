// Network layer: state fetch, token-authenticated POSTs and the SSE change feed.
let token = '';

/** Under the hub every project lives at /p/<key>/; standalone dashboards use the site root. */
export const BASE = (/^\/p\/[0-9a-f]{6,40}(?=\/)/.exec(location.pathname) || [''])[0];
export const inHub = BASE !== '';
/** Where to open another project: its hub path when served by the hub, else its own server. */
export const projectHref = (p) => (inHub && p.key ? `/p/${p.key}/` : p.url);

let lastSig = '';

/**
 * Fetch /api/state. `changed` is false when the payload matches the previous one, ignoring the
 * registry's per-request "updated" stamps, so callers can skip re-rendering 600+ tasks for nothing.
 */
export async function fetchState() {
  // A hung request must fail so the poll loop can retry instead of waiting forever.
  const res = await fetch(BASE + '/api/state', { cache: 'no-store', signal: AbortSignal.timeout(12000) });
  if (!res.ok) throw new Error(`Dashboard API returned HTTP ${res.status}`);
  const text = await res.text();
  const sig = text.replace(/"updated":\s*-?\d+(?:\.\d+)?/g, '');
  const changed = sig !== lastSig;
  lastSig = sig;
  const state = JSON.parse(text);
  token = state.token || '';
  return { state, changed };
}

function serverMessage(body) {
  const match = /<p>Message: ([\s\S]*?)<\/p>/.exec(body);
  if (!match) return '';
  // DOMParser never executes scripts; used only to decode HTML entities.
  return new DOMParser().parseFromString(match[1], 'text/html').body.textContent.trim();
}

export async function post(path, body) {
  const res = await fetch(path.startsWith('/') ? BASE + path : path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Project-Token': token },
    body: JSON.stringify(body),
  });
  if (res.ok) {
    // Endpoints answer with a CLI's stdout; treat non-JSON output as a plain success message.
    const text = await res.text();
    try { return text ? JSON.parse(text) : { ok: true }; } catch { return { ok: true, message: text.trim() }; }
  }
  if (res.status === 403) {
    throw new Error(`Request refused. Open the dashboard at http://127.0.0.1:${location.port} and reload to edit.`);
  }
  throw new Error(serverMessage(await res.text()) || `Request failed (HTTP ${res.status})`);
}

export async function getJson(path) {
  const res = await fetch(BASE + path, { cache: 'no-store', signal: AbortSignal.timeout(20000) });
  if (!res.ok) throw new Error(`Request failed (HTTP ${res.status})`);
  return res.json();
}

/** Apply a WebSocket delta to a state object; returns a new state (tasks are merged by id). */
export function applyDelta(state, delta) {
  const next = { ...state, ...(delta.set || {}) };
  if (delta.tasks) {
    const gone = new Set(delta.tasks.remove || []);
    const byId = new Map((delta.tasks.upsert || []).map((t) => [t.id, t]));
    const seen = new Set();
    const merged = state.tasks.filter((t) => !gone.has(t.id)).map((t) => { seen.add(t.id); return byId.get(t.id) || t; });
    for (const t of byId.values()) if (!seen.has(t.id)) merged.push(t);
    next.tasks = merged;
  }
  return next;
}

/**
 * Live updates: a WebSocket (/api/ws: full snapshot, then small deltas, resumable with ?since=seq) that reconnects with
 * backoff and falls back to the SSE change feed after three failed attempts, retrying the socket in the background.
 * onState(state) gets each new full state; onState(null) means "something changed, refetch" (SSE).
 * onStatus({ state: 'live' | 'reconnecting', transport: 'ws' | 'sse' }).
 */
export function connectLive({ onState, onStatus }) {
  let ws = null; let attempts = 0; let timer = 0; let sse = null; let since = -1; let epoch = ''; let state = null; let lastRx = 0; let opened = false;
  const wsUrl = () => `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${BASE}/api/ws${since >= 0 && epoch ? `?since=${since}&epoch=${epoch}` : ''}`;
  const stopSse = () => { if (sse) { sse(); sse = null; } };
  const startSse = () => {
    if (sse) return;
    sse = watch(() => onState(null), (st) => onStatus({ state: st === 'live' ? 'live' : 'reconnecting', transport: 'sse' }));
  };
  const retry = () => {
    clearTimeout(timer);
    if (attempts >= 3) startSse();
    const delay = Math.min(attempts >= 3 ? 30000 : 15000, 1000 * 2 ** Math.min(attempts, 5)) + Math.random() * 500;
    attempts += 1;
    timer = setTimeout(open, delay);
  };
  function open() {
    if (!('WebSocket' in window)) { startSse(); return; }
    opened = false;
    try { ws = new WebSocket(wsUrl()); } catch { retry(); return; }
    const mine = ws;
    mine.onopen = () => { opened = true; attempts = 0; lastRx = Date.now(); stopSse(); onStatus({ state: 'live', transport: 'ws' }); };
    mine.onmessage = (ev) => {
      lastRx = Date.now();
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.epoch) epoch = msg.epoch;
      if (msg.type === 'snapshot') { state = msg.state; since = msg.seq; token = state.token || token; onState(state); }
      else if (msg.type === 'delta' && state) { state = applyDelta(state, msg); since = msg.seq; onState(state); }
      else if (msg.type === 'hello') since = msg.seq;
    };
    mine.onclose = () => {
      if (ws !== mine) return;
      ws = null;
      onStatus({ state: 'reconnecting', transport: sse ? 'sse' : 'ws' });
      retry();
    };
    mine.onerror = () => { try { mine.close(); } catch { /* already closed */ } };
  }
  // The server pings every 20 s (browsers answer on their own); this also detects a silently dead link.
  setInterval(() => {
    if (!ws || ws.readyState !== 1) return;
    if (Date.now() - lastRx > 70000) { ws.close(); return; }
    try { ws.send('{"type":"ping"}'); } catch { /* closing */ }
  }, 25000);
  open();
  return () => { clearTimeout(timer); stopSse(); if (ws) ws.close(); };
}

/** Subscribe to change pings. onStatus receives 'live' | 'reconnecting'. Returns a disconnect function. */
export function watch(onChange, onStatus) {
  if (!('EventSource' in window)) { onStatus('reconnecting'); return () => {}; }
  const source = new EventSource(BASE + '/api/events');
  source.onopen = () => onStatus('live');
  source.onmessage = () => { onStatus('live'); onChange(); };
  source.onerror = () => onStatus('reconnecting');
  return () => source.close();
}
