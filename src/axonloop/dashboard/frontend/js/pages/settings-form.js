// Settings and project profile forms. Drafts live in page UI state so live refreshes never discard edits.
import { h, nextId } from '../core/dom.js';
import { card } from '../components/ui.js';

const int = (k, label, min, max, path, help) => ({ k, label, min, max, path, help, type: 'int' });
const choice = (k, label, options, path, help) => ({ k, label, options, path, help, type: 'select' });
export const GROUPS = [
  { title: 'Capacity', sub: 'Concurrent task claims. Model quotas must add up to at least the total.', fields: [
    int('total', 'Total concurrent claims', 1, 100, ['limits', 'total']),
    int('haiku', 'Haiku quota', 0, 100, ['limits', 'models', 'haiku'], 'Narrow, mechanical work'),
    int('sonnet', 'Sonnet quota', 0, 100, ['limits', 'models', 'sonnet'], 'Standard implementation'),
    int('opus', 'Opus quota', 0, 100, ['limits', 'models', 'opus'], 'Architecture, security, UI decisions'),
    int('depth', 'Sub-agent spawn depth', 1, 3, ['limits', 'spawn_depth']),
  ] },
  { title: 'Workflow', sub: 'How verified work is committed and tested.', fields: [
    choice('commit_mode', 'Commit mode', ['task', 'batch', 'manual'], ['git', 'commit_mode'], 'task: one commit per task · batch: grouped · manual: never automatic'),
    int('test_timeout', 'Test timeout (seconds)', 10, 86400, ['testing', 'timeout_seconds']),
    int('max_retries', 'Max retries per task', 1, 20, ['budget', 'max_retries_per_task']),
  ] },
  { title: 'Build', sub: 'Where compilation runs and how much disk it may use.', fields: [
    choice('build_preferred', 'Preferred build environment', ['auto', 'host', 'wsl', 'docker', 'vm'], ['build', 'preferred']),
    int('min_free_gib', 'Minimum free disk (GiB)', 1, 10000, ['build', 'min_free_gib']),
    { k: 'rust_incremental', label: 'Rust incremental builds', type: 'bool', path: ['build', 'rust_incremental'] },
  ] },
  { title: 'Maintenance', sub: 'Log retention and stray-file cleanup.', fields: [
    int('retention_days', 'Log retention (days)', 1, 365, ['logs', 'retention_days']),
    choice('stray_mode', 'Stray file cleaner', ['report', 'delete', 'off'], ['maintenance', 'stray_mode'], 'report lists candidates; delete removes them; off disables'),
  ] },
];
const FIELDS = GROUPS.flatMap((g) => g.fields);
const pick = (obj, path) => path.reduce((o, k) => (o == null ? o : o[k]), obj);

export function fromPolicy(policy) {
  const out = {};
  for (const f of FIELDS) {
    const v = pick(policy, f.path);
    out[f.k] = f.type === 'bool' ? !!v : f.type === 'int' ? String(v ?? '') : (v ?? f.options[0]);
  }
  return out;
}

export function validate(draft) {
  const errors = {};
  for (const f of FIELDS.filter((x) => x.type === 'int')) {
    const n = Number(draft[f.k]);
    if (draft[f.k] === '' || !Number.isInteger(n) || n < f.min || n > f.max) errors[f.k] = `Whole number from ${f.min} to ${f.max}`;
  }
  const sum = ['haiku', 'sonnet', 'opus'].reduce((n, k) => n + (Number(draft[k]) || 0), 0);
  if (!errors.total && sum < Number(draft.total)) errors.total = `Model quotas add up to ${sum}; raise them or lower the total`;
  return { errors, sum };
}

function payload(draft) {
  const out = {};
  for (const f of FIELDS) out[f.k] = f.type === 'int' ? Number(draft[f.k]) : draft[f.k];
  return out;
}

function field(f, draft, onEdit) {
  const id = nextId('set');
  const errId = `${id}-err`;
  const helpId = f.help ? `${id}-help` : null;
  let control;
  if (f.type === 'bool') {
    control = h('input', { id, type: 'checkbox', checked: !!draft[f.k], 'data-key': `set-${f.k}` });
    control.addEventListener('change', () => onEdit(f.k, control.checked));
    return h('div', { class: 'field field-check' }, h('label', { class: 'check' }, control, h('span', {}, f.label)));
  }
  if (f.type === 'select') {
    control = h('select', { id, class: 'input select', 'data-key': `set-${f.k}`, 'aria-describedby': helpId },
      f.options.map((o) => h('option', { value: o, selected: o === draft[f.k] }, o)));
    control.addEventListener('change', () => onEdit(f.k, control.value));
  } else {
    control = h('input', { id, class: 'input', type: 'number', inputmode: 'numeric', min: f.min, max: f.max, step: 1, value: draft[f.k], 'data-key': `set-${f.k}`,
      'aria-describedby': [helpId, errId].filter(Boolean).join(' ') });
    control.addEventListener('input', () => onEdit(f.k, control.value));
  }
  return h('div', { class: 'field', 'data-field': f.k }, h('label', { for: id }, f.label), control,
    f.help ? h('p', { id: helpId, class: 'field-help' }, f.help) : null,
    h('p', { id: errId, class: 'field-error', 'aria-live': 'polite' }));
}

