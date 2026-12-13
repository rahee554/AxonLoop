// Read-only kanban. Columns mirror task statuses; Planned splits into ready and waiting lanes.
import { h } from '../core/dom.js';
import { icon } from './icons.js';
import { modelChip, riskChip } from './badges.js';
import { toMs, ago } from '../core/format.js';

const COLUMNS = [
  { id: 'planned', label: 'Planned', lanes: [{ id: 'ready', label: 'Ready to claim' }, { id: 'waiting', label: 'Waiting on dependencies' }] },
  { id: 'running', label: 'Running' },
  { id: 'review', label: 'In review' },
  { id: 'blocked', label: 'Blocked' },
  { id: 'done', label: 'Done' },
  { id: 'cancelled', label: 'Cancelled' },
];

const byPriority = (a, b) => (b.priority ?? 50) - (a.priority ?? 50) || a.id.localeCompare(b.id, undefined, { numeric: true });
const byFinished = (a, b) => (toMs(b.finished_at) || 0) - (toMs(a.finished_at) || 0);

function card(t, ctx) {
  const open = t.deps.filter((d) => ctx.d.byId.get(d)?.status !== 'done');
  const blocker = t.status === 'blocked' ? t.blockers.filter((b) => !b.resolved).at(-1) : null;
  let foot = null;
  if (t.status === 'planned' && open.length) foot = `Waits on ${open.slice(0, 3).join(', ')}${open.length > 3 ? '…' : ''}`;
  else if (blocker) foot = blocker.reason;
  else if (t.status === 'review') foot = `${t.reviews.length} review${t.reviews.length === 1 ? '' : 's'} · submitted ${ago(t.submitted_at)}`;
  else if (t.status === 'running') foot = `Started ${ago(t.started_at)}`;
  else if (t.status === 'done') foot = `Finished ${ago(t.finished_at)}`;
  return h('li', {}, h('button', {
    type: 'button', class: ['kcard', ctx.d.criticalSet.has(t.id) && 'is-critical'], 'data-key': `card-${t.id}`,
    onClick: () => ctx.openTask(t.id), 'aria-label': `${t.id}: ${t.title}`,
  },
  h('span', { class: 'kcard-top' }, h('span', { class: 'mono kcard-id' }, t.id),
    ctx.d.criticalSet.has(t.id) ? h('span', { class: 'kcard-crit', title: 'On the critical path' }, icon('flame', { size: 13 })) : null,
    h('span', { class: 'kcard-prio', title: 'Priority' }, `P${t.priority ?? 50}`)),
  h('span', { class: 'kcard-title' }, t.title),
  h('span', { class: 'kcard-meta' }, modelChip(t.model), riskChip(t.risk),
    t.deps.length ? h('span', { class: 'meta-item', title: `${t.deps.length} dependencies` }, icon('link', { size: 13 }), t.deps.length) : null,
    t.owner ? h('span', { class: 'meta-item owner', title: `Owner: ${t.owner}` }, icon('user', { size: 13 }), t.owner) : null),
  foot ? h('span', { class: 'kcard-foot' }, foot) : null));
}

const CAP = 40; // cards rendered per column before "Show more"; 222 review cards at once is slow and unscannable

function list(tasks, ctx, emptyText, key, opts) {
  if (!tasks.length) return h('p', { class: 'kempty' }, emptyText);
  const limits = opts.limits || {};
  const cap = limits[key] || CAP;
  const ul = h('ul', { class: 'kcards', role: 'list' }, tasks.slice(0, cap).map((t) => card(t, ctx)));
  if (tasks.length <= cap) return ul;
  const more = h('button', { type: 'button', class: 'btn btn-ghost sm kmore', 'data-key': `kmore-${key}` }, `Show ${Math.min(CAP, tasks.length - cap)} more of ${tasks.length - cap}`);
  more.addEventListener('click', () => {
    const shown = ul.children.length;
    ul.append(...tasks.slice(shown, shown + CAP).map((t) => card(t, ctx)));
    limits[key] = ul.children.length;
    if (ul.children.length >= tasks.length) more.remove();
    else more.textContent = `Show ${Math.min(CAP, tasks.length - ul.children.length)} more of ${tasks.length - ul.children.length}`;
  });
  return h('div', { class: 'stack-s' }, ul, more);
}

export function kanban(tasks, ctx, opts = {}) {
  const { showCancelled = false } = opts;
  const cols = COLUMNS.filter((c) => c.id !== 'cancelled' || showCancelled);
  return h('div', { class: 'kanban', 'data-keep-scroll': 'kanban' }, cols.map((col) => {
    const items = tasks.filter((t) => t.status === col.id).sort(col.id === 'done' ? byFinished : byPriority);
    const headId = `kcol-${col.id}`;
    const body = col.lanes
      ? col.lanes.map((lane) => {
        const laneItems = items.filter((t) => (lane.id === 'ready') === !!t.ready);
        return h('div', { class: `klane lane-${lane.id}` },
          h('h4', { class: 'klane-title' }, h('span', { class: `dot st-${lane.id}`, 'aria-hidden': 'true' }), lane.label, h('span', { class: 'count' }, laneItems.length)),
          list(laneItems, ctx, lane.id === 'ready' ? 'Nothing ready right now' : 'No waiting tasks', lane.id, opts));
      })
      : list(items, ctx, 'Nothing here', col.id, opts);
    return h('section', { class: `kcol col-${col.id}`, 'aria-labelledby': headId },
      h('header', { class: 'kcol-head' }, h('span', { class: `dot st-${col.id}`, 'aria-hidden': 'true' }),
        h('h3', { id: headId }, col.label), h('span', { class: 'count' }, items.length)),
      h('div', { class: 'kcol-body' }, body));
  }));
}
