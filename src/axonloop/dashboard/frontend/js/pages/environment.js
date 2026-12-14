// Environment: .env files, project commands, what is still needed, speed-ups and the blocker playbook. Names and statuses only, never a .env value.
import { h } from '../core/dom.js';
import { pageHead, card, empty, stat, code } from '../components/ui.js';
import { icon } from '../components/icons.js';
import { tryJson } from '../components/headerbar.js';
import { act, actionButton } from '../components/actions.js';

const st = { loaded: false, loading: false, status: 0, data: null, last: null };

const chip = (cls, text, title) => h('span', { class: ['chip', cls], title: title || null }, text);
const ok = (yes, text) => chip(yes ? 'test-pass' : 'test-fail', text);
const warn = (text, title) => chip('test-stale', text, title);
const names = (list, max = 6) => (list.length ? list.slice(0, max).join(', ') + (list.length > max ? ` +${list.length - max}` : '') : null);

async function load(ctx, force = false) {
  if (st.loading) return;
  st.loading = true;
  if (force) { st.loaded = false; ctx.rerender(); }
  const res = await tryJson('/api/envcmds');
  st.loading = false; st.loaded = true; st.status = res.status;
  st.data = res.ok ? res.data : null;
  ctx.rerender();
}

function summary(r) {
  if (!r || !r.done) return null;
  if (!r.done.length) return 'Nothing needed changing.';
  const bits = r.done.map((x) => {
    if (x.env) return `${x.env}${x.created ? ' created' : ''}${x.added?.length ? ` +${x.added.length} key${x.added.length > 1 ? 's' : ''}` : ''}${x.generated?.length ? ` (generated ${x.generated.join(', ')})` : ''}${x.error ? `: ${x.error}` : ''}`;
    if (x.files) return `${x.id}: ${x.files.join(', ') || 'no change'}`;
    if (x.command) return `${x.command}${x.ok ? '' : x.needs_authorization ? ' (needs authorization)' : ' (failed, see the log)'}`;
    if (x.skipped) return `${x.id}: ${x.skipped}`;
    return `${x.id}: exit ${x.exit_code} in ${x.seconds}s`;
  });
  return bits.join(' · ');
}

async function run(ctx, key, body, label) {
  const r = await act(ctx, key, '/api/envcmds', body, (res) => `${label}: ${summary(res)}`);
  if (r && r.env) { st.data = r; st.last = summary(r); ctx.rerender(); }
}

function envRow(e) {
  if (e.error) return h('tr', {}, h('td', { class: 'mono small' }, e.file), h('td', { colspan: 5 }, warn(e.error)));
  const issues = [];
  if (e.missing.length) issues.push(['missing', e.missing]);
  if (e.empty.length) issues.push(['empty', e.empty]);
  if (e.placeholders.length) issues.push(['placeholder', e.placeholders]);
  return h('tr', {},
    h('td', { class: 'mono small' }, e.file),
    h('td', {}, e.exists ? ok(true, 'present') : e.example ? ok(false, 'missing') : chip('', 'no example')),
    h('td', {}, e.exists ? String(e.keys) : '-'),
    h('td', {}, e.gitignored === null ? '-' : e.gitignored ? ok(true, 'ignored') : ok(false, 'tracked by git')),
    h('td', {}, issues.length ? h('div', { class: 'stack-xs' }, issues.map(([k, l]) => h('div', { class: 'small' }, h('strong', {}, `${k}: `), names(l)))) : h('span', { class: 'muted' }, 'complete')),
    h('td', {}, e.needs_value?.length ? h('span', { class: 'warn-text' }, names(e.needs_value)) : h('span', { class: 'muted' }, '-'),
      e.stale_config_cache ? chip('test-stale', 'stale config cache', 'config:cache is older than .env: run php artisan config:clear') : null,
      e.app_key === 'empty' ? chip('test-stale', 'APP_KEY empty') : null));
}

