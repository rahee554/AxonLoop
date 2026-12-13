// Realtime transport: WebSocket at /ws (token sent in the first message, never in the URL), with the existing
// SSE endpoint as fallback when the WebSocket cannot be established. Reconnects with backoff.
import {useEffect} from 'react';
import {store, applySnapshot, applyEvent} from '../store.js';
import {bootstrap, getToken, api, BASE} from '../api.js';
import {loadXterm, loadFiles, notify} from '../actions.js';
import {setTranscriptSender, applyTranscriptAppend, applyTranscriptError, reloadOpenTranscripts} from '../transcripts.js';

const WS_OPEN_TIMEOUT = 4000;

export function useWorkspaceSocket() {
  useEffect(() => {
    let disposed = false, ws = null, es = null, retry = null, attempt = 0, wsFailures = 0;
    const setConn = (connection, transport) => store.set({connection, transport: transport === undefined ? store.get().transport : transport});
    const packet = raw => {
      let p; try { p = JSON.parse(raw); } catch { return; } // malformed packet ignored
      if (p && p.type === 'transcript-append') return applyTranscriptAppend(p.data && p.data.id ? p.data : p);
      if (p && p.type === 'transcript-error') return applyTranscriptError(p.data && p.data.id ? p.data : p);
      if (p && p.type === 'transcript-subscribed') return;
      if (p && p.type === 'changed') return refreshSoon(); // the server saw the session list change
      if (p && p.type === 'chat-delta') { // streamed reply text for a transcript; shown until the final message is appended
        const cur = store.get().streams || {};
        return store.set({streams: {...cur, [p.id]: (cur[p.id] || '') + (p.text || '')}});
      }
      if (p && p.type === 'chat-queue') { // messages waiting for the session to go idle
        const q = {...(store.get().queues || {})};
        q[p.id] = p.pending || 0;
        return store.set({queues: q});
      }
      if (p && p.type === 'chat-done') {
        const cur = {...(store.get().streams || {})};
        delete cur[p.id];
        if (p.error) { // a run that failed before Claude Code wrote the message: drop its "sending" bubble
          const ob = store.get().outbox || {};
          store.set({streams: cur, streamError: {id: p.id, error: p.error}, outbox: {...ob, [p.id]: (ob[p.id] || []).filter(x => x.status !== 'sending')}});
        }
        else store.set({streams: cur});
        return;
      }
      applyEvent(p);
    };
    let pollTimer = null, refreshTimer = null;
    // Coalesce bursts of "changed" signals into one state read.
    const refreshSoon = () => { if (refreshTimer) return; refreshTimer = setTimeout(async () => { refreshTimer = null; try { applySnapshot(await api('state')); } catch { /* next signal */ } }, 300); };
    const closeAll = () => { setTranscriptSender(null); clearInterval(pollTimer); pollTimer = null; if (ws) { ws.onclose = null; try { ws.close(); } catch { /* ignore */ } ws = null; } if (es) { es.close(); es = null; } };
    // Hub mode: no WebSocket or event stream is served, so refresh the snapshot every 2 s instead of reconnecting forever.
    const startPolling = () => {
      setConn('connected', 'poll');
      pollTimer = setInterval(async () => { try { applySnapshot(await api('state')); } catch { /* next tick */ } }, 2000);
    };
    const schedule = ms => { clearTimeout(retry); if (!disposed) retry = setTimeout(connect, ms); };

    function openSse() {
      // Existing endpoint and behaviour unchanged (token query is the server contract for EventSource).
      es = new EventSource(BASE + '/api/events?token=' + encodeURIComponent(getToken()));
      es.onopen = () => { attempt = 0; setConn('connected', 'sse'); };
      es.onerror = () => { closeAll(); startPolling(); };
      es.addEventListener('update', e => packet(e.data));
    }
    function openWs() {
      let opened = false;
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      try { ws = new WebSocket(proto + '//' + location.host + BASE + '/ws'); } catch { wsFailures++; return openSse(); }
      const timer = setTimeout(() => { if (!opened) { wsFailures++; closeAll(); openSse(); } }, WS_OPEN_TIMEOUT);
      ws.onopen = () => { opened = true; clearTimeout(timer); ws.send(JSON.stringify({type: 'auth', token: getToken()})); };
      ws.onmessage = e => {
        if (typeof e.data !== 'string') return;
        if (store.get().connection !== 'connected') {
          attempt = 0; wsFailures = 0; setConn('connected', 'ws');
          const sock = ws; setTranscriptSender(p => { if (sock && sock.readyState === 1) sock.send(JSON.stringify(p)); }); // authenticated: (re)subscribe open transcripts
          reloadOpenTranscripts();
        }
        packet(e.data);
      };
      ws.onclose = ev => {
        clearTimeout(timer); ws = null; setTranscriptSender(null);
        if (disposed) return;
        if (!opened) { wsFailures++; openSse(); return; } // upgrade refused: fall back to SSE now
        setConn('reconnecting');
        schedule(ev.code === 4401 ? 1000 : Math.min(15000, 1000 * 2 ** attempt++)); // 4401: token rotated; re-bootstrap
      };
    }
    async function connect() {
      if (disposed) return;
      closeAll();
      try {
        applySnapshot(await bootstrap());
        if (disposed) return;
        if (typeof WebSocket !== 'undefined' && wsFailures < 3) openWs(); else openSse();
        loadFiles();
        loadXterm();
        const approvals = await api('approvals');
        if (Array.isArray(approvals)) store.set({approvals});
      } catch (e) {
        setConn('offline'); notify(e.message);
        schedule(Math.min(15000, 2000 * 2 ** attempt++));
      }
    }
    connect();
    return () => { disposed = true; clearTimeout(retry); closeAll(); };
  }, []);
}
