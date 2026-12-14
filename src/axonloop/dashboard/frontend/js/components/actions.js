// Owner actions shared by Overview, Blockers and the task drawer: start/stop the runner, resolve a blocker,
// record a decision. Busy state lives here (not in the DOM) so it survives the re-render after each poll.
import { h, nextId } from '../core/dom.js';
import { icon } from './icons.js';
import { latestBlocker, KIND_LABEL, blockKind } from '../core/model.js';

const RUNTIME_KEY = 'axonloop-runtime';
const RUNTIMES = [{ value: 'claude', label: 'Claude' }, { value: 'codex', label: 'Codex' }];
/** Grants an unattended run needs (see .axonloop/docs/protocols/autonomy.md). */
export const REQUIRED_GRANTS = ['edit', 'shell', 'agents', 'web', 'git-commit', 'install', 'containers'];
export const AUTONOMY_STEPS = [
  'python .axonloop/axonloop.py autonomy request',
  'python .axonloop/axonloop.py autonomy grant --all',
  'python .axonloop/axonloop.py configure --mode autonomous --apply',
];

const inflight = new Set();
export const isBusy = (key) => inflight.has(key);

function markBusy(key, on) {
  for (const b of document.querySelectorAll(`[data-busy-key="${CSS.escape(key)}"]`)) {
    b.disabled = on || b.dataset.locked === 'true';
    if (on) b.setAttribute('aria-busy', 'true'); else b.removeAttribute('aria-busy');
  }
}

/** Button whose request state is tracked by `key`; `disabled` with `reason` explains why it cannot run. */
export function actionButton({ key, label, iconName, cls = 'btn', disabled = false, reason = '', onClick, dataKey }) {
  const busy = isBusy(key);
  return h('button', {
    type: 'button', class: cls, 'data-busy-key': key, 'data-key': dataKey || null, 'data-locked': String(!!disabled),
    disabled: disabled || busy, 'aria-busy': busy ? 'true' : null, title: disabled && reason ? reason : null, onClick,
  }, iconName ? icon(iconName, { size: 15 }) : null, label);
}

/** POST with busy tracking, toasts for errors and a refresh afterwards. Returns the JSON or null. */
export async function act(ctx, key, path, body, success) {
  if (inflight.has(key)) return null;
  inflight.add(key);
  markBusy(key, true);
  try {
    const r = await ctx.post(path, body);
    if (success) ctx.toast(typeof success === 'function' ? success(r) : success, 'success');
    ctx.refresh();
    return r;
  } catch (err) {
    ctx.toast(err.message || String(err), 'error');
    return null;
  } finally {
    inflight.delete(key);
    markBusy(key, false);
  }
}

// ---- Runner ----------------------------------------------------------------------------------------------

export const installedRuntimes = (s) => RUNTIMES.filter((r) => s.runner?.clis?.[r.value]);

export function chosenRuntime(s) {
  const have = installedRuntimes(s).map((r) => r.value);
  let saved = null;
  try { saved = localStorage.getItem(RUNTIME_KEY); } catch { /* storage may be blocked */ }
  if (have.includes(saved)) return saved;
  // Default away from a runtime that cannot run here (an untrusted folder stalls Claude on its trust prompt).
  return have.find((r) => !runtimeBlockReason(s, r)) || have[0] || 'claude';
}

/** Runtime-specific reason a run cannot start, or ''. */
export function runtimeBlockReason(s, runtime) {
  if (runtime === 'claude' && s.runner?.trusted === false) {
    return `Claude Code does not trust this folder yet, so an unattended session would stall on the trust prompt.${s.runner.trust_note ? ` ${s.runner.trust_note}` : ''}`;
  }
  return '';
}
export const runtimeLabel = (v) => RUNTIMES.find((r) => r.value === v)?.label || v || 'agent';

export function missingGrants(s) {
  const granted = new Set(s.policy?.autonomy_grants?.granted || []);
  return REQUIRED_GRANTS.filter((g) => !granted.has(g));
}

/** Why the runner cannot start right now (for the chosen runtime), or '' when it can. */
export function startBlockReason(s, runtime = chosenRuntime(s)) {
  const r = s.runner || {};
  if (r.running) return 'A run is already in progress.';
  if ((s.policy?.mode || 'standard') !== 'autonomous') return 'Unattended runs need autonomous mode.';
  if (!s.stats?.project?.onboarded) return 'Onboard the project first.';
  if (!installedRuntimes(s).length) return 'Neither the claude nor the codex CLI is on PATH.';
  return runtimeBlockReason(s, runtime);
}

export function runtimePicker(s, ctx) {
  const options = installedRuntimes(s);
  if (options.length < 2) return null;
  const value = chosenRuntime(s);
  const id = nextId('rt');
  const el = h('select', { id, class: 'input select runtime-select', 'data-key': 'runtime-select', disabled: !!s.runner?.running },
    options.map((o) => h('option', { value: o.value, selected: o.value === value }, runtimeBlockReason(s, o.value) ? `${o.label} (not trusted)` : o.label)));
  el.addEventListener('change', () => {
    try { localStorage.setItem(RUNTIME_KEY, el.value); } catch { /* storage may be blocked */ }
    el.blur();
    ctx.rerender();
  });
  return h('label', { class: 'runtime-pick', for: id }, h('span', { class: 'sr-only' }, 'Runtime'), el);
}

