// Project switcher: top-bar combobox listing every AxonLoop project on this machine (Ctrl/Cmd+K).
// Each project serves its own dashboard on its own port, so localStorage is per project; the recent list
// travels with the navigation in the URL hash and is merged on arrival.
import { h, $ } from '../core/dom.js';
import { icon } from './icons.js';
import { shortPath } from '../core/format.js';
import { inHub, projectHref } from '../core/api.js';

const RECENT_KEY = 'axonloop-recent-projects';
const RECENT_MAX = 5;
const sw = { open: false, q: '', active: 0, items: [], state: null, deps: null, busy: null };

function readRecent() {
  try {
    const v = JSON.parse(localStorage.getItem(RECENT_KEY) || '[]');
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : [];
  } catch { return []; }
}
function writeRecent(list) {
  const uniq = [...new Set(list)].slice(0, RECENT_MAX + 1);
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(uniq)); } catch { /* storage may be blocked */ }
  return uniq;
}
export function rememberProject(root) { if (root) writeRecent([root, ...readRecent()]); }

/** Navigate to another project's dashboard, carrying the recent list across origins. */
function go(url, root) {
  const list = writeRecent([root, sw.state?.root, ...readRecent()].filter(Boolean));
  const target = new URL(url, location.href);
  target.hash = `#/overview?recent=${encodeURIComponent(JSON.stringify(list))}`;
  location.href = target.href;
}

/** Open (or start, then open) a project's dashboard in this tab. */
export async function openProject(p, { post, toast }) {
  if (p.current) return;
  if (inHub && p.key) { go(projectHref(p), p.root); return; }  // the hub starts it on demand
  if (p.online && p.url) { go(p.url, p.root); return; }
  if (sw.busy) return;
  sw.busy = p.root;
  toast(`Starting the ${p.name} dashboard…`, 'info');
  try {
    const res = await post('/api/projects/open', { root: p.root });
    if (!res?.url) throw new Error('The dashboard did not report its address');
    toast(`Opening ${p.name}`, 'success', 1500);
    go(res.url, p.root);
  } catch (err) {
    toast(`Could not start ${p.name}: ${err.message}`, 'error');
  } finally {
    sw.busy = null;
  }
}

export function modeBadge(mode) {
  const m = mode || 'standard';
  return h('span', { class: ['mode-badge', `mode-${m}`], title: `${m} mode` }, m === 'autonomous' ? icon('bolt', { size: 12 }) : null, m);
}

export function progressBar(p) {
  const pr = p.summary?.progress || { done: 0, total: 0, percent: 0 };
  const fill = h('span', { class: 'pbar-fill' });
  fill.style.width = `${Math.max(0, Math.min(100, pr.percent || 0))}%`;
  return h('span', { class: 'pbar', title: `${pr.done} of ${pr.total} done` },
    h('span', { class: 'pbar-track', 'aria-hidden': 'true' }, fill), h('span', { class: 'pbar-value' }, `${pr.percent || 0}%`));
}

export function countChips(p) {
  const c = p.summary?.counts;
  if (!c) return h('span', { class: 'muted small' }, '—');
  const chip = (k, label) => (c[k] ? h('span', { class: `count-chip st-${k}`, title: `${c[k]} ${label}` }, h('span', { class: 'dot', 'aria-hidden': 'true' }), c[k]) : null);
  const kids = [chip('running', 'running'), chip('review', 'in review'), chip('blocked', 'blocked')].filter(Boolean);
  return h('span', { class: 'count-chips' }, kids.length ? kids : h('span', { class: 'muted small' }, 'idle'));
}

/** Compact engine label: "0.6.8", "pin 0.6.7 · engine 0.6.8" when they differ, "0.5 legacy" when the project has no pin or reports no engine. */
export function engineLabel(p) {
  const pin = p.pinned || '';
  const eng = p.engine || '';
  if (pin && eng) return pin === eng ? pin : `pin ${pin} · engine ${eng}`;
  if (eng) return `engine ${eng}`;
  if (pin) return p.online ? `pin ${pin} · legacy server` : pin;
  return '0.5 legacy';
}

export const describeProject = (p) => {
  const c = p.summary?.counts || {};
  const pr = p.summary?.progress;
  return [p.name, p.current ? 'this dashboard' : p.online ? 'online' : 'offline', pr ? `${pr.percent}% done` : null,
    c.running ? `${c.running} running` : null, c.review ? `${c.review} in review` : null, c.blocked ? `${c.blocked} blocked` : null,
    `engine ${engineLabel(p)}`, p.update ? `update ${p.update} available` : null, p.mode && p.mode !== 'standard' ? `${p.mode} mode` : null].filter(Boolean).join(', ');
};

