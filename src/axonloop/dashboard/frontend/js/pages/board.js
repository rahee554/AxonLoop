// Board: filterable read-only kanban.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { kanban } from '../components/kanban.js';
import { pageHead, searchInput, select, toggle, empty } from '../components/ui.js';
import { filterTasks, MODELS } from '../core/model.js';

export function taskFilters(ctx, ui, onChange, extra = []) {
  const phases = [{ value: '', label: 'All phases' }, ...ctx.d.phases.map((p) => ({ value: p, label: p }))];
  const models = [{ value: '', label: 'All models' }, ...MODELS.map((m) => ({ value: m, label: m }))];
  return h('div', { class: 'toolbar', role: 'search' },
    searchInput(ui.q, (v) => { ui.q = v; onChange(); }, 'Search tasks, owners, files'),
    select('Filter by phase', phases, ui.phase || '', (v) => { ui.phase = v; onChange(); }, 'phase'),
    select('Filter by model', models, ui.model || '', (v) => { ui.model = v; onChange(); }, 'model'),
    extra);
}

export default function board(ctx) {
  const { state: s, ui } = ctx;
  const results = h('div', { class: 'board-results' });
  const draw = () => {
    const tasks = filterTasks(s.tasks, ui);
    const filtered = tasks.length !== s.tasks.length;
    results.replaceChildren(
      s.tasks.length === 0 ? empty('No tasks planned', 'Once an agent imports the plan, tasks appear here by status.', 'board')
        : tasks.length === 0 ? empty('No matching tasks', 'Try a different search or clear the filters.', 'search')
          : kanban(tasks, ctx, { showCancelled: ui.cancelled, limits: (ui.klimits ||= {}) }),
      ...(filtered && tasks.length ? [h('p', { class: 'muted small', role: 'status' }, `Showing ${tasks.length} of ${s.tasks.length} tasks`)] : []));
  };
  draw();
  const cancelled = s.stats.counts.cancelled || 0;
  return h('div', { class: 'page page-wide' },
    pageHead('Board', 'Tasks by status, highest priority first. Click a card for details.'),
    taskFilters(ctx, ui, draw, [
      cancelled ? toggle(`Show cancelled (${cancelled})`, ui.cancelled, (v) => { ui.cancelled = v; draw(); }, 'cancelled') : null,
      h('p', { class: 'readonly-note' }, icon('lock', { size: 14 }), 'Read-only: agents move tasks through the CLI with evidence. Priority is editable in task details.'),
    ]),
    results);
}