export function startButton(s, ctx, { focus = [], label = 'Start working', cls = 'btn btn-primary', dataKey } = {}) {
  const runtime = chosenRuntime(s);
  const reason = startBlockReason(s, runtime);
  return actionButton({
    key: 'runner', label, iconName: 'play', cls, disabled: !!reason, reason, dataKey,
    onClick: () => act(ctx, 'runner', '/api/runner', { action: 'start', runtime, focus },
      () => `Started ${runtimeLabel(runtime)}${focus.length ? ` on ${focus.join(', ')}` : ''}.`),
  });
}

/** Start a run focused on one task (the runner's focus start); `extra` is a reason this task cannot start even if the runner can. */
export function startTaskButton(s, ctx, id, { label = 'Start', cls = 'btn sm', extra = '', dataKey } = {}) {
  const runtime = chosenRuntime(s);
  const reason = extra || startBlockReason(s, runtime);
  return actionButton({
    key: 'runner', label, iconName: 'play', cls, disabled: !!reason, reason, dataKey: dataKey || `start-${id}`,
    onClick: () => act(ctx, 'runner', '/api/runner', { action: 'start', runtime, focus: [id] }, () => `Started ${runtimeLabel(runtime)} on ${id}.`),
  });
}

export function stopButton(s, ctx, { cls = 'btn btn-danger', dataKey = 'runner-stop' } = {}) {
  return actionButton({
    key: 'runner', label: 'Stop', iconName: 'stop', cls, dataKey,
    onClick: () => act(ctx, 'runner', '/api/runner', { action: 'stop' }, 'Stop requested. The current agent is being shut down.'),
  });
}

// ---- Dialog forms ------------------------------------------------------------------------------------------

/**
 * Modal form in its own <dialog> outside #content, so live re-renders never wipe what the owner is typing.
 * fields: [{ name, label, required, min, max, rows, help, value }]. onSubmit(values) resolves true to close.
 */
export function formDialog({ title, intro, fields, submitLabel, onSubmit }) {
  const dlg = h('dialog', { class: 'modal', 'aria-labelledby': 'modal-title' });
  const inputs = fields.map((f) => {
    const id = nextId('f');
    const err = h('p', { class: 'field-error', id: `${id}-err`, 'aria-live': 'polite' });
    const input = h(f.kind === 'text' ? 'input' : 'textarea', {
      id, name: f.name, class: f.kind === 'text' ? 'input' : 'input textarea', type: f.kind === 'text' ? 'text' : null,
      rows: f.kind === 'text' ? null : f.rows || 3, maxlength: f.max || 2000, required: !!f.required, placeholder: f.placeholder || null,
      autocomplete: 'off', spellcheck: f.kind === 'text' ? 'false' : null,
      'aria-required': f.required ? 'true' : null, 'aria-describedby': `${id}-help ${id}-err`, 'data-key': `modal-${f.name}`,
    });
    if (f.value) input.value = f.value;
    input.addEventListener('input', () => { input.removeAttribute('aria-invalid'); err.textContent = ''; });
    const field = h('div', { class: 'field' },
      h('label', { for: id }, f.label, f.required ? h('span', { class: 'req', 'aria-hidden': 'true' }, ' *') : h('span', { class: 'muted' }, ' (optional)')),
      input, f.help ? h('p', { class: 'field-help', id: `${id}-help` }, f.help) : null, err);
    return { f, input, err, field };
  });
  const submit = h('button', { type: 'submit', class: 'btn btn-primary', 'data-key': 'modal-submit' }, submitLabel);
  const cancel = h('button', { type: 'button', class: 'btn', onClick: () => dlg.close() }, 'Cancel');
  const form = h('form', { class: 'modal-form', novalidate: true, method: 'dialog' },
    h('header', { class: 'modal-head' }, h('h2', { id: 'modal-title', class: 'modal-title' }, title),
      h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': 'Close', onClick: () => dlg.close() }, icon('x', { size: 15 }))),
    intro ? h('div', { class: 'modal-intro' }, intro) : null,
    inputs.map((x) => x.field),
    h('div', { class: 'form-actions modal-actions' }, cancel, submit));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    let firstBad = null;
    const values = {};
    for (const { f, input, err } of inputs) {
      const v = input.value.trim();
      let msg = '';
      if (f.required && !v) msg = `${f.label} is required.`;
      else if (v && f.min && v.length < f.min) msg = `Use at least ${f.min} characters.`;
      else if (v.length > (f.max || 2000)) msg = `Use at most ${f.max || 2000} characters.`;
      else if (v && f.validate) msg = f.validate(v) || '';
      err.textContent = msg;
      if (msg) { input.setAttribute('aria-invalid', 'true'); firstBad ||= input; } else input.removeAttribute('aria-invalid');
      values[f.name] = v;
    }
    if (firstBad) { firstBad.focus(); return; }
    submit.disabled = true; cancel.disabled = true;
    submit.setAttribute('aria-busy', 'true');
    try {
      if (await onSubmit(values)) dlg.close();
    } finally {
      submit.disabled = false; cancel.disabled = false;
      submit.removeAttribute('aria-busy');
    }
  });
  dlg.append(form);
  dlg.addEventListener('close', () => dlg.remove());
  dlg.addEventListener('click', (e) => { if (e.target === dlg && !submit.disabled) dlg.close(); });
  document.body.append(dlg);
  dlg.showModal();
  inputs.find((x) => x.f.required)?.input.focus();
  return dlg;
}