function ordered() {
  const all = sw.state?.projects || [];
  const q = sw.q.trim().toLowerCase();
  const hits = q ? all.filter((p) => `${p.name}\n${p.root}`.toLowerCase().includes(q)) : all;
  const rank = new Map(readRecent().map((r, i) => [r, i]));
  const current = hits.filter((p) => p.current);
  const recent = hits.filter((p) => !p.current && rank.has(p.root)).sort((a, b) => rank.get(a.root) - rank.get(b.root)).slice(0, RECENT_MAX);
  const rest = hits.filter((p) => !p.current && !recent.includes(p))
    .sort((a, b) => (b.online - a.online) || a.name.localeCompare(b.name));
  return { groups: [['Recent', [...current, ...recent]], ['All projects', rest]].filter(([, ps]) => ps.length), flat: [...current, ...recent, ...rest] };
}

function option(p, i) {
  return h('li', {
    role: 'option', id: `sw-opt-${i}`, class: ['sw-opt', p.current && 'is-current'], 'aria-selected': String(i === sw.active),
    'aria-label': describeProject(p), title: p.root,
    onMousedown: (e) => e.preventDefault(), onClick: () => activate(i), onMousemove: () => { if (sw.active !== i) setActive(i, false); },
  },
  h('span', { class: ['sw-dot', p.online ? 'on' : 'off'], 'aria-hidden': 'true' }),
  h('span', { class: 'sw-main', 'aria-hidden': 'true' },
    h('span', { class: 'sw-line' }, h('span', { class: 'sw-name' }, p.name),
      p.current ? h('span', { class: 'pill pill-accent' }, 'current') : null,
      p.update ? h('span', { class: 'pill pill-warn' }, 'update') : null,
      p.mode && p.mode !== 'standard' ? modeBadge(p.mode) : null),
    h('span', { class: 'sw-path' }, shortPath(p.root), h('span', { class: 'sw-engine muted small', title: 'Pinned engine (.axonloop/VERSION) and the engine its server runs' }, ` · ${engineLabel(p)}`))),
  h('span', { class: 'sw-side', 'aria-hidden': 'true' }, progressBar(p), countChips(p)));
}

function renderList() {
  const { groups, flat } = ordered();
  sw.items = flat;
  sw.active = Math.max(0, Math.min(sw.active, flat.length - 1));
  const list = $('#switcher-list');
  let i = 0;
  list.replaceChildren(...(flat.length ? groups.map(([label, ps]) => {
    const id = `sw-g-${label.replace(/\W+/g, '-').toLowerCase()}`;
    return h('li', { role: 'presentation' }, h('div', { class: 'sw-group', id, 'aria-hidden': 'true' }, label),
      h('ul', { role: 'group', 'aria-labelledby': id }, ps.map((p) => option(p, i++))));
  }) : [h('li', { role: 'presentation', class: 'sw-empty' }, sw.q ? 'No project matches your search.' : 'No projects registered yet.')]));
  $('#switcher-input').setAttribute('aria-activedescendant', flat.length ? `sw-opt-${sw.active}` : '');
  $('#switcher-status').textContent = `${flat.length} ${flat.length === 1 ? 'project' : 'projects'}`;
}

function setActive(i, scroll = true) {
  if (!sw.items.length) return;
  sw.active = (i + sw.items.length) % sw.items.length;
  for (const el of $('#switcher-list').querySelectorAll('[role="option"]')) el.setAttribute('aria-selected', String(el.id === `sw-opt-${sw.active}`));
  $('#switcher-input').setAttribute('aria-activedescendant', `sw-opt-${sw.active}`);
  if (scroll) $(`#sw-opt-${sw.active}`)?.scrollIntoView({ block: 'nearest' });
}

function activate(i) {
  const p = sw.items[i];
  if (!p) return;
  if (p.current) { close(true); return; }
  close(false);
  openProject(p, sw.deps);
}

function open() {
  if (sw.open || !sw.state) return;
  sw.open = true; sw.q = ''; sw.active = 0;
  const input = $('#switcher-input');
  input.value = '';
  $('#switcher-pop').hidden = false;
  $('#switcher-btn').setAttribute('aria-expanded', 'true');
  input.setAttribute('aria-expanded', 'true');
  renderList();
  input.focus();
}

function close(refocus) {
  if (!sw.open) return;
  sw.open = false;
  $('#switcher-pop').hidden = true;
  $('#switcher-btn').setAttribute('aria-expanded', 'false');
  $('#switcher-input').setAttribute('aria-expanded', 'false');
  if (refocus) $('#switcher-btn').focus();
}

