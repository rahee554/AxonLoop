// Actions: one-click owner actions (analyze the project or plan, setup checks, maintenance) and requests to the agent.
// POST /api/actions/run {action}; the server runs only whitelisted axonloop.py commands (dashboard/actions.py).
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { pageHead, card, empty } from '../components/ui.js';
import { actionButton, act } from '../components/actions.js';

const GROUP_HELP = {
  Analyze: 'Read-only reports on the project and its plan.',
  Setup: 'Check and repair the AxonLoop setup of this project.',
  Maintain: 'Keep the project current and tidy.',
  'Ask the agent': 'Send an instruction to the coordinator agent (delivered now if the runner runs, otherwise when it starts).',
};

function summary(step) {
  const o = step.output;
  if (o && typeof o === 'object' && !Array.isArray(o)) {
    for (const k of ['valid', 'ok', 'complete', 'available']) if (k in o) return `${k}: ${JSON.stringify(o[k])}`;
    const keys = Object.keys(o);
    return `${keys.length} field${keys.length === 1 ? '' : 's'}: ${keys.slice(0, 6).join(', ')}${keys.length > 6 ? ', …' : ''}`;
  }
  if (Array.isArray(o)) return `${o.length} item${o.length === 1 ? '' : 's'}`;
  return String(o || '').split('\n')[0].slice(0, 140);
}

function result(r) {
  if (!r) return null;
  return h('section', { class: 'card', 'aria-live': 'polite' },
    h('div', { class: 'card-head' }, h('div', {},
      h('h3', { class: 'card-title' }, r.label),
      h('p', { class: 'card-sub' }, r.ok ? 'Finished without errors.' : 'Finished with errors; see the output.'))),
    h('ol', { class: 'stack-s' }, r.steps.map((s) => h('li', {},
      h('div', { class: 'row gap-s wrap' },
        h('span', { class: `chip ${s.exit === 0 ? 'verdict-pass' : 'verdict-fail'}` }, s.exit === 0 ? 'ok' : `exit ${s.exit}`),
        h('code', { class: 'mono small' }, s.command),
        h('span', { class: 'muted small' }, summary(s))),
      h('details', {}, h('summary', {}, 'Output'),
        h('pre', { class: 'mono small', style: { whiteSpace: 'pre-wrap', maxHeight: '28rem', overflow: 'auto' } },
          typeof s.output === 'string' ? s.output : JSON.stringify(s.output, null, 2)))))));
}

export default function actionsPage(ctx) {
  const { ui } = ctx;
  const list = ctx.state.actions || [];
  const head = pageHead('Actions', 'Run an analysis, check the setup, maintain the project, or ask the agent to do something now.');
  if (!list.length) return h('div', { class: 'page' }, head, empty('Actions are not available', 'Update this project to AxonLoop 0.7.6 or later (Status page).', 'alert'));
  const groups = [...new Set(list.map((a) => a.group))];
  return h('div', { class: 'page' }, head,
    result(ui.last),
    ...groups.map((g) => card(g, h('div', { class: 'stack-s' },
      list.filter((a) => a.group === g).map((a) => h('div', { class: 'row gap-s wrap', style: { alignItems: 'center' } },
        actionButton({
          key: `action-${a.id}`, label: a.label, iconName: a.agent ? 'user' : g === 'Analyze' ? 'search' : 'play',
          cls: a.agent ? 'btn sm' : 'btn btn-primary sm', dataKey: `action-${a.id}`,
          onClick: async () => {
            const r = await act(ctx, `action-${a.id}`, '/api/actions/run', { action: a.id }, (res) => `${a.label}: ${res?.ok ? 'done' : 'finished with errors'}`);
            if (r) { ui.last = r; ctx.rerender(); window.scrollTo({ top: 0, behavior: 'smooth' }); }
          },
        }),
        h('span', { class: 'muted small' }, a.description, a.writes && !a.agent ? ' (changes files)' : '')))),
      { sub: GROUP_HELP[g] || '' })));
}