function envCard(ctx, d) {
  const sync = actionButton({ key: 'env-sync', label: 'Complete .env files', iconName: 'refresh', cls: 'btn btn-primary', dataKey: 'env-sync',
    disabled: !d.env.some((e) => e.example), reason: 'No .env.example found',
    onClick: () => run(ctx, 'env-sync', { action: 'sync' }, 'Environment') });
  const body = d.env.length
    ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, ['File', 'Status', 'Keys', 'Git', 'Gaps', 'Owner must fill'].map((t) => h('th', {}, t)))),
      h('tbody', {}, d.env.map(envRow))))
    : h('p', { class: 'muted small' }, 'No .env or .env.example in the project root or its direct sub-folders.');
  return card('Environment files', body, { action: sync,
    sub: 'Completing a file adds missing keys from .env.example and generates APP_KEY for Laravel. Existing values are never changed, and no value is shown here.' });
}

function needRow(n) {
  const who = n.owner ? ok(false, 'owner') : n.auto ? ok(true, 'auto-fixable') : warn('manual');
  return h('li', { class: 'row gap-s wrap' }, who, h('span', {}, n.what), h('code', { class: 'small' }, n.how));
}

function commandsCard(ctx, d) {
  const auto = d.needed.filter((n) => n.auto);
  const fix = actionButton({ key: 'env-fix', label: 'Fix what can be fixed', iconName: 'bolt', cls: 'btn', dataKey: 'env-fix', disabled: !auto.length,
    reason: 'Nothing auto-fixable is needed',
    onClick: () => run(ctx, 'env-fix', { action: 'fix' }, 'Fix') });
  const rows = d.commands.map((c) => h('tr', {},
    h('td', {}, c.id), h('td', { class: 'mono small' }, c.unit),
    h('td', { class: 'mono small' }, c.argv.join(' ')),
    h('td', {}, c.ready ? ok(true, 'ready') : ok(false, 'not ready')),
    h('td', { class: 'small' }, c.needs.length ? c.needs.join(', ') : h('span', { class: 'muted' }, '-'))));
  const body = d.commands.length
    ? h('div', { class: 'stack' },
      h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, ['Command', 'Folder', 'Runs', 'State', 'Needs'].map((t) => h('th', {}, t)))), h('tbody', {}, rows))),
      d.needed.length ? h('div', {}, h('h3', { class: 'small' }, 'Still needed'), h('ul', { class: 'plain-list' }, d.needed.map(needRow))) : h('p', { class: 'muted small' }, 'Nothing is missing.'))
    : h('p', { class: 'muted small' }, 'No Laravel, PHP, Rust, Node, Go or Python project found. Add commands in .axonloop/config/commands.json.');
  return card('Project commands', body, { action: fix, sub: 'Detected from the project files. Fixing installs dependencies and clears a stale cache: the same steps the autonomous runner would take.' });
}

function speedCard(ctx, d) {
  if (!d.speed.length) return card('Speed-ups', h('p', { class: 'muted small' }, 'No suggestions for this project right now.'));
  const safe = d.speed.filter((s) => s.risk === 'safe' && s.applicable);
  const all = actionButton({ key: 'speed-safe', label: 'Apply the safe ones', iconName: 'bolt', cls: 'btn', dataKey: 'speed-safe', disabled: !safe.length,
    reason: 'No safe speed-up is pending', onClick: () => run(ctx, 'speed-safe', { action: 'speed', ids: safe.map((s) => s.id) }, 'Speed-ups') });
  const riskChip = (r) => chip(r === 'safe' ? 'test-pass' : r === 'measure' ? 'test-stale' : 'test-fail', r,
    r === 'safe' ? 'Reversible and local' : r === 'measure' ? 'Benchmark it first' : 'Changes behaviour');
  const rows = d.speed.map((s) => h('li', { class: 'speed-item' },
    h('div', { class: 'row gap-s wrap' }, riskChip(s.risk), h('strong', {}, s.title), s.unit && s.unit !== '.' ? h('span', { class: 'muted small mono' }, s.unit) : null),
    h('p', { class: 'muted small' }, s.why),
    s.applicable && s.risk !== 'safe'
      ? actionButton({ key: 'speed-' + s.id, label: 'Apply', cls: 'btn sm', dataKey: 'speed-' + s.id,
        onClick: () => { if (window.confirm(`${s.title}\n\n${s.risk === 'tradeoff' ? 'This changes behaviour.' : 'Benchmark before and after.'} Apply it?`)) run(ctx, 'speed-' + s.id, { action: 'speed', ids: [s.id] }, s.title); } })
      : null));
  return card('Speed-ups', h('ul', { class: 'plain-list' }, rows), { action: all,
    sub: 'Safe changes apply in one click. The rest change behaviour or need a benchmark, so each asks first.' });
}