export function settingsCard(ctx) {
  const { state: s, ui } = ctx;
  if (!ui.settingsDirty || !ui.settings) ui.settings = fromPolicy(s.policy || {});
  const draft = ui.settings;
  let form;
  const sumHint = h('p', { class: 'field-help sum-hint', 'aria-live': 'polite' });
  const save = h('button', { type: 'submit', class: 'btn btn-primary' }, 'Save settings');
  const reset = h('button', { type: 'button', class: 'btn', onClick: () => { ui.settingsDirty = false; ui.settings = null; ctx.rerender(); } }, 'Discard changes');
  const refresh = () => {
    const { errors, sum } = validate(draft);
    for (const el of form.querySelectorAll('[data-field]')) {
      const msg = errors[el.dataset.field] || '';
      el.querySelector('.field-error').textContent = msg;
      el.querySelector('input,select')?.setAttribute('aria-invalid', msg ? 'true' : 'false');
    }
    sumHint.textContent = `Model quotas add up to ${sum} for a total of ${draft.total || 0}.`;
    sumHint.classList.toggle('bad', !!errors.total);
    reset.hidden = !ui.settingsDirty;
    return errors;
  };
  const onEdit = (k, v) => { draft[k] = v; ui.settingsDirty = true; refresh(); };
  form = h('form', { class: 'settings', novalidate: true, onSubmit: async (e) => {
    e.preventDefault();
    const errors = refresh();
    if (Object.keys(errors).length) {
      ctx.toast('Fix the highlighted settings first', 'error');
      form.querySelector('[aria-invalid="true"]')?.focus();
      return;
    }
    save.disabled = true;
    try {
      await ctx.post('/api/settings', payload(draft));
      ui.settingsDirty = false;
      ctx.toast('Settings saved', 'success');
      document.activeElement?.blur();
      ctx.refresh();
    } catch (err) { ctx.toast(err.message, 'error'); } finally { save.disabled = false; }
  } },
  GROUPS.map((g) => h('fieldset', { class: 'fieldset' }, h('legend', {}, g.title), h('p', { class: 'muted small fieldset-sub' }, g.sub),
    h('div', { class: 'fields' }, g.fields.map((f) => field(f, draft, onEdit))), g.title === 'Capacity' ? sumHint : null)),
  h('div', { class: 'form-actions' }, save, reset,
    h('span', { class: 'muted small' }, `Mode: ${s.policy?.mode || 'standard'} (change with axonloop.py configure; the dashboard never changes permission modes)`)));
  refresh();
  return card('Settings', form, { cls: 'span-2', sub: 'Written to .axonloop/config/environment.json.' });
}

export function profileCard(ctx) {
  const { state: s, ui } = ctx;
  const project = s.stats.project || {};
  if (!ui.profileDirty || !ui.profile) ui.profile = { name: project.name || '', scope: project.scope || '' };
  const draft = ui.profile;
  const nameId = nextId('pf'); const scopeId = nextId('pf');
  const name = h('input', { id: nameId, class: 'input', value: draft.name, maxlength: 200, required: true, 'data-key': 'pf-name', autocomplete: 'off' });
  const scope = h('textarea', { id: scopeId, class: 'input textarea', rows: 4, maxlength: 4000, 'data-key': 'pf-scope' });
  scope.value = draft.scope;
  const err = h('p', { class: 'field-error', id: `${nameId}-err`, 'aria-live': 'polite' });
  name.setAttribute('aria-describedby', err.id);
  const edit = () => { draft.name = name.value; draft.scope = scope.value; ui.profileDirty = true; err.textContent = ''; name.removeAttribute('aria-invalid'); };
  name.addEventListener('input', edit); scope.addEventListener('input', edit);
  const save = h('button', { type: 'submit', class: 'btn btn-primary' }, 'Save profile');
  return card('Project profile', h('form', { class: 'stack', novalidate: true, onSubmit: async (e) => {
    e.preventDefault();
    if (!draft.name.trim()) { err.textContent = 'Name is required'; name.setAttribute('aria-invalid', 'true'); name.focus(); return; }
    save.disabled = true;
    try {
      await ctx.post('/api/profile', { name: draft.name.trim(), scope: draft.scope });
      ui.profileDirty = false; ctx.toast('Project profile saved', 'success'); document.activeElement?.blur(); ctx.refresh();
    } catch (er) { ctx.toast(er.message, 'error'); } finally { save.disabled = false; }
  } },
  h('div', { class: 'field' }, h('label', { for: nameId }, 'Name'), name, err),
  h('div', { class: 'field' }, h('label', { for: scopeId }, 'Scope and non-goals'), scope),
  h('div', { class: 'form-actions' }, save)), { sub: 'Shown in the header and read by agents.' });
}
