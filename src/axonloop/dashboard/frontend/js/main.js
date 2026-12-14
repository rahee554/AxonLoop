// App shell: hash router, live data, chrome (nav, header, theme) and safe re-rendering.
import { h, $, $$ } from './core/dom.js';
import { fetchState, post, connectLive } from './core/api.js';
import { derive } from './core/model.js';
import { icon } from './components/icons.js';
import { toast } from './components/toast.js';
import { initDrawer, syncDrawer } from './components/drawer.js';
import { initSwitcher, renderSwitcher } from './components/switcher.js';
import { empty } from './components/ui.js';
import overview from './pages/overview.js';
import autonomous from './pages/autonomous.js';
import blockers from './pages/blockers.js';
import decisions from './pages/decisions.js';
import board from './pages/board.js';
import timeline from './pages/timeline.js';
import tasks from './pages/tasks.js';
import agents from './pages/agents.js';
import quality from './pages/quality.js';
import historyPage from './pages/history.js';
import workspace from './pages/workspace.js';
import status from './pages/status.js';
import tests from './pages/tests.js';
import logs from './pages/logs.js';
import lessons from './pages/lessons.js';
import runnerPage from './pages/runner.js';
import settingsPage from './pages/settings.js';
import actionsPage from './pages/actions.js';
import permissionsPage from './pages/permissions.js';
import environmentPage from './pages/environment.js';
import ecosystemPage from './pages/ecosystem.js';
import { initHeaderbar } from './components/headerbar.js';

const PAGES = [
  { id: 'overview', label: 'Overview', render: overview },
  { id: 'actions', label: 'Actions', render: actionsPage, icon: 'play' },
  { id: 'autonomous', label: 'Autonomous', render: autonomous, icon: 'bolt', count: (s, d) => d.openQuestions.length + d.needsYou.length, tone: 'danger', countLabel: 'items waiting on you', live: (s) => !!s.runner?.running },
  { id: 'runner', label: 'Runner', render: runnerPage, icon: 'bolt', live: (s) => !!s.runner?.running },
  { id: 'decisions', label: 'Owner decisions', render: decisions, count: (s, d) => d.openQuestions.length, tone: 'danger', icon: 'user', countLabel: 'open questions' },
  { id: 'blockers', label: 'Blockers', render: blockers, count: (s, d) => d.blocked.length, tone: 'danger', countLabel: 'blocked tasks' },
  { id: 'board', label: 'Board', render: board, count: (s, d) => d.openCount },
  { id: 'timeline', label: 'Timeline', render: timeline },
  { id: 'tasks', label: 'Tasks', render: tasks, count: (s) => s.tasks.length },
  { id: 'agents', label: 'Agents', render: agents, count: (s, d) => d.running.length, tone: 'live' },
  { id: 'quality', label: 'Quality', render: quality, count: (s, d) => d.openFindings.length + d.failingTests.length, tone: 'warn' },
  { id: 'history', label: 'History', render: historyPage },
  { id: 'tests', label: 'Tests', render: tests, count: (s) => (s.testruns?.running ? 1 : 0), tone: 'live', countLabel: 'test run in progress' },
  { id: 'logs', label: 'Logs', render: logs },
  { id: 'lessons', label: 'Lessons', render: lessons, count: (s) => s.lessons?.summary?.total || 0, countLabel: 'lessons' },
  { id: 'status', label: 'Status', render: status },
  { id: 'workspace', label: 'Workspace', render: workspace },
  { id: 'ecosystem', label: 'Ecosystem', render: ecosystemPage, icon: 'info' },
  { id: 'environment', label: 'Environment', render: environmentPage, icon: 'info' },
  { id: 'permissions', label: 'Permissions', render: permissionsPage, icon: 'bolt' },
  { id: 'settings', label: 'Settings', render: settingsPage },
];
const POLL_MS = 15000;
const RUNNING_POLL_MS = 3000;
const STALE_MS = 60000; // re-render unchanged data at most this often so relative times ("5m ago") stay fresh
const app = { state: null, d: null, ui: {}, route: parseRoute(), pending: false, live: 'connecting', loading: null, lastPage: null, renderedAt: 0, loadedAt: 0 };

function parseRoute() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const params = new URLSearchParams(query);
  return { page: PAGES.some((p) => p.id === path) ? path : 'overview', task: params.get('task'), params };
}
const href = (page, task) => `#/${page}${task ? `?task=${encodeURIComponent(task)}` : ''}`;

const ctx = () => ({
  state: app.state, d: app.d, route: app.route, ui: (app.ui[app.route.page] ||= {}),
  openTask: (id) => { location.hash = href(app.route.page, id); },
  go: (page) => { location.hash = href(page); },
  rerender: () => render({ force: true }), soft: () => render(), refresh: () => load(), post, toast,
});

