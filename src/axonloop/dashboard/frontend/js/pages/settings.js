// Settings: remote control, auto-update, runner runtime and concurrency (GET/POST /api/settings).
import { h } from '../core/dom.js';
import { pageHead, card, empty, toggle, code } from '../components/ui.js';
import { tryJson } from '../components/headerbar.js';

const st = { loaded: false, loading: false, status: 0, data: null, draft: null, saving: false, share: null };

const RUNTIMES = [{ value: 'claude', label: 'Claude Code' }, { value: 'codex', label: 'Codex' }];

function fromData(d) {
  const r = d?.runner || {};
  return {
    remote_control: !!(d?.remote_control ?? d?.remote?.enabled),
    auto_update: !!(d?.auto_update ?? d?.update?.auto),
    runtime: d?.runtime ?? r.runtime ?? 'claude',
    concurrency: Number(d?.concurrency ?? r.concurrency ?? 1) || 1,
  };
}

async function load(ctx) {
  st.loading = true;
  const res = await tryJson('/api/settings');
  st.loading = false; st.loaded = true; st.status = res.status;
  st.data = res.ok ? res.data : null;
  st.draft = fromData(st.data);
  if (st.draft.remote_control) loadShare(ctx);
  ctx.rerender();
}

async function loadShare(ctx) {
  const res = await tryJson('/hub/share');
  st.share = res.ok ? res.data : { missing: true };
  ctx.rerender();
}

async function save(ctx) {
  const d = st.draft;
  if (!(Number.isInteger(d.concurrency) && d.concurrency >= 1 && d.concurrency <= 5)) { ctx.toast('Concurrency must be a whole number from 1 to 5', 'error'); return; }
  st.saving = true; ctx.rerender();
  try {
    // Send the full settings object back with our fields changed, so existing keys stay valid.
    await ctx.post('/api/settings', { ...(st.data || {}), ...d });
    ctx.toast('Settings saved', 'success');
    st.loaded = false;
    await load(ctx);
  } catch (err) {
    ctx.toast(/HTTP 404/.test(err.message) ? 'Saving settings is not available on this dashboard server yet.' : err.message, 'error');
  } finally {
    st.saving = false; ctx.rerender();
  }
}

function remoteInfo() {
  const d = st.data || {};
  const url = d.remote_url || d.remote?.url;
  const token = d.remote_token || d.remote?.token;
  const rows = [];
  if (url) rows.push(h('p', { class: 'small' }, 'LAN address'), code(url, { label: 'Copy address' }));
  if (token) rows.push(h('p', { class: 'small' }, 'Access token'), code(token, { label: 'Copy token' }));
  const sh = st.share;
  if (!url && sh && !sh.missing && sh.network && sh.urls?.length) rows.push(h('p', { class: 'small' }, 'LAN links (include the token)'), ...sh.urls.map((u) => code(u, { label: 'Copy link' })));
  if (!rows.length) rows.push(h('p', { class: 'muted small' }, sh?.missing ? 'No LAN address yet. Save, then open the dashboard through the hub (axonloop hub) to share it.' : 'The LAN address appears here after saving.'));
  rows.push(h('p', { class: 'small warn-text' }, 'Anyone with the link and token has full control. Share only with people you trust.'));
  return h('div', { class: 'settings-remote' }, rows);
}

export default function settings(ctx) {
  if (!st.loaded && !st.loading) load(ctx);
  const head = pageHead('Settings', 'Remote control, updates and how the runner works.');
  if (!st.loaded) return h('div', { class: 'page' }, head, h('p', { class: 'muted' }, 'Loading settings…'));
  if (st.status === 404) return h('div', { class: 'page' }, head, empty('Settings are not available', 'This dashboard server does not provide /api/settings yet (HTTP 404). Update the engine and reload.', 'alert'));
  if (!st.data) return h('div', { class: 'page' }, head, empty('Could not load settings', `GET /api/settings failed${st.status ? ` (HTTP ${st.status})` : ''}.`, 'alert',
    h('button', { type: 'button', class: 'btn', onClick: () => { st.loaded = false; ctx.rerender(); } }, 'Retry')));
  const d = st.draft;
  const conc = h('input', { id: 'set-concurrency', type: 'number', class: 'input input-sm', min: 1, max: 5, step: 1, value: String(d.concurrency), 'data-key': 'set-concurrency' });
  conc.addEventListener('change', () => { d.concurrency = Number(conc.value); });
  const runtime = h('select', { id: 'set-runtime', class: 'input select', 'data-key': 'set-runtime' },
    RUNTIMES.map((o) => h('option', { value: o.value, selected: o.value === d.runtime }, o.label)));
  runtime.addEventListener('change', () => { d.runtime = runtime.value; });
  return h('div', { class: 'page' }, head,
    h('form', { class: 'settings-grid', onSubmit: (e) => { e.preventDefault(); save(ctx); } },
      card('Remote control', [
        toggle('Allow control from other machines on this network', d.remote_control, (v) => { d.remote_control = v; if (v && !st.share) loadShare(ctx); else ctx.rerender(); }, 'set-remote'),
        d.remote_control ? remoteInfo() : null]),
      card('Updates', toggle('Install AxonLoop updates automatically', d.auto_update, (v) => { d.auto_update = v; }, 'set-auto-update')),
      card('Runner', h('div', { class: 'settings-fields' },
        h('label', { class: 'field', for: 'set-runtime' }, h('span', { class: 'field-label' }, 'Runtime')), runtime,
        h('label', { class: 'field', for: 'set-concurrency' }, h('span', { class: 'field-label' }, 'Concurrency limit (1 to 5 agents)')), conc)),
      h('div', { class: 'row gap-s' },
        h('button', { type: 'submit', class: 'btn btn-primary', disabled: st.saving, 'aria-busy': st.saving ? 'true' : null }, 'Save settings'),
        h('button', { type: 'button', class: 'btn', onClick: () => { st.draft = fromData(st.data); ctx.rerender(); } }, 'Reset'))));
}
