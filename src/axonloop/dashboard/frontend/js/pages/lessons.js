// Lessons: what AxonLoop has learned, by category. Summary cards on top, the list below, live over the WebSocket.
import { h } from '../core/dom.js';
import { pageHead, card, empty, stat, meter } from '../components/ui.js';
import { actionButton, act } from '../components/actions.js';
import { icon } from '../components/icons.js';
import { taskRef } from '../components/badges.js';
import { ago } from '../core/format.js';

const TREND = { up: '▲ more this week', down: '▼ fewer this week', flat: '● steady', new: '✦ new this week', none: '' };
const daysLeft = (t) => Math.max(0, Math.round((t * 1000 - Date.now()) / 86400000));

function summaryCard(id, c, active, onPick) {
  return h('button', { type: 'button', class: ['lesson-cat', active && 'is-active'], 'aria-pressed': String(active), 'data-key': `cat-${id}`, onClick: () => onPick(id) },
    h('span', { class: 'row gap-s' }, h('strong', {}, id), h('span', { class: 'count' }, c.count), h('span', { class: 'spacer' }),
      c.trend !== 'none' ? h('span', { class: `lesson-trend trend-${c.trend}`, title: TREND[c.trend] }, TREND[c.trend].split(' ')[0]) : null),
    h('span', { class: 'muted small' }, c.label),
    c.lines.length ? h('ul', { class: 'lesson-lines' }, c.lines.map((l) => h('li', {}, l))) : h('span', { class: 'muted small' }, 'Nothing learned here yet.'),
    c.count ? h('span', { class: 'muted small' }, `confidence ${Math.round(c.confidence * 100)}%${c.new_7d ? ` · ${c.new_7d} new in 7 days` : ''}`) : null);
}

function row(l, ctx) {
  const key = `lesson-${l.id}`;
  const btn = (kind, label, iconName, cls = 'btn sm') => actionButton({ key: `${key}-${kind}`, label, iconName, cls, dataKey: `${kind}-${l.id}`,
    onClick: () => act(ctx, `${key}-${kind}`, `/api/lessons/${kind}`, { id: l.id }) });
  return h('li', { class: 'lesson' },
    h('div', { class: 'need-main' },
      h('p', { class: 'need-title' }, l.text),
      h('div', { class: 'row gap-xs wrap small' }, h('span', { class: 'chip' }, l.category), h('span', { class: 'chip' }, l.kind),
        l.tags.map((t) => h('span', { class: 'muted' }, `#${t}`)), (l.tasks || []).slice(0, 3).map((id) => taskRef(id, ctx)),
        h('span', { class: 'muted' }, `· confirmed ${l.hits}× · learned ${ago(l.created)} · expires in ${daysLeft(l.expires)}d`)),
      meter(Math.round(l.confidence * 100), 100, { label: 'Confidence', detail: `${Math.round(l.confidence * 100)}%` })),
    h('div', { class: 'row gap-xs lesson-actions' }, btn('confirm', 'Confirm', 'check'), btn('refute', 'Refute', 'x'), btn('delete', 'Delete', 'trash', 'btn sm danger-btn')));
}

function addForm(ctx, cats) {
  const sel = h('select', { class: 'input select', 'aria-label': 'Category', 'data-key': 'lesson-new-cat' }, Object.keys(cats).map((c) => h('option', { value: c }, c)));
  const input = h('input', { type: 'text', class: 'input', maxlength: 300, placeholder: 'A short lesson (max 300 characters)', 'aria-label': 'Lesson text', 'data-key': 'lesson-new-text', autocomplete: 'off' });
  const add = () => { if (input.value.trim().length < 3) { ctx.toast('Write the lesson first.', 'error'); return; } act(ctx, 'lesson-add', '/api/lessons/add', { text: input.value.trim(), category: sel.value }, 'Lesson added.'); };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') add(); });
  return h('div', { class: 'row gap-s wrap lesson-add' }, sel, input, actionButton({ key: 'lesson-add', label: 'Add lesson', iconName: 'note', cls: 'btn sm', onClick: add }));
}

export default function lessons(ctx) {
  const { ui } = ctx;
  const L = ctx.state.lessons;
  if (!L) return h('div', { class: 'page' }, pageHead('Lessons', 'What AxonLoop has learned.'), empty('Lessons are not available', 'This project runs an older dashboard.', 'info'));
  ui.cat ||= 'all';
  const cats = L.summary.categories;
  const items = L.items.filter((l) => ui.cat === 'all' || l.category === ui.cat);
  const pick = (c) => { ui.cat = ui.cat === c ? 'all' : c; ctx.rerender(); };
  const chip = (id, label, n) => h('button', { type: 'button', class: ['btn', 'sm', ui.cat === id && 'btn-primary'], 'aria-pressed': String(ui.cat === id), 'data-key': `chip-${id}`, onClick: () => { ui.cat = id; ctx.rerender(); } }, label, h('span', { class: 'count' }, n));
  const strong = L.items.filter((l) => l.confidence >= 0.8).length;
  return h('div', { class: 'page' },
    pageHead('Lessons', 'Short, deduplicated lessons by category. Agents load the most relevant ones when they claim a task.'),
    h('div', { class: 'stats stats-row' }, stat('Lessons', L.summary.total), stat('Strong (80%+)', strong, { tone: strong ? 'done' : '' }),
      stat('New in 7 days', Object.values(cats).reduce((n, c) => n + c.new_7d, 0)), stat('Categories used', Object.values(cats).filter((c) => c.count).length)),
    h('div', { class: 'lesson-cats', role: 'group', 'aria-label': 'Lesson categories' }, Object.entries(cats).map(([id, c]) => summaryCard(id, c, ui.cat === id, pick))),
    card('All lessons', h('div', { class: 'stack' },
      h('div', { class: 'row gap-xs wrap', role: 'group', 'aria-label': 'Filter by category' }, chip('all', 'All', L.items.length), Object.entries(cats).map(([id, c]) => chip(id, id, c.count))),
      addForm(ctx, cats),
      items.length ? h('ul', { class: 'plain-list divided lessons' }, items.map((l) => row(l, ctx)))
        : empty('No lessons here', 'Lessons arrive from agents (axonloop.py learn add), failed tests, resolved blockers and owner decisions.', 'lessons')),
    { sub: `${items.length} shown. Confirm raises confidence, refute lowers it; expired or weak lessons are pruned during maintenance.` }));
}