/** True while the user is typing or choosing in a form control: live refreshes wait until blur. */
function isEditing() {
  const a = document.activeElement;
  if (!a || a === document.body) return false;
  if (a.isContentEditable || a.tagName === 'TEXTAREA' || a.tagName === 'SELECT') return true;
  return a.tagName === 'INPUT' && !['checkbox', 'radio', 'button', 'submit', 'reset', 'range'].includes(a.type);
}

function renderChrome() {
  const s = app.state;
  const project = s.stats.project || {};
  const name = project.onboarded ? project.name : 'AxonLoop';
  renderSwitcher(s);
  $('#version').textContent = s.version ? `v${s.version}` : 'Project harness';
  document.title = `${PAGES.find((p) => p.id === app.route.page).label} · ${name} · AxonLoop`;
  const nav = $('#nav');
  const focusedKey = nav.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  nav.replaceChildren(h('ul', {}, PAGES.map((p) => {
    const n = p.count ? p.count(s, app.d) : null;
    return h('li', {}, h('a', { href: href(p.id), class: 'nav-link', 'data-key': `nav-${p.id}`, 'aria-current': p.id === app.route.page ? 'page' : null },
      icon(p.icon || p.id, { size: 18 }), h('span', { class: 'nav-label' }, p.label,
        p.live?.(s) ? h('span', { class: 'live-dot running nav-live', role: 'img', 'aria-label': 'running' }) : null),
      n ? h('span', { class: ['nav-count', p.tone && `tone-${p.tone}`], 'aria-label': `${n} ${p.countLabel || 'items'}` }, n) : null));
  })));
  if (focusedKey) nav.querySelector(`[data-key="${focusedKey}"]`)?.focus();
  const mode = s.policy?.mode || 'standard';
  const upd = s.update?.available ? s.update : null;
  $('#sidebar-foot').replaceChildren(
    h('span', { class: ['pill', mode === 'autonomous' && 'pill-auto'] }, mode === 'autonomous' ? icon('bolt', { size: 12 }) : null, `${mode} mode`),
    h('span', { class: 'row gap-s wrap' }, h('span', { class: 'muted small' }, s.version ? `AxonLoop v${s.version}` : 'AxonLoop'),
      upd ? h('a', { class: 'pill pill-warn', href: href('overview'), title: `AxonLoop ${upd.latest} is available` }, `update ${upd.latest}`) : null),
    h('span', { class: 'muted small' }, `Local only · ${location.host}`));
  renderLive();
}

function renderLive() {
  const labels = { live: 'Live', reconnecting: 'Reconnecting', offline: 'Offline', connecting: 'Connecting' };
  const el = $('#live');
  el.dataset.state = app.live;
  $('#live-text').textContent = labels[app.live];
  const via = app.ws ? 'WebSocket' : 'SSE (WebSocket unavailable)';
  el.title = app.live === 'live' ? `Receiving live updates over ${via}` : 'Live updates paused; retrying automatically';
}

function renderPage() {
  const content = $('#content');
  const scrolls = new Map($$('[data-keep-scroll]', content).map((el) => [el.dataset.keepScroll, [el.scrollLeft, el.scrollTop]]));
  const active = document.activeElement;
  const focusKey = content.contains(active) ? active?.dataset?.key : null;
  const changedPage = app.lastPage !== app.route.page;
  const page = PAGES.find((p) => p.id === app.route.page);
  let node;
  try {
    node = page.render(ctx());
  } catch (err) {
    console.error(err);
    node = h('div', { class: 'page' }, empty('This page failed to render', String(err.message || err), 'alert'));
  }
  content.replaceChildren(node);
  if (!changedPage) {
    for (const el of $$('[data-keep-scroll]', content)) {
      const saved = scrolls.get(el.dataset.keepScroll);
      if (saved) [el.scrollLeft, el.scrollTop] = saved;
    }
    if (focusKey) content.querySelector(`[data-key="${CSS.escape(focusKey)}"]`)?.focus({ preventScroll: true });
  } else if (app.lastPage) {
    window.scrollTo(0, 0);
    content.focus({ preventScroll: true });
  }
  app.lastPage = app.route.page;
}

function render({ force = false } = {}) {
  if (!app.state) return;
  renderChrome();
  if (!force && isEditing()) { app.pending = true; return; }
  app.pending = false;
  app.renderedAt = Date.now();
  renderPage();
  syncDrawer(ctx());
}

