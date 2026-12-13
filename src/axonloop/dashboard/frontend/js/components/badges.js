// Status badges, model/risk/severity chips and clickable task references.
import { h } from '../core/dom.js';
import { STATUS_LABEL, viewStatus } from '../core/model.js';

export function statusBadge(status) {
  return h('span', { class: `badge st-${status}` }, h('span', { class: 'dot', 'aria-hidden': 'true' }), STATUS_LABEL[status] || status);
}
export const taskStatus = (t) => statusBadge(viewStatus(t));

export function modelChip(model) {
  return model ? h('span', { class: `chip model-${model}`, title: `Model tier: ${model}` }, model) : null;
}

export function riskChip(risk, { quiet = true } = {}) {
  if (!risk || (quiet && risk === 'normal')) return null;
  return h('span', { class: `chip risk-${risk}`, title: `Risk: ${risk}` }, `${risk} risk`);
}

export function severityChip(sev) {
  return h('span', { class: `chip sev-${sev}` }, sev);
}

export function pill(text, kind = '') {
  return h('span', { class: ['pill', kind && `pill-${kind}`] }, text);
}

export function runtimeChip(runtime) {
  return h('span', { class: `chip rt rt-${['claude', 'codex', 'cursor', 'gemini'].includes(runtime) ? runtime : 'other'}` }, runtime);
}

/** Inline button that opens a task in the drawer. */
export function taskRef(id, ctx, { title = false } = {}) {
  const t = ctx.d.byId.get(id);
  return h('button', {
    type: 'button', class: 'task-ref', onClick: (e) => { e.stopPropagation(); ctx.openTask(id); },
    title: t ? `${id}: ${t.title}` : `${id} (not in this plan)`,
  }, h('span', { class: 'mono' }, id), title && t ? h('span', { class: 'task-ref-title' }, t.title) : null);
}
