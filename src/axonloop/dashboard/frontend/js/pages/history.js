// History: unified event timeline, commits, backups and decisions.
import { h } from '../core/dom.js';
import { taskRef, runtimeChip } from '../components/badges.js';
import { pageHead, card, empty, segmented, searchInput, toggle } from '../components/ui.js';
import { history, NOISY_AGENT_KINDS } from '../core/model.js';
import { clock, day, dateTime, isoTitle, ago, plural } from '../core/format.js';

const LIMIT = 200;

function timeline(s, ctx) {
  const ui = ctx.ui;
  const all = history(s);
  const results = h('div', {});
  const draw = () => {
    const q = (ui.q || '').toLowerCase();
    const items = all.filter((x) => (!ui.source || x.source === ui.source)
      && (ui.noisy || !NOISY_AGENT_KINDS.has(x.action))
      && (!q || `${x.text} ${x.task || ''} ${x.reason || ''} ${x.session || ''}`.toLowerCase().includes(q)));
    if (!items.length) { results.replaceChildren(empty('No events', all.length ? 'Nothing matches these filters.' : 'Events appear as agents plan and work.', 'history')); return; }
    const days = [];
    for (const x of items.slice(0, LIMIT)) {
      const key = day(x.at);
      if (!days.length || days[days.length - 1].key !== key) days.push({ key, items: [] });
      days[days.length - 1].items.push(x);
    }
    results.replaceChildren(...days.map((g) => h('section', { class: 'day' }, h('h4', { class: 'day-head' }, g.key),
      h('ol', { class: 'events' }, g.items.map((x) => h('li', { class: `event src-${x.source}` },
        h('time', { class: 'event-time mono', title: isoTitle(x.at) }, clock(x.at)),
        h('span', { class: 'feed-dot', 'aria-hidden': 'true' }),
        h('div', { class: 'event-body' },
          h('div', { class: 'row gap-s wrap' }, x.source === 'agent' ? runtimeChip(x.runtime) : null, x.task ? taskRef(x.task, ctx, { title: true }) : null, h('span', {}, x.text)),
          x.reason ? h('p', { class: 'muted small' }, x.reason) : null)))))),
    ...(items.length > LIMIT ? [h('p', { class: 'muted small' }, `Showing the latest ${LIMIT} of ${items.length} events.`)] : []));
  };
  draw();
  const counts = { task: all.filter((x) => x.source === 'task').length, agent: all.filter((x) => x.source === 'agent').length };
  return card('Activity', h('div', { class: 'stack' },
    h('div', { class: 'toolbar' },
      segmented('Event source', [{ value: '', label: 'All', count: all.length }, { value: 'task', label: 'Tasks', count: counts.task }, { value: 'agent', label: 'Agents', count: counts.agent }],
        ui.source || '', (v) => { ui.source = v; ctx.rerender(); }),
      searchInput(ui.q, (v) => { ui.q = v; draw(); }, 'Search events'),
      toggle('Show tool heartbeats', ui.noisy, (v) => { ui.noisy = v; draw(); }, 'noisy')),
    results), { cls: 'span-2', sub: 'Task-store events and runtime agent lifecycle, newest first. Times are local.' });
}

function commits(s, ctx) {
  const list = [...(s.commits || [])].reverse();
  return card('Commits', list.length ? h('ul', { class: 'plain-list divided' }, list.slice(0, 30).map((c) => h('li', { class: 'stack-xs' },
    h('div', { class: 'row gap-s wrap' }, h('code', { class: 'sha' }, (c.sha || '').slice(0, 8)), h('strong', {}, c.message), h('span', { class: 'spacer' }), h('span', { class: 'muted small', title: isoTitle(c.at) }, ago(c.at))),
    h('div', { class: 'row gap-xs wrap small' }, (c.tasks || []).map((id) => taskRef(id, ctx)), h('span', { class: 'muted' }, plural((c.paths || []).length, 'file'))))))
    : empty('No verified commits yet', 'Commits made through axonloop.py quality commit appear here.', 'commit'));
}

function backups(s, ctx) {
  const list = Object.entries(s.backups || {}).sort((a, b) => (b[1].created || '').localeCompare(a[1].created || ''));
  return card('Backups', list.length ? h('ul', { class: 'plain-list divided' }, list.slice(0, 30).map(([id, b]) => h('li', { class: 'row gap-s wrap' },
    taskRef(b.task, ctx), h('span', { class: 'mono small muted', title: id }, id.slice(-12)), h('span', {}, plural((b.files || []).length, 'file')),
    h('span', { class: 'spacer' }), h('span', { class: 'chip' }, b.status || 'retained'), h('span', { class: 'muted small' }, dateTime(b.created)))))
    : empty('No backups', 'Scoped snapshots are taken before agents edit files.', 'folder'));
}

function decisions(s) {
  const list = s.decisions || [];
  return card('Decisions', list.length ? h('ol', { class: 'timeline-list' }, list.map((x) => h('li', {},
    h('span', { class: 'muted small', title: isoTitle(x.at) }, dateTime(x.at)), h('p', {}, x.text))))
    : empty('No decisions recorded', 'Record one with axonloop.py project decision "text".', 'info'), { cls: 'span-2' });
}

export default function historyPage(ctx) {
  const { state: s } = ctx;
  return h('div', { class: 'page' }, pageHead('History', 'What happened, who did it, and what was decided.'),
    h('div', { class: 'grid' }, timeline(s, ctx), decisions(s), commits(s, ctx), backups(s, ctx)));
}
