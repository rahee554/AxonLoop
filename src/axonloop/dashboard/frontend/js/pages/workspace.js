// Workspace: projects on this machine, AI runtime integrations, profile, settings, environment.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { pill } from '../components/badges.js';
import { pageHead, card, empty, code, jsonDetails, dl, copyText, segmented } from '../components/ui.js';
import { openProject, modeBadge, progressBar, countChips } from '../components/switcher.js';
import { settingsCard, profileCard } from './settings-form.js';
import { ago, bytes, shortPath } from '../core/format.js';
import { inHub, projectHref } from '../core/api.js';

const SORTS = {
  name: (p) => p.name.toLowerCase(),
  progress: (p) => p.summary?.progress?.percent ?? -1,
  seen: (p) => p.seen || 0,
};
const SORT_LABEL = { name: 'Project', progress: 'Progress', seen: 'Last seen' };

function statusPill(p) {
  if (p.current) return pill('This dashboard', 'accent');
  if (p.online) return pill('Online', 'live');
  return pill(p.exists ? 'Offline' : 'Missing', p.exists ? '' : 'warn');
}

async function forgetProject(p, ctx) {
  if (!window.confirm(`Forget "${p.name}"?\n\n${p.root}\n\nIt disappears from this list until its dashboard starts again. No files are touched.`)) return;
  try {
    await ctx.post('/api/projects/forget', { root: p.root });
    ctx.toast(`Forgot ${p.name}`, 'success');
    ctx.refresh();
  } catch (err) {
    ctx.toast(`Could not forget ${p.name}: ${err.message}`, 'error');
  }
}

function projectActions(p, ctx) {
  const key = encodeURIComponent(p.root);
  return h('div', { class: 'row gap-xs proj-actions' },
    p.current ? h('span', { class: 'muted small nowrap' }, 'Open here')
      : (inHub && p.key) || (p.online && p.url)
        ? h('a', { class: 'btn sm', href: projectHref(p), 'data-key': `open-${key}`, 'aria-label': `Open ${p.name}`,
          onClick: (e) => { if (e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey) { e.preventDefault(); openProject(p, ctx); } } }, 'Open', icon('arrow', { size: 14 }))
        : h('button', { type: 'button', class: 'btn sm', 'data-key': `start-${key}`, 'aria-label': `Start and open ${p.name}`, onClick: () => openProject(p, ctx) }, 'Start'),
    h('button', { type: 'button', class: 'icon-btn sm', 'data-key': `copy-${key}`, 'aria-label': `Copy path of ${p.name}`, title: 'Copy path', onClick: () => copyText(p.root) }, icon('copy', { size: 15 })),
    p.current ? null : h('button', { type: 'button', class: 'icon-btn sm danger-btn', 'data-key': `forget-${key}`, 'aria-label': `Forget ${p.name}`, title: 'Forget', onClick: () => forgetProject(p, ctx) }, icon('trash', { size: 15 })));
}

