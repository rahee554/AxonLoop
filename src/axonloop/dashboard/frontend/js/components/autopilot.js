// Autopilot controls shared by Owner decisions and Blockers: decision mode (manual / auto-recommended / supervisor),
// auto-unblock and auto-continue. POST /api/autopilot saves the settings and runs one pass at once.
import { h } from '../core/dom.js';
import { card, segmented, toggle } from './ui.js';
import { actionButton, act } from './actions.js';
import { ago } from '../core/format.js';

const MODES = [
  { value: 'manual', label: 'Manual', icon: 'user' },
  { value: 'auto', label: 'Auto (recommended)', icon: 'check' },
  { value: 'supervisor', label: 'Supervisor agent', icon: 'lock' },
];
const MODE_HELP = {
  manual: 'You answer every question.',
  auto: 'Open questions are answered with their recommended option after the delay below.',
  supervisor: 'The decision-supervisor agent (Opus) weighs each question against the requirements and decides. Questions needing money, credentials or production changes stay with you. If it has not decided by the timeout, the recommended option is used.',
};

const cfg = (ctx) => ctx.state.autopilot?.settings || { decisions: { mode: 'manual', auto_after_minutes: 0, supervisor_timeout_minutes: 30 }, blockers: { auto_unblock: false, auto_continue: false } };

function save(ctx, key, patch, msg) {
  return act(ctx, key, '/api/autopilot', patch, (r) => {
    const run = r?.run || {};
    const done = [run.answered?.length && `${run.answered.length} answered`, run.unblocked?.length && `${run.unblocked.length} unblocked`, run.continue].filter(Boolean);
    return msg + (done.length ? `: ${done.join(', ')}` : '');
  });
}

function minutes(label, value, onSave, key) {
  const input = h('input', { type: 'number', class: 'input', min: 0, max: 10080, step: 1, value: String(value ?? 0), 'data-key': key, 'aria-label': label, style: { width: '6rem' } });
  input.addEventListener('change', () => {
    const n = Number(input.value);
    if (Number.isInteger(n) && n >= 0 && n <= 10080) onSave(n);
  });
  return h('label', { class: 'row gap-s wrap small' }, h('span', { class: 'muted' }, label), input, h('span', { class: 'muted' }, 'min'));
}

function lastRun(ctx) {
  const l = ctx.state.autopilot?.last;
  if (!l?.at) return null;
  const parts = [l.answered?.length && `answered ${l.answered.join(', ')}`, l.unblocked?.length && `unblocked ${l.unblocked.join(', ')}`, l.continue, l.errors?.length && `errors: ${l.errors[0]}`].filter(Boolean);
  return h('p', { class: 'muted small' }, `Last autopilot pass ${ago(new Date(l.at * 1000).toISOString())} (${l.trigger})${parts.length ? ': ' + parts.join('; ') : ': nothing to do'}.`);
}

export function decisionsAutopilot(ctx) {
  const c = cfg(ctx); const d = c.decisions;
  const pending = ctx.state.autopilot?.supervisor_pending || [];
  const body = h('div', { class: 'stack-s' },
    segmented('Decision mode', MODES, d.mode, (v) => save(ctx, 'ap-mode', { decisions: { mode: v } }, `Decisions: ${MODES.find((m) => m.value === v).label}`)),
    h('p', { class: 'muted small' }, MODE_HELP[d.mode]),
    d.mode === 'auto' ? minutes('Answer after', d.auto_after_minutes, (n) => save(ctx, 'ap-after', { decisions: { auto_after_minutes: n } }, 'Delay saved'), 'ap-after') : null,
    d.mode === 'supervisor' ? minutes('Fall back to the recommendation after', d.supervisor_timeout_minutes, (n) => save(ctx, 'ap-sup', { decisions: { supervisor_timeout_minutes: n } }, 'Timeout saved'), 'ap-sup') : null,
    d.mode === 'supervisor' && pending.length ? h('p', { class: 'small' }, `Waiting for the supervisor: ${pending.join(', ')}. The runner launches it, or run the decision-supervisor agent in a session.`) : null,
    h('div', { class: 'row gap-s wrap' },
      toggle('Auto-unblock tasks when their question is answered', c.blockers.auto_unblock, (v) => save(ctx, 'ap-unblock', { blockers: { auto_unblock: v } }, v ? 'Auto-unblock on' : 'Auto-unblock off'), 'ap-unblock-d'),
      actionButton({ key: 'ap-run', label: 'Run autopilot now', iconName: 'play', cls: 'btn sm', onClick: () => save(ctx, 'ap-run', { run: true }, 'Autopilot ran') })),
    lastRun(ctx));
  return card('Autopilot decisions', body, { sub: 'Who decides open questions when you are away.' });
}

export function blockersAutopilot(ctx) {
  const c = cfg(ctx); const b = c.blockers;
  const body = h('div', { class: 'stack-s' },
    h('div', { class: 'row gap-s wrap' },
      toggle('Auto-unblock', b.auto_unblock, (v) => save(ctx, 'ap-unblock', { blockers: { auto_unblock: v } }, v ? 'Auto-unblock on' : 'Auto-unblock off'), 'ap-unblock-b'),
      toggle('Auto-continue (start the runner when work is freed)', b.auto_continue, (v) => save(ctx, 'ap-continue', { blockers: { auto_continue: v } }, v ? 'Auto-continue on' : 'Auto-continue off'), 'ap-continue'),
      actionButton({ key: 'ap-run', label: 'Run autopilot now', iconName: 'play', cls: 'btn sm', onClick: () => save(ctx, 'ap-run', { run: true }, 'Autopilot ran') })),
    h('p', { class: 'muted small' }, 'Auto-unblock frees a task when its fix task and dependencies are done or the question it waited on is answered. Credentials and external blockers always stay with you. Auto-continue needs autonomous mode and a finished project setup.'),
    c.decisions.mode === 'manual' ? h('p', { class: 'small' }, 'Owner-decision blockers wait for your answers. Set ', h('a', { href: '#/decisions' }, 'Owner decisions'), ' to Auto or Supervisor to clear them automatically.') : null,
    lastRun(ctx));
  return card('Autopilot', body, { sub: 'Clear blockers and keep going without you.' });
}
