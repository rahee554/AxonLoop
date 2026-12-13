// Agent hierarchy: session -> agents -> nested subagents. Children wrap into a grid on a rail; finished ones fold.
import { h } from '../core/dom.js';
import { icon } from './icons.js';
import { modelChip, runtimeChip } from './badges.js';
import { segmented, empty, dl, copyText } from './ui.js';
import { runtimeOf, MODELS } from '../core/model.js';
import { ago, duration, shortId, plural, dateTime, toMs } from '../core/format.js';

const STATUS_TEXT = { running: 'Running', unconfirmed: 'No recent signal', stopped: 'Finished', interrupted: 'Interrupted' };
const HOUR_MS = 3600e3;
const isLive = (a) => a.display_status === 'running' || a.display_status === 'unconfirmed';

/** Running per model tier against the configured quotas, as small bars. */
export function tierStrip(s, d) {
  const lim = s.policy?.limits || s.stats?.limits || {};
  const live = {};
  for (const a of d.running) if (a.configured_model) live[a.configured_model] = (live[a.configured_model] || 0) + 1;
  const total = d.running.length;
  const bar = (label, n, max, cls) => {
    const fill = h('span', { class: 'tier-fill' });
    fill.style.width = `${max ? Math.min(100, Math.round((n / max) * 100)) : 0}%`;
    return h('li', { class: ['tier', cls, max && n > max && 'is-over'] },
      h('div', { class: 'tier-top' }, h('span', { class: 'tier-label' }, label), h('span', { class: 'tier-value' }, `${n}`, h('span', { class: 'muted' }, ` / ${max ?? '—'}`))),
      h('div', { class: 'tier-track', role: 'meter', 'aria-valuemin': 0, 'aria-valuemax': max || 0, 'aria-valuenow': n, 'aria-label': `${label}: ${n} running of ${max ?? 'unlimited'}` }, fill));
  };
  return h('ul', { class: 'tier-strip', 'aria-label': 'Running agents per model tier against quotas' },
    bar('All agents', total, lim.total, 'tier-all'),
    MODELS.map((m) => bar(`${m[0].toUpperCase()}${m.slice(1)}`, live[m] || 0, lim.models?.[m], `tier-${m}`)));
}

function tierChips(agents) {
  const n = {};
  for (const a of agents) if (a.configured_model) n[a.configured_model] = (n[a.configured_model] || 0) + 1;
  const list = MODELS.filter((m) => n[m]);
  return list.length ? h('span', { class: 'asess-tiers', 'aria-label': list.map((m) => `${n[m]} ${m} running`).join(', ') },
    list.map((m) => h('span', { class: `chip model-${m}` }, `${n[m]} ${m}`))) : null;
}

const isFinished = (a) => !isLive(a);
const agentTitle = (a) => a.label || a.type || 'agent';
const sessionStatus = (x) => x.display_status || x.status || 'ended';
const SESSION_STATUS = { running: 'Running', idle: 'Idle', observed: 'Ended', stopped: 'Ended', ended: 'Ended' };

/** The runner's session: tagged kind 'runner', else the newest running session started after the runner. */
function runnerSessionId(s) {
  const r = s.runner || {};
  const sessions = s.live?.sessions || [];
  const tagged = sessions.filter((x) => x.kind === 'runner').sort((a, b) => (toMs(b.started) || 0) - (toMs(a.started) || 0))[0];
  if (tagged) return tagged.id;
  if (!r.running) return null;
  const since = (toMs(r.started) || 0) - 5000;
  return sessions.filter((x) => x.status === 'running' && (toMs(x.started) || 0) >= since)
    .sort((a, b) => (toMs(b.started) || 0) - (toMs(a.started) || 0))[0]?.id || null;
}

function buildSessions(s) {
  const live = s.live || {};
  const runnerId = runnerSessionId(s);
  const map = new Map((live.sessions || []).map((x) => [x.id, { ...x, agents: [] }]));
  for (const a of live.agents || []) {
    if (!map.has(a.session_id)) map.set(a.session_id, { id: a.session_id, status: 'ended', started: a.started, updated: a.updated, agents: [] });
    map.get(a.session_id).agents.push(a);
  }
  const order = (a, b) => Number(isLive(b)) - Number(isLive(a)) || (toMs(a.started) || 0) - (toMs(b.started) || 0);
  const list = [...map.values()];
  for (const x of list) {
    const ids = new Set(x.agents.map((a) => a.id));
    x.kids = new Map();
    for (const a of x.agents) {
      const p = a.parent && ids.has(a.parent) && a.parent !== a.id ? a.parent : '';
      (x.kids.get(p) || x.kids.set(p, []).get(p)).push(a);
    }
    for (const v of x.kids.values()) v.sort(order);
    x.running = x.agents.filter(isLive).length;
    x.isRunner = x.id === runnerId;
    x.kind = x.isRunner ? 'runner' : x.kind || (runtimeOf(x.id) === 'codex' ? 'codex' : 'interactive');
    const st = sessionStatus(x);
    // Active: a session with running agents, or a running session that has agents. The runner counts only while
    // its session is actually running; an ended runner stays listed under History instead of inflating the count.
    x.active = x.running > 0 || (st === 'running' && (x.agents.length > 0 || x.isRunner));
  }
  list.sort((a, b) => Number(b.isRunner) - Number(a.isRunner) || b.running - a.running || (toMs(b.updated) || 0) - (toMs(a.updated) || 0));
  return list;
}