function projects(ctx) {
  const { state: s, ui } = ctx;
  ui.projSort ||= { key: 'seen', dir: -1 };
  const list = [...(s.projects || [])];
  const sortKey = SORTS[ui.projSort.key] ? ui.projSort.key : 'seen';
  list.sort((a, b) => {
    const x = SORTS[sortKey](a); const y = SORTS[sortKey](b);
    const c = typeof x === 'string' ? x.localeCompare(y) : x - y;
    return (b.current - a.current) || (c * ui.projSort.dir) || a.name.localeCompare(b.name);
  });
  const sortBtn = (k) => {
    const active = sortKey === k;
    return h('th', { scope: 'col', 'aria-sort': active ? (ui.projSort.dir === 1 ? 'ascending' : 'descending') : null },
      h('button', { type: 'button', class: 'th-sort', 'data-key': `psort-${k}`, onClick: () => {
        ui.projSort = { key: k, dir: active ? -ui.projSort.dir : (k === 'name' ? 1 : -1) };
        ctx.rerender();
      } }, SORT_LABEL[k], h('span', { class: 'sort-arrow', 'aria-hidden': 'true' }, active ? (ui.projSort.dir === 1 ? '▲' : '▼') : '')));
  };
  const th = (label, cls) => h('th', { scope: 'col', class: cls }, label);
  const rows = list.map((p) => {
    const warnings = p.summary?.warnings || 0;
    return h('tr', { class: [p.current && 'is-current'] },
      h('td', { 'data-label': 'Project', class: 'td-project' }, h('div', { class: 'proj-cell' },
        h('span', { class: 'row gap-s wrap' }, h('span', { class: ['sw-dot', p.online ? 'on' : 'off'], 'aria-hidden': 'true' }),
          h('strong', { class: 'ellipsis' }, p.name), statusPill(p)),
        h('code', { class: 'project-root', title: p.root }, shortPath(p.root, 3)))),
      h('td', { 'data-label': 'Version' }, h('span', { class: 'row gap-xs wrap' }, h('span', { class: 'nowrap' }, p.version ? `v${p.version}` : '—'),
        p.update ? h('span', { class: 'pill pill-warn', title: `Update ${p.update} available` }, `update ${p.update}`) : null)),
      h('td', { 'data-label': 'Mode' }, modeBadge(p.mode)),
      h('td', { 'data-label': 'Progress' }, p.summary ? progressBar(p) : h('span', { class: 'muted small' }, p.summary === null ? 'not reported' : '—')),
      h('td', { 'data-label': 'Activity' }, h('span', { class: 'row gap-xs' }, countChips(p),
        warnings ? h('span', { class: 'chip risk-high', title: `${warnings} plan health ${warnings === 1 ? 'warning' : 'warnings'}` }, icon('alert', { size: 12 }), ` ${warnings}`) : null)),
      h('td', { 'data-label': 'Last seen', class: 'muted nowrap' }, p.seen ? ago(p.seen) : '—'),
      h('td', { 'data-label': 'Actions', class: 'td-actions' }, projectActions(p, ctx)));
  });
  const body = list.length
    ? h('div', { class: 'stack-s' },
      h('div', { class: 'row gap-s wrap proj-sort-mobile' }, h('span', { class: 'muted small' }, 'Sort by'),
        segmented('Sort projects', Object.keys(SORTS).map((k) => ({ value: k, label: SORT_LABEL[k] })), sortKey, (v) => {
          ui.projSort = { key: v, dir: v === 'name' ? 1 : -1 }; ctx.rerender();
        })),
      h('div', { class: 'table-wrap proj-table-wrap', 'data-keep-scroll': 'projects-table', role: 'region', 'aria-label': 'Projects table', tabindex: 0 },
        h('table', { class: 'table proj-table' }, h('caption', { class: 'sr-only' }, 'AxonLoop projects on this machine, sortable by name, progress and last seen'),
          h('thead', {}, h('tr', {}, sortBtn('name'), th('Version'), th('Mode'), sortBtn('progress'), th('Activity'), sortBtn('seen'), th('Actions'))),
          h('tbody', {}, rows))))
    : empty('No other projects', 'Each AxonLoop dashboard registers itself here.', 'folder');
  const online = list.filter((p) => p.online).length;
  return card('Projects on this machine', body,
    { cls: 'span-2', sub: `${list.length} registered · ${online} online. Registry at ~/.axonloop/projects.json; each project keeps its own plan and port.` });
}

function integrations(s) {
  const list = s.roster?.integrations || [];
  const cmds = [
    'python .axonloop/axonloop.py agents session-start --runtime codex --session S1',
    'python .axonloop/axonloop.py agents start --runtime codex --session S1 --agent A1 --type backend-engineer',
    'python .axonloop/axonloop.py agents beat --runtime codex --session S1 --agent A1 --tool edit',
    'python .axonloop/axonloop.py agents stop --runtime codex --session S1 --agent A1',
    'python .axonloop/axonloop.py agents session-end --runtime codex --session S1',
  ].join('\n');
  return card('AI runtimes', h('div', { class: 'stack' },
    h('ul', { class: 'plain-list divided' }, list.map((x) => h('li', { class: 'integration' },
      h('span', { class: x.present ? 'ok-icon' : 'missing-icon' }, icon(x.present ? 'check' : 'x', { size: 15, label: x.present ? 'Present' : 'Missing' })),
      h('div', {}, h('strong', {}, x.name), h('div', { class: 'muted small' }, h('code', {}, x.path), ` · ${x.note}`))))),
    h('div', { class: 'stack-s' }, h('h4', { class: 'mini-title' }, 'Report activity from non-Claude runtimes'),
      h('p', { class: 'muted small' }, 'Claude Code reports through hooks automatically. Other runtimes call these so their agents show up on the Agents page:'),
      code(cmds, { label: 'Copy agent reporting commands' }))), { sub: 'Instruction files each runtime reads.' });
}

function environment(s) {
  const m = s.maintenance || {};
  return card('Environment', h('div', { class: 'stack' },
    dl([
      ['Project root', h('code', { class: 'break' }, s.root)],
      ['AxonLoop version', s.version || '—'],
      ['Mode', s.policy?.mode || 'standard'],
      ['Logs', `${s.logs?.count ?? 0} files · ${bytes(s.logs?.bytes || 0)}`],
      ['Last maintenance', m.epoch ? ago(m.epoch) : 'never'],
      ['Stray candidates', String(m.strays?.candidates?.length ?? 0)],
    ]),
    jsonDetails('Environment report', s.environment || {}),
    jsonDetails('Policy (environment.json)', s.policy || {})));
}

export default function workspace(ctx) {
  const { state: s } = ctx;
  return h('div', { class: 'page' }, pageHead('Workspace', 'Projects, runtimes and configuration.'),
    h('div', { class: 'grid' }, projects(ctx), integrations(s), environment(s), profileCard(ctx), settingsCard(ctx)));
}