/** Show the LAN links (with the token) for other machines. Served only to this computer by the hub. */
async function shareAccess() {
  const btn = $('#share-btn');
  const out = $('#share-out');
  btn.setAttribute('aria-expanded', 'true');
  out.hidden = false;
  let data;
  try {
    const r = await fetch('/hub/share', { cache: 'no-store' });
    if (!r.ok) throw new Error(String(r.status));
    data = await r.json();
  } catch {
    out.replaceChildren(h('p', { class: 'muted small' }, 'Open this dashboard through the hub (axonloop hub) to share it.'));
    return;
  }
  if (!data.network) {
    out.replaceChildren(h('p', { class: 'muted small' }, 'This hub only listens on this computer. Start it with --host 0.0.0.0 to share it on your network.'));
    return;
  }
  if (!data.urls.length) {
    out.replaceChildren(h('p', { class: 'muted small' }, 'No network address found. Check that this computer is connected to a network.'));
    return;
  }
  out.replaceChildren(
    h('p', { class: 'small' }, 'Other machines on your network can open these links. Anyone with a link has full access, so share them only with people you trust.'),
    ...data.urls.map((u) => h('div', { class: 'share-row' },
      h('code', { class: 'share-url' }, u),
      h('button', { type: 'button', class: 'btn btn-ghost', onClick: () => navigator.clipboard?.writeText(u) }, 'Copy')))
  );
}

export function initSwitcher(deps) {
  sw.deps = deps;
  // Merge the recent list carried over from the dashboard we came from, then drop it from the URL.
  const m = /[?&]recent=([^&]*)/.exec(location.hash);
  if (m) {
    try {
      const incoming = JSON.parse(decodeURIComponent(m[1]));
      if (Array.isArray(incoming)) writeRecent([...incoming.filter((x) => typeof x === 'string'), ...readRecent()]);
    } catch { /* ignore malformed input */ }
    history.replaceState(null, '', `${location.pathname}${location.search}#/overview`);
  }
  const btn = $('#switcher-btn');
  const input = $('#switcher-input');
  btn.addEventListener('click', () => (sw.open ? close(true) : open()));
  $('#share-btn').addEventListener('click', shareAccess);
  input.addEventListener('input', () => { sw.q = input.value; sw.active = 0; renderList(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive(sw.active + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(sw.active - 1); }
    else if (e.key === 'PageDown') { e.preventDefault(); setActive(Math.min(sw.items.length - 1, sw.active + 5)); }
    else if (e.key === 'PageUp') { e.preventDefault(); setActive(Math.max(0, sw.active - 5)); }
    else if (e.key === 'Enter') { e.preventDefault(); activate(sw.active); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
    else if (e.key === 'Tab') close(false);
  });
  document.addEventListener('pointerdown', (e) => { if (sw.open && !$('#switcher').contains(e.target)) close(false); });
  document.addEventListener('keydown', (e) => {
    if (e.key.toLowerCase() !== 'k' || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
    if ($('#drawer')?.open) return;
    e.preventDefault();
    if (sw.open) close(true); else open();
  });
}

/** Refresh the button (name, version, mode, path) and, when open, the list, keeping the query and selection. */
export function renderSwitcher(state) {
  sw.state = state;
  const project = state.stats?.project || {};
  const name = project.onboarded ? project.name : 'AxonLoop';
  const mode = state.policy?.mode || 'standard';
  const others = (state.projects || []).filter((p) => !p.current).length;
  $('#switcher-btn').setAttribute('aria-label', `${name}, ${mode} mode${state.version ? `, version ${state.version}` : ''}. Switch project (${others} other${others === 1 ? '' : 's'}), Control K`);
  $('#switcher-btn').replaceChildren(
    h('span', { class: 'switcher-text' },
      h('span', { class: 'switcher-line' }, h('span', { class: 'switcher-name', id: 'project-name' }, name),
        state.version ? h('span', { class: 'switcher-ver' }, `v${state.version}`) : null, modeBadge(mode),
        state.update?.available ? h('span', { class: 'sw-update-dot', title: `Update ${state.update.latest} available` }) : null),
      h('code', { class: 'project-path', id: 'project-root', title: state.root || '' }, state.root || '')),
    h('span', { class: 'switcher-caret' }, icon('chevron', { size: 16 })));
  if (sw.open) {
    const keep = sw.items[sw.active]?.root;
    renderList();
    const idx = sw.items.findIndex((p) => p.root === keep);
    if (idx >= 0) setActive(idx, false);
  }
}
