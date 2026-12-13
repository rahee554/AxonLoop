// Runner: a session chat in the style of a workspace conversation.
// One header row (state pill, model, Start/Stop), one transcript column, a composer at the bottom,
// and the raw log folded under a disclosure. The DOM is built once and updated in place.
import { h } from '../core/dom.js';
import { post } from '../core/api.js';
import { tryJson, str } from '../components/headerbar.js';
import { toast } from '../components/toast.js';

const POLL_MS = 2000;
const rp = { root: null, timer: 0, running: null, model: '', missing: {}, logSig: '', chatSig: '', pending: [], busy: false, logOpen: false, follow: true };
const el = {};

const notFound = (what) => h('p', { class: 'muted small' }, `${what} is not available on this dashboard server yet (HTTP 404).`);

function logLines(data) {
  if (Array.isArray(data)) return data.map(String);
  if (Array.isArray(data?.lines)) return data.lines.map((l) => (typeof l === 'string' ? l : JSON.stringify(l)));
  if (typeof data?.text === 'string') return data.text.split('\n');
  return [];
}

function chatItems(data) {
  const list = Array.isArray(data) ? data : Array.isArray(data?.messages) ? data.messages : [];
  return list.filter((m) => m && typeof m.text === 'string');
}

const fmtTime = (ts) => {
  if (!ts) return '';
  const d = new Date(ts > 1e12 ? ts : ts * 1000);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

// ---- markdown-lite: builds DOM nodes only (text nodes), never innerHTML ----
function inline(text) {
  const out = [];
  const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    out.push(tok[0] === '`' ? h('code', { class: 'rc-code' }, tok.slice(1, -1)) : h('strong', {}, tok.slice(2, -2)));
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function markdown(text) {
  const nodes = [];
  const parts = String(text).split(/```/);
  parts.forEach((part, i) => {
    if (i % 2 === 1) {
      const body = part.replace(/^[\w+-]*\n/, '').replace(/\n$/, '');
      nodes.push(h('pre', { class: 'rc-pre mono' }, h('code', {}, body)));
      return;
    }
    part.split(/\n{2,}/).map((p) => p.replace(/^\n+|\n+$/g, '')).filter(Boolean).forEach((p) => {
      const lines = p.split('\n');
      const kids = [];
      lines.forEach((ln, j) => { if (j) kids.push(h('br', {})); kids.push(...inline(ln)); });
      nodes.push(h('p', {}, ...kids));
    });
  });
  return nodes;
}

// ---- rendering ----
function row(m, queued) {
  const role = ['owner', 'user', 'agent', 'subagent', 'tool', 'system'].includes(m.role) ? m.role : 'system';
  const time = fmtTime(m.ts);
  if (role === 'tool' || role === 'subagent' || role === 'system') {
    const tag = { tool: 'Tool', subagent: 'Sub-agent', system: '' }[role];
    return h('li', { class: `rc-activity rc-${role}` },
      tag ? h('span', { class: 'rc-tag' }, tag) : null,
      h('span', { class: 'rc-activity-text' }, m.text),
      time ? h('time', { class: 'rc-time' }, time) : null);
  }
  const mine = role === 'owner' || role === 'user';
  return h('li', { class: ['rc-msg', mine ? 'rc-owner' : 'rc-agent'] },
    h('div', { class: 'rc-bubble' }, ...(mine ? [h('p', { class: 'rc-plain' }, m.text)] : markdown(m.text))),
    h('div', { class: 'rc-meta' },
      h('span', {}, mine ? 'You' : 'Agent'),
      time ? h('time', { class: 'rc-time' }, time) : null,
      queued ? h('span', { class: 'rc-queued' }, 'queued') : null));
}

function renderState() {
  const r = rp.running;
  const label = r === null ? 'Unknown' : r ? 'Running' : 'Stopped';
  el.pill.replaceChildren(
    h('span', { class: ['rc-dot', r ? 'on' : ''], 'aria-hidden': 'true' }),
    h('span', {}, label),
    rp.model ? h('span', { class: 'rc-model' }, rp.model) : null);
  el.pill.title = rp.missing.runner ? 'Runner status endpoint not available; showing the last known state.' : `Runner ${label.toLowerCase()}`;
  const startMode = r !== true;
  el.toggle.textContent = startMode ? 'Start' : 'Stop';
  el.toggle.className = `btn sm ${startMode ? 'btn-primary' : 'btn-danger'}`;
  el.toggle.setAttribute('aria-label', startMode ? 'Start the runner session' : 'Stop the runner session');
  el.toggle.disabled = rp.busy;
  el.stoppedNote.hidden = r !== false;
}

function renderLog(data, status) {
  if (status === 404) { el.log.replaceChildren(notFound('The runner log')); rp.logSig = ''; return; }
  const lines = logLines(data);
  const sig = lines.join('\n');
  if (sig === rp.logSig) return;
  rp.logSig = sig;
  const stick = el.log.scrollHeight - el.log.scrollTop - el.log.clientHeight < 40;
  el.log.replaceChildren(lines.length ? h('pre', { class: 'mono runner-log-pre' }, sig) : h('p', { class: 'muted small' }, 'No log output yet.'));
  if (stick) el.log.scrollTop = el.log.scrollHeight;
}

function renderChat(data, status) {
  if (status === 404) {
    if (rp.chatSig !== '404') el.chat.replaceChildren(h('li', { class: 'rc-empty' }, notFound('Runner chat')));
    rp.chatSig = '404';
    return;
  }
  if (!data && status !== 200) return; // transient failure: keep what is on screen
  const items = chatItems(data);
  rp.pending = rp.pending.filter((p) => !items.some((m) => (m.role === 'owner' || m.role === 'user') && m.text === p.text));
  const last = items[items.length - 1];
  const sig = `${items.length}|${last ? `${last.ts}|${last.role}|${last.text.length}` : ''}|${rp.pending.length}`;
  if (sig === rp.chatSig) return;
  rp.chatSig = sig;
  const nodes = [...items.map((m) => row(m)), ...rp.pending.map((m) => row(m, true))];
  el.chat.replaceChildren(...(nodes.length ? nodes : [h('li', { class: 'rc-empty muted small' }, 'No messages yet. Write to the agent below.')]));
  // Follow the newest text unless the owner has scrolled up to read earlier messages.
  if (rp.follow) el.chat.scrollTop = el.chat.scrollHeight;
}

async function poll() {
  if (!rp.root?.isConnected) { clearInterval(rp.timer); rp.timer = 0; return; }
  if (document.hidden) return;
  const reqs = [tryJson('/api/runner'), tryJson('/api/runner/chat')];
  if (rp.logOpen) reqs.push(tryJson('/api/runner/log?lines=200'));
  const [run, chat, log] = await Promise.all(reqs);
  rp.missing.runner = !run.ok;
  if (run.ok) {
    const d = run.data || {};
    rp.running = !!(d.running ?? d.session?.alive ?? d.state === 'running');
    rp.model = str(d.session?.model) || str(d.model);
  }
  renderState();
  renderChat(chat.data, chat.status);
  if (log) renderLog(log.data, log.status);
}

async function control() {
  const action = rp.running === true ? 'stop' : 'start';
  rp.busy = true;
  renderState();
  try {
    await post(`/api/runner/${action}`, {});
    toast(action === 'start' ? 'Session starting' : 'Session stopping', 'success');
  } catch (err) {
    toast(/HTTP 404/.test(err.message) ? `Cannot ${action} the runner: endpoint not available.` : err.message, 'error');
  } finally {
    rp.busy = false;
    await poll();
  }
}

async function send(e) {
  e.preventDefault();
  const text = el.input.value.trim();
  if (!text || el.send.disabled) return;
  el.send.disabled = true;
  try {
    await post('/api/runner/message', { text });
    rp.pending.push({ role: 'owner', text, ts: Date.now() });
    el.input.value = '';
    el.status.textContent = '';
    rp.chatSig = '';
    rp.follow = true;
    el.chat.scrollTop = el.chat.scrollHeight;
    await poll();
    el.chat.scrollTop = el.chat.scrollHeight;
  } catch (err) {
    el.status.textContent = /HTTP 404/.test(err.message) ? 'Chat is not available on this dashboard server yet (HTTP 404).' : `Not sent: ${err.message}`;
  } finally {
    el.send.disabled = false;
    el.input.focus();
  }
}

function build() {
  el.pill = h('span', { class: 'rc-pill', role: 'status' });
  el.toggle = h('button', { type: 'button', class: 'btn btn-primary sm', onClick: control }, 'Start');
  el.chat = h('ol', { class: 'rc-list', role: 'log', 'aria-live': 'polite', 'aria-label': 'Runner session transcript', tabindex: 0 });
  // Keep following only while the owner is near the bottom; scrolling up pauses auto-scroll until they return.
  el.chat.addEventListener('scroll', () => { if (!el.chat.isConnected || !el.chat.clientHeight) return; rp.follow = el.chat.scrollHeight - el.chat.scrollTop - el.chat.clientHeight < 60; rp.chatScroll = el.chat.scrollTop; }, { passive: true });
  el.stoppedNote = h('p', { class: 'rc-stopped muted small' }, 'Session stopped: messages will start it');
  el.input = h('textarea', { class: 'input rc-input', rows: 2, 'aria-label': 'Message to the runner session', placeholder: 'Message the agent (Enter to send, Shift+Enter for a new line)', 'data-key': 'runner-chat-input' });
  el.input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) send(e); });
  el.send = h('button', { type: 'submit', class: 'btn btn-primary', 'aria-label': 'Send message' }, 'Send');
  el.status = h('p', { class: 'muted small rc-status', role: 'status' });
  el.log = h('div', { class: 'runner-log', role: 'log', 'aria-label': 'Runner log, last 200 lines', tabindex: 0 });
  const details = h('details', { class: 'rc-rawlog' }, h('summary', {}, 'Raw log'), el.log);
  details.addEventListener('toggle', () => { rp.logOpen = details.open; if (details.open) { rp.logSig = ''; poll(); } });
  rp.root = h('div', { class: 'page rc-page' },
    h('div', { class: 'rc-head' }, h('h1', { class: 'rc-title' }, 'Runner'), el.pill, h('span', { class: 'rc-spacer' }), el.toggle),
    h('div', { class: 'rc-column' },
      el.chat,
      h('form', { class: 'rc-composer', onSubmit: send }, el.stoppedNote, h('div', { class: 'rc-compose-row' }, el.input, el.send), el.status),
      details));
}

export default function runner(ctx) {
  if (!rp.root) build();
  if (rp.running === null && ctx.state.runner) rp.running = !!ctx.state.runner.running;
  renderState();
  if (!rp.timer) {
    rp.timer = setInterval(poll, POLL_MS);
    setTimeout(poll, 0);
  }
  // The shell re-attaches this same node on every live update, and the browser resets the scroll of re-attached nodes to the top:
  // put the chat (and log) back where the owner left them.
  requestAnimationFrame(() => {
    if (!el.chat?.isConnected) return;
    el.chat.scrollTop = rp.follow ? el.chat.scrollHeight : (rp.chatScroll || 0);
    if (el.log?.isConnected && rp.logStick !== false) el.log.scrollTop = el.log.scrollHeight;
  });
  return rp.root;
}
