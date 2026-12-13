// Tests: run the project's configured test command from the dashboard, keep the runs, read their output.
import { h } from '../core/dom.js';
import { pageHead, card, empty, stat, code } from '../components/ui.js';
import { actionButton, act } from '../components/actions.js';
import { remote, invalidate } from '../core/data.js';
import { ago, duration, isoTitle } from '../core/format.js';

const LABEL = { pass: 'Passed', fail: 'Failed', error: 'Error', timeout: 'Timed out', running: 'Running', interrupted: 'Interrupted' };
const chip = (st) => h('span', { class: ['chip', st === 'pass' ? 'test-pass' : st === 'running' ? 'test-stale' : 'test-fail'] }, LABEL[st] || st);
const text = (argv) => (argv || []).map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(' ');

function commandCard(c, ctx, ui) {
  const input = h('input', { type: 'text', class: 'input', value: ui.cmd ?? (c.configured ? text(c.argv) : ''), placeholder: c.configured ? '' : text(c.argv) || 'e.g. python -m unittest discover -s tests',
    'aria-label': 'Test command', 'data-key': 'test-command', spellcheck: 'false', autocomplete: 'off' });
  input.addEventListener('input', () => { ui.cmd = input.value; });
  const save = () => act(ctx, 'test-command', '/api/tests/command', { command: input.value }, 'Test command saved.').then(() => { ui.cmd = undefined; invalidate(ctx, '/api/tests'); });
  return card('Test command', h('div', { class: 'stack-s' },
    h('div', { class: 'row gap-s' }, input, actionButton({ key: 'test-command', label: 'Save', cls: 'btn sm', onClick: save })),
    h('p', { class: 'muted small' }, c.argv ? `${c.source}. Leave empty to use the detected default.` : `${c.source}`),
    h('p', { class: 'muted small' }, 'Stored as testing.command in .axonloop/config/environment.json. The dashboard never runs anything else.')));
}

function output(ctx, ui, id, running) {
  const e = remote(ctx, `/api/tests/runs/${id}?tail=500`, running ? 1500 : 60000);
  const body = e.data
    ? h('pre', { class: 'log-list test-output', tabindex: 0, role: 'log', 'aria-label': `Output of ${id}`, 'data-keep-scroll': 'test-output' }, e.data.output || '(no output)')
    : e.err ? empty('Could not load the output', e.err, 'alert') : h('p', { class: 'muted' }, 'Loading…');
  if (e.data && running) requestAnimationFrame(() => { const el = document.querySelector('.test-output'); if (el) el.scrollTop = el.scrollHeight; });
  return card(`Output · ${id}`, h('div', { class: 'stack-s' }, body, e.data?.run?.truncated ? h('p', { class: 'muted small' }, 'Showing the last 500 lines.') : null,
    e.data?.run?.argv ? code(text(e.data.run.argv), { label: 'Copy command' }) : null), { cls: 'span-2' });
}

export default function tests(ctx) {
  const { ui } = ctx;
  const live = ctx.state.testruns?.running;
  const e = remote(ctx, '/api/tests/runs', live ? 1500 : 10000);
  const d = e.data;
  const run = actionButton({ key: 'test-run', label: live ? 'Running…' : 'Run tests', iconName: 'play', cls: 'btn btn-primary', disabled: !!live || (d && !d.command.argv),
    reason: live ? 'A run is in progress' : 'No test command', dataKey: 'run-tests',
    onClick: () => act(ctx, 'test-run', '/api/tests/run', {}, 'Test run started.').then((r) => { if (r) { ui.selected = r.id; invalidate(ctx, '/api/tests'); ctx.soft(); } }) });
  const head = pageHead('Tests', 'Run the project tests and keep every run.', run);
  if (!d) return h('div', { class: 'page' }, head, e.err ? empty('Could not load test runs', e.err, 'alert') : h('p', { class: 'muted' }, 'Loading…'));
  const runs = d.runs;
  const selected = runs.find((r) => r.id === ui.selected) || runs[0];
  const passed = runs.filter((r) => r.status === 'pass').length;
  const last = runs[0];
  const rows = runs.map((r) => h('tr', { class: [r.id === selected?.id && 'is-current'] },
    h('td', {}, h('button', { type: 'button', class: 'btn btn-ghost sm mono', 'data-key': `run-${r.id}`, onClick: () => { ui.selected = r.id; ctx.rerender(); } }, r.id)),
    h('td', {}, chip(r.status)),
    h('td', { class: 'muted nowrap', title: isoTitle(r.started) }, ago(r.started)),
    h('td', { class: 'num' }, r.seconds != null ? duration(r.seconds) || '<1s' : '…'),
    h('td', { class: 'num' }, r.exit_code ?? '—')));
  return h('div', { class: 'page' }, head,
    h('div', { class: 'stats stats-row' },
      stat('Last run', last ? LABEL[last.status] || last.status : 'None', { tone: !last ? '' : last.status === 'pass' ? 'done' : last.status === 'running' ? 'running' : 'blocked', hint: last ? ago(last.started) : '' }),
      stat('Runs kept', runs.length), stat('Passed', passed, { tone: passed ? 'done' : '' }), stat('Failed', runs.filter((r) => ['fail', 'error', 'timeout'].includes(r.status)).length, { tone: 'blocked' })),
    h('div', { class: 'grid' }, commandCard(d.command, ctx, ui),
      card('Runs', runs.length ? h('div', { class: 'table-wrap', role: 'region', 'aria-label': 'Test runs', tabindex: 0, 'data-keep-scroll': 'test-runs' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, ['Run', 'Result', 'Started', 'Time', 'Exit'].map((c) => h('th', { scope: 'col' }, c)))), h('tbody', {}, rows)))
        : empty('No runs yet', 'Press Run tests. Output and timing are kept here.', 'tests'), { sub: 'Newest first; the last 50 are kept under .axonloop/runtime/test-runs.' }),
      selected ? output(ctx, ui, selected.id, selected.status === 'running') : null));
}