/** True when the agent or anything below it is still running (such branches are never folded). */
function liveBranch(x, a) {
  return isLive(a) || (x.kids.get(a.id) || []).some((c) => liveBranch(x, c));
}

function agentCard(a, x, ctx, ui) {
  const kids = x.kids.get(a.id) || [];
  const st = a.display_status || a.status;
  const key = `${a.session_id}/${a.id}`;
  const selected = ui.sel === key;
  const sub = a.label && a.type ? a.type : null;
  const meta = [sub || (a.label ? null : STATUS_TEXT[st] || st), duration(a.elapsed_seconds) || '0s', kids.length ? plural(kids.length, 'sub') : null].filter(Boolean);
  return h('button', {
    type: 'button', class: ['anode', `as-${st}`, selected && 'is-selected'], 'data-key': `anode-${a.id}`, 'aria-pressed': String(selected),
    title: `${agentTitle(a)}${sub ? ` (${sub})` : ''} · ${STATUS_TEXT[st] || st}${a.tool ? ` · last tool ${a.tool}` : ''}`,
    'aria-label': `${agentTitle(a)}${sub ? `, ${sub}` : ''}, ${STATUS_TEXT[st] || st}${a.configured_model ? `, ${a.configured_model}` : ''}, ${plural(kids.length, 'subagent')}`,
    onClick: () => { ui.sel = selected ? null : key; ctx.rerender(); },
  },
  h('span', { class: 'anode-top' }, h('span', { class: `live-dot ${st}`, 'aria-hidden': 'true' }), h('span', { class: 'anode-name' }, agentTitle(a))),
  h('span', { class: 'anode-meta' }, modelChip(a.configured_model), h('span', { class: 'anode-meta-text' }, meta.join(' · '))));
}

/** Children of `parentId` as a responsive grid on a rail; finished leaves fold into one expandable chip. */
function group(x, parentId, ctx, ui) {
  const kids = x.kids.get(parentId) || [];
  if (!kids.length) return null;
  const gkey = `${x.id}/${parentId || 'root'}`;
  const open = !!(ui.unfold ||= {})[gkey];
  const shown = kids.filter((a) => open || liveBranch(x, a));
  const finishedCount = kids.filter((a) => !liveBranch(x, a)).length;
  const item = (a) => {
    const nested = group(x, a.id, ctx, ui);
    return h('li', { class: ['agrid-item', nested && 'has-kids'] }, agentCard(a, x, ctx, ui), nested);
  };
  const chip = finishedCount ? h('button', {
    type: 'button', class: ['fold-chip', open && 'is-open'], 'aria-expanded': String(open), 'data-key': `fold-${gkey}`,
    onClick: () => { ui.unfold[gkey] = !open; ctx.rerender(); },
  }, icon('chevron', { size: 13 }), open ? `Hide ${finishedCount} finished` : `${finishedCount} finished`) : null;
  return h('div', { class: 'agroup' },
    shown.length ? h('ul', { class: 'agrid' }, shown.map(item)) : null,
    chip ? h('div', { class: 'agroup-foot' }, chip, !shown.length && !open ? h('span', { class: 'muted small' }, 'Nothing running here.') : null) : null);
}

