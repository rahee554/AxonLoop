// Permissions: see every Claude settings layer for this project, edit rules, switch presets, force the file to change.
import { h } from '../core/dom.js';
import { pageHead, card, empty } from '../components/ui.js';
import { tryJson } from '../components/headerbar.js';
import { act } from '../components/actions.js';

const st = { loaded: false, loading: false, status: 0, data: null, kind: 'allow', rule: '' };

const MODES = ['default', 'acceptEdits', 'plan', 'bypassPermissions'];
const EXAMPLES = ['Bash(cargo *)', 'Bash(npm *)', 'Edit(src/**)', 'WebFetch', 'Bash(git commit *)'];

async function load(ctx) {
  st.loading = true;
  const res = await tryJson('/api/perms');
  st.loading = false; st.loaded = true; st.status = res.status;
  st.data = res.ok ? res.data : null;
  ctx.rerender();
}

async function run(ctx, key, body, ok) {
  const r = await act(ctx, key, '/api/perms', body, ok || 'Applied to .claude/settings.json and read back. Start a new Claude Code session for it to take effect.');
  if (r && r.layers) { st.data = r; ctx.rerender(); }
}

function layerRow(name, L) {
  return h('tr', {},
    h('td', {}, name),
    h('td', { class: 'mono small' }, L.exists ? L.path : h('span', { class: 'muted' }, 'not present')),
    h('td', {}, L.default_mode || h('span', { class: 'muted' }, '-')),
    h('td', {}, `${L.allow.length} / ${L.ask.length} / ${L.deny.length}`),
    h('td', {}, L.exists ? (L.writable ? 'writable' : h('span', { class: 'warn-text' }, 'read-only')) : '-'));
}

function ruleChip(ctx, kind, rule) {
  return h('span', { class: `chip kind-${kind}` }, `${kind}: ${rule}`,
    h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': `Remove ${rule}`, title: 'Remove this rule everywhere',
      onClick: () => run(ctx, 'perm-rm-' + rule, { action: 'remove', rules: [rule] }, `Removed ${rule}`) }, '×'));
}

export default function permissions(ctx) {
  if (!st.loaded && !st.loading) load(ctx);
  const head = pageHead('Permissions', 'What Claude may do in this project. Changes are written to .claude/settings.json by force and read back.');
  if (!st.loaded) return h('div', { class: 'page' }, head, h('p', { class: 'muted' }, 'Loading permissions…'));
  if (!st.data) return h('div', { class: 'page' }, head, empty('Could not load permissions', `GET /api/perms failed${st.status ? ` (HTTP ${st.status})` : ''}. Update the engine and reload.`, 'alert',
    h('button', { type: 'button', class: 'btn', onClick: () => { st.loaded = false; ctx.rerender(); } }, 'Retry')));
  const d = st.data, x = d.extra || {};
  const input = h('input', { type: 'text', class: 'input', placeholder: 'Bash(cargo *)', value: st.rule, 'data-key': 'perm-rule', list: 'perm-examples', 'aria-label': 'Permission rule' });
  input.addEventListener('input', () => { st.rule = input.value; });
  const kind = h('select', { class: 'input select', 'data-key': 'perm-kind', 'aria-label': 'List' },
    ['allow', 'ask', 'deny'].map((k) => h('option', { value: k, selected: k === st.kind }, k === 'allow' ? 'Always allow' : k === 'ask' ? 'Always ask' : 'Always refuse')));
  kind.addEventListener('change', () => { st.kind = kind.value; });
  const add = () => {
    const rule = st.rule.trim();
    if (!rule) { ctx.toast('Type a rule first, for example Bash(cargo *)', 'error'); return; }
    run(ctx, 'perm-add', { action: st.kind, rules: [rule] }, `${st.kind}: ${rule}`).then(() => { st.rule = ''; ctx.rerender(); });
  };
  const mode = h('select', { class: 'input select', 'data-key': 'perm-default-mode', 'aria-label': 'Default permission mode' },
    MODES.map((m) => h('option', { value: m, selected: m === (d.layers.project.default_mode || 'default') }, m)));
  mode.addEventListener('change', () => run(ctx, 'perm-mode', { action: 'default-mode', value: mode.value }));
  const chips = ['allow', 'ask', 'deny'].flatMap((k) => (x[k] || []).map((r) => ruleChip(ctx, k, r)));
  return h('div', { class: 'page' }, head,
    (d.warnings || []).length ? h('div', { class: 'card warn' }, h('ul', {}, d.warnings.map((w) => h('li', {}, w)))) : null,
    card('Presets', h('div', { class: 'row gap-s wrap' },
      h('button', { type: 'button', class: 'btn btn-primary', 'data-key': 'perm-autonomous', onClick: () => run(ctx, 'perm-preset-a', { action: 'preset', value: 'autonomous' }) }, 'Full rights, no prompts'),
      h('button', { type: 'button', class: 'btn', 'data-key': 'perm-standard', onClick: () => run(ctx, 'perm-preset-s', { action: 'preset', value: 'standard' }) }, 'Ask before risky actions'),
      h('button', { type: 'button', class: 'btn', 'data-key': 'perm-force', title: 'Rewrite the settings files now, clearing read-only flags and ACLs if the system refuses', onClick: () => run(ctx, 'perm-force', { action: 'force' }) }, 'Force settings now')),
      { sub: `Now: ${d.mode || 'standard'} mode, bypass ${d.bypass_permissions ? 'on' : 'off'}. Force rewrites the files even when they are locked.` }),
    card('Add a rule', h('div', { class: 'row gap-s wrap' }, kind, input,
      h('button', { type: 'button', class: 'btn btn-primary', 'data-key': 'perm-add', onClick: add }, 'Apply'),
      h('datalist', { id: 'perm-examples' }, EXAMPLES.map((e) => h('option', { value: e })))),
      { sub: 'Your rules survive every regeneration of the settings. Agents cannot edit them.' }),
    card('Your rules', chips.length ? h('div', { class: 'row gap-xs wrap' }, chips) : h('p', { class: 'muted small' }, 'None yet.'),
      { action: chips.length ? h('button', { type: 'button', class: 'btn sm', onClick: () => run(ctx, 'perm-reset', { action: 'reset' }, 'Your rules were cleared') }, 'Clear all') : null }),
    card('Default mode', h('div', { class: 'row gap-s' }, mode), { sub: 'bypassPermissions never asks; default asks for everything not allowed.' }),
    card('Settings layers', h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, ['Layer', 'File', 'Default mode', 'allow / ask / deny', 'Access'].map((t) => h('th', {}, t)))),
      h('tbody', {}, layerRow('Project', d.layers.project), layerRow('Local', d.layers.local), layerRow('User', d.layers.user))),
      { sub: 'Local outranks Project, and the User file applies to every project. A conflict shows as a warning above.' }));
}