async function load() {
  if (app.loading) { app.reload = true; return app.loading; }
  app.loading = (async () => {
    try {
      const { state, changed } = await fetchState();
      app.loadedAt = Date.now();
      if (app.live === 'offline' || app.live === 'connecting') app.live = app.sse || app.ws ? 'live' : 'reconnecting';
      if (!changed && app.state && Date.now() - app.renderedAt < STALE_MS) { renderLive(); return; }
      app.state = state;
      app.d = derive(state);
      render();
    } catch (err) {
      app.live = 'offline';
      if (app.state) renderLive();
      else $('#content').replaceChildren(h('div', { class: 'page' }, empty('Cannot reach the dashboard API', `${err.message}. Is the dashboard process still running?`, 'alert')));
    } finally {
      app.loading = null;
      if (app.reload) { app.reload = false; load(); }
    }
  })();
  return app.loading;
}

let debounce = 0;
const scheduleLoad = () => { clearTimeout(debounce); debounce = setTimeout(load, 200); };

// Theme: light by default, dark on request; respects the OS only until the user chooses.
function applyTheme(theme, save) {
  document.documentElement.dataset.theme = theme;
  if (save) try { localStorage.setItem('axonloop-theme', theme); } catch { /* storage may be blocked */ }
  const btn = $('#theme-btn');
  const next = theme === 'dark' ? 'light' : 'dark';
  btn.replaceChildren(icon(theme === 'dark' ? 'sun' : 'moon'));
  btn.setAttribute('aria-label', `Switch to ${next} theme`);
  btn.title = `Switch to ${next} theme`;
}

function setNav(open) {
  document.body.classList.toggle('nav-open', open);
  $('#menu-btn').setAttribute('aria-expanded', String(open));
  $('#scrim').hidden = !open;
  if (open) $('#nav a')?.focus();
}

function init() {
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', false);
  $('#theme-btn').addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true));
  matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', (e) => {
    let saved = null;
    try { saved = localStorage.getItem('axonloop-theme'); } catch { /* ignore */ }
    if (!saved) applyTheme(e.matches ? 'dark' : 'light', false);
  });
  $('#menu-btn').replaceChildren(icon('menu'));
  $('#menu-btn').addEventListener('click', () => setNav(!document.body.classList.contains('nav-open')));
  $('#scrim').addEventListener('click', () => setNav(false));
  matchMedia('(min-width: 901px)').addEventListener?.('change', (e) => { if (e.matches && document.body.classList.contains('nav-open')) setNav(false); });
  $('#nav').addEventListener('click', (e) => { if (e.target.closest('a')) setNav(false); });
  $('.skip').addEventListener('click', (e) => { e.preventDefault(); $('#content').focus(); });

  initSwitcher({ post, toast });
  initHeaderbar();
  initDrawer(() => { if (app.route.task) location.hash = href(app.route.page); });
  window.addEventListener('hashchange', () => {
    app.route = parseRoute();
    render({ force: true });
  });
  document.addEventListener('focusout', () => setTimeout(() => { if (app.pending && !isEditing()) render(); }, 0));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && document.body.classList.contains('nav-open')) { setNav(false); $('#menu-btn').focus(); return; }
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || isEditing() || $('#drawer').open) return;
    e.preventDefault();
    const search = $('#content [data-search]');
    if (search) { search.focus(); search.select(); return; }
    location.hash = href('tasks');
    requestAnimationFrame(() => $('#content [data-search]')?.focus());
  });

  app.sse = false; app.ws = false;
  // WebSocket first (full snapshot, then deltas); SSE change pings are the fallback and trigger a refetch.
  connectLive({
    onState: (st) => {
      if (!st) { scheduleLoad(); return; }
      app.loadedAt = Date.now();
      app.state = st;
      app.d = derive(st);
      render();
    },
    onStatus: ({ state, transport }) => {
      app.ws = state === 'live' && transport === 'ws';
      app.sse = state === 'live' && transport === 'sse';
      if (app.live !== 'offline' || state === 'live') app.live = state;
      if (app.state) renderLive();
    },
  });
  // Without the socket, poll every 15 s (3 s while the runner works). With it, only refresh relative times ("5m ago").
  setInterval(() => {
    if (app.ws) { if (Date.now() - app.renderedAt >= STALE_MS) render(); return; }
    if (app.state?.runner?.running || Date.now() - app.loadedAt >= POLL_MS) load();
  }, RUNNING_POLL_MS);
  load();
}

init();

// The All projects link leads to the hub home; a project server opened directly (not through the hub) has no hub to go to.
{ const hl = document.getElementById('hub-link'); if (hl && !location.pathname.startsWith('/p/')) hl.hidden = true; }