function details(s, ui, ctx) {
  if (!ui.sel) return null;
  const cut = ui.sel.lastIndexOf('/');
  const [sid, aid] = [ui.sel.slice(0, cut), ui.sel.slice(cut + 1)];
  const all = s.live?.agents || [];
  const a = all.find((x) => x.session_id === sid && x.id === aid);
  if (!a) return null;
  const kids = all.filter((x) => x.session_id === sid && x.parent === a.id);
  const parent = a.parent ? all.find((x) => x.session_id === sid && x.id === a.parent) : null;
  return h('aside', { class: 'adetail', 'aria-label': 'Agent details' },
    h('div', { class: 'row gap-s wrap' }, h('span', { class: `live-dot ${a.display_status}`, 'aria-hidden': 'true' }), h('strong', { class: 'adetail-title' }, agentTitle(a)),
      modelChip(a.configured_model), runtimeChip(runtimeOf(a.session_id)), h('span', { class: 'spacer' }),
      h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': 'Close agent details', onClick: () => { ui.sel = null; ctx.rerender(); } }, icon('x', { size: 14 }))),
    dl([
      ['Type', a.type || '—'],
      ['Status', STATUS_TEXT[a.display_status] || a.display_status],
      ['Elapsed', duration(a.elapsed_seconds) || '0s'],
      ['Last tool', a.tool ? h('code', {}, a.tool) : '—'],
      ['Started', dateTime(a.started)], ['Last signal', ago(a.updated)],
      ['Spawned by', parent ? agentTitle(parent) : 'Main session'],
      ['Subagents', kids.length ? kids.map(agentTitle).join(', ') : 'None'],
      ['Agent id', h('span', { class: 'mono small' }, a.id)], ['Session', h('span', { class: 'mono small' }, a.session_id)],
    ]));
}

function sessionBlock(x, s, ctx, ui, { defaultCollapsed = false } = {}) {
  const collapsed = ui.collapsed[x.id] ?? defaultCollapsed;
  const st = sessionStatus(x);
  const kindLabel = x.isRunner ? `Runner · cycle ${s.runner?.cycles || 1}` : x.kind === 'codex' ? 'Codex' : 'Interactive';
  const statusText = x.running ? `${x.running} running` : SESSION_STATUS[st] || st;
  const toggle = h('button', {
    type: 'button', class: 'asess-toggle', 'aria-expanded': String(!collapsed), 'data-key': `asess-${x.id}`, title: `Session ${x.id}`,
    onClick: () => { ui.collapsed[x.id] = !collapsed; ctx.rerender(); },
  }, h('span', { class: 'asess-caret', 'aria-hidden': 'true' }, icon('chevron', { size: 16 })),
  h('span', { class: `live-dot ${x.running || st === 'running' ? 'running' : 'stopped'}`, 'aria-hidden': 'true' }),
  h('span', { class: 'asess-kind' }, kindLabel),
  h('span', { class: 'muted small asess-when', title: dateTime(x.started) }, `started ${ago(x.started)}`),
  h('span', { class: 'muted small' }, `· ${plural(x.agents.length, 'agent')}`),
  h('span', { class: 'spacer' }),
  tierChips(x.agents.filter(isLive)),
  h('span', { class: ['asess-status', `ss-${x.running ? 'running' : st}`] }, statusText));
  const copy = h('button', { type: 'button', class: 'icon-btn sm asess-copy', 'aria-label': `Copy session id ${x.id}`, title: `Copy session id ${x.id}`, onClick: () => copyText(x.id) }, icon('copy', { size: 13 }));
  const body = collapsed ? null : h('div', { class: 'asess-body' },
    x.agents.length ? group(x, '', ctx, ui) : h('p', { class: 'muted small' }, x.isRunner ? 'No subagents reported yet; the runner log on Overview shows what the session is doing.' : 'Main session only; no subagents reported.'));
  return h('section', { class: ['asess', x.running && 'is-live', st === 'idle' && !x.running && 'is-idle', x.isRunner && 'is-runner'] },
    h('div', { class: 'asess-head' }, toggle, copy), body);
}

export function agentHierarchy(s, d, ctx) {
  const ui = (ctx.ui.tree ||= { filter: 'active', collapsed: {} });
  if (!['active', 'hour', 'all'].includes(ui.filter)) ui.filter = 'active';
  const now = Date.now();
  const sessions = buildSessions(s);
  const inMain = (x) => ui.filter === 'all' || x.active || (ui.filter === 'hour' && now - (toMs(x.updated) || 0) <= HOUR_MS);
  const main = sessions.filter(inMain);
  const rest = sessions.filter((x) => !inMain(x));
  const filter = segmented('Show sessions', [
    { value: 'active', label: 'Active', count: sessions.filter((x) => x.active).length },
    { value: 'hour', label: 'Last hour' },
    { value: 'all', label: 'All', count: sessions.length },
  ], ui.filter, (v) => { ui.filter = v; ctx.rerender(); });

  const body = main.length ? h('div', { class: 'asessions' }, main.map((x) => sessionBlock(x, s, ctx, ui)))
    : empty('No agents running', 'No agents running. Start working from Overview.', 'agents',
      h('a', { class: 'btn sm btn-primary', href: '#/overview' }, icon('play', { size: 14 }), 'Go to Overview'));
  let history = null;
  if (rest.length) {
    history = h('details', { class: 'asess-history', open: !!ui.historyOpen },
      h('summary', {}, icon('history', { size: 15 }), `History (${rest.length})`, h('span', { class: 'muted small' }, 'ended, idle and agent-less sessions')),
      h('div', { class: 'asessions' }, rest.map((x) => sessionBlock(x, s, ctx, ui, { defaultCollapsed: true }))));
    history.addEventListener('toggle', () => { ui.historyOpen = history.open; });
  }
  return h('div', { class: 'stack' },
    tierStrip(s, d),
    h('div', { class: 'toolbar' }, filter),
    details(s, ui, ctx),
    body,
    history);
}