/** Open questions that mention this task. */
export const openQuestionsFor = (id, s) => Object.values(s.questions || {}).filter((q) => q.status === 'open' && (q.tasks || []).includes(id));

function questionNote(t, ctx) {
  const qs = openQuestionsFor(t.id, ctx.state);
  const close = () => document.querySelector('dialog.modal')?.close();
  return h('p', { class: 'note subtle modal-note' }, icon('info', { size: 15 }),
    h('span', {}, qs.length
      ? [`An agent asked a structured question about this task (${qs.map((q) => q.id).join(', ')}). Answering it on the `,
        h('a', { href: '#/decisions', onClick: close }, 'Owner decisions'), ' page unblocks the linked tasks for you.']
      : ['If an agent asked a structured question, you can answer it on the ', h('a', { href: '#/decisions', onClick: close }, 'Owner decisions'), ' page instead.']));
}

export function resolveBlocker(t, ctx) {
  const b = latestBlocker(t);
  const key = `unblock-${t.id}`;
  return formDialog({
    title: `Resolve ${t.id}`,
    intro: [h('p', { class: 'modal-task' }, t.title),
      b ? h('p', { class: 'modal-reason' }, h('span', { class: `chip kind-${blockKind(t)}` }, KIND_LABEL[blockKind(t)]), ' ', b.reason) : null,
      questionNote(t, ctx)],
    submitLabel: 'Resolve and unblock',
    fields: [
      { name: 'decision', label: 'Decision', rows: 3, max: 2000, help: `Optional. Recorded in the decision log as "${t.id}: …".` },
      { name: 'resolution', label: 'Resolution', required: true, min: 3, max: 2000, rows: 3, help: 'What changed so the task can continue. The task goes back into the plan.' },
    ],
    onSubmit: async ({ decision, resolution }) => {
      const body = { id: t.id, resolution };
      if (decision) body.decision = decision;
      return !!(await act(ctx, key, '/api/unblock', body, `${t.id} unblocked.`));
    },
  });
}

export function resolveButton(t, ctx, { cls = 'btn sm', label = 'Resolve' } = {}) {
  return actionButton({ key: `unblock-${t.id}`, label, iconName: 'check', cls, dataKey: `resolve-${t.id}`, onClick: () => resolveBlocker(t, ctx) });
}

/** Split "A, B c" into ids and report unknown ones against the plan. */
export function parseTaskIds(text, ctx) {
  const ids = [...new Set(String(text || '').split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean))];
  return { ids, unknown: ids.filter((id) => !ctx.d.byId.has(id)) };
}
export function taskIdsError(text, ctx) {
  const { ids, unknown } = parseTaskIds(text, ctx);
  if (unknown.length) return `Unknown task${unknown.length > 1 ? 's' : ''}: ${unknown.slice(0, 5).join(', ')}${unknown.length > 5 ? '…' : ''}`;
  if (ids.length > 20) return 'Link at most 20 tasks.';
  return '';
}

/** POST /api/decision. Returns true on success. */
export async function postDecision(ctx, { text, topic, tasks }) {
  const body = { text };
  if (topic) body.topic = topic;
  const ids = parseTaskIds(tasks, ctx).ids;
  if (ids.length) body.tasks = ids;
  return !!(await act(ctx, 'decision', '/api/decision', body, 'Decision recorded.'));
}

export function recordDecision(ctx, { tasks = '' } = {}) {
  return formDialog({
    title: 'Record a decision',
    intro: h('p', { class: 'muted small' }, 'Decisions go into the project decision log that every agent reads before it plans or builds.'),
    submitLabel: 'Record decision',
    fields: [
      { name: 'text', label: 'Decision', required: true, min: 3, max: 2000, rows: 4, help: 'For example: "Store all timestamps in UTC."' },
      { name: 'topic', label: 'Topic', kind: 'text', max: 200, placeholder: 'e.g. Time zones' },
      { name: 'tasks', label: 'Linked tasks', kind: 'text', max: 600, value: tasks, placeholder: 'Task ids, comma separated', validate: (v) => taskIdsError(v, ctx) },
    ],
    onSubmit: (values) => postDecision(ctx, values),
  });
}