function playbookCard(d) {
  const rows = d.playbook.map((p) => h('tr', {},
    h('td', { class: 'mono small' }, p.id), h('td', { class: 'small' }, p.cause), h('td', { class: 'small' }, p.fix),
    h('td', {}, p.owner ? ok(false, 'owner') : p.auto ? ok(true, 'auto') : warn('manual'))));
  return card('Blocker playbook', h('details', {}, h('summary', {}, `${d.playbook.length} known blockers and what to do about each`),
    h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, ['Id', 'Cause', 'Fix', 'Who'].map((t) => h('th', {}, t)))), h('tbody', {}, rows)))),
  { sub: 'When an unattended run hits one of these it fixes it itself, or parks the task with one precise request and keeps going.' });
}

export default function environment(ctx) {
  if (!st.loaded && !st.loading) load(ctx);
  const refresh = h('button', { type: 'button', class: 'btn sm', 'data-key': 'env-refresh', disabled: st.loading, onClick: () => load(ctx, true) }, icon('refresh', { size: 15 }), 'Check again');
  const head = pageHead('Environment', 'Env files, project commands, what is missing and how to go faster. No .env value is ever shown.', refresh);
  if (!st.loaded) return h('div', { class: 'page' }, head, h('p', { class: 'muted' }, 'Checking the project…'));
  if (!st.data) return h('div', { class: 'page' }, head, empty('Could not load the environment', `GET /api/envcmds failed${st.status ? ` (HTTP ${st.status})` : ''}. Update the engine and reload.`, 'alert',
    h('button', { type: 'button', class: 'btn', onClick: () => load(ctx, true) }, 'Retry')));
  const d = st.data;
  const needValue = [...new Set(d.env.flatMap((e) => e.needs_value || []))];
  const owner = d.needed.filter((n) => n.owner).length;
  return h('div', { class: 'page' }, head,
    h('div', { class: 'stats stats-row' },
      stat('Stack', d.stack.length ? d.stack.join(', ') : 'none detected'),
      stat('Commands', d.ready ? 'Ready' : d.commands.length ? 'Not ready' : 'None', { tone: d.ready ? 'done' : d.commands.length ? 'blocked' : '' }),
      stat('Waiting on you', String(owner + (needValue.length ? 1 : 0)), { tone: owner || needValue.length ? 'review' : 'done', hint: needValue.length ? `${needValue.length} .env key${needValue.length > 1 ? 's' : ''} need a value` : 'nothing for the owner' }),
      stat('Disk free', `${d.disk_free_gib} GiB`, { tone: d.disk_free_gib < 1 ? 'blocked' : '' })),
    st.last ? h('div', { class: 'card' }, h('p', { class: 'small' }, `Last action: ${st.last}`)) : null,
    envCard(ctx, d), commandsCard(ctx, d), speedCard(ctx, d), playbookCard(d),
    h('p', { class: 'muted small' }, 'From the terminal: ', code('python .axonloop/axonloop.py commands check', { label: 'Copy command' })));
}
