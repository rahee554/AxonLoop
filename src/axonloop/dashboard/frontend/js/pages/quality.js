// Quality: registered tests and their latest runs, coverage gaps, findings.
import { h } from '../core/dom.js';
import { taskRef, severityChip, pill, taskStatus } from '../components/badges.js';
import { pageHead, card, empty, stat } from '../components/ui.js';
import { latestRun } from '../core/model.js';
import { ago, duration, isoTitle } from '../core/format.js';

const SEV_RANK = { critical: 0, high: 1, medium: 2, low: 3 };

function testsCard(d, ctx) {
  if (!d.tests.length) return card('Tests', empty('No tests registered', 'Agents register real test commands with axonloop.py quality register before completing tasks.', 'quality'), { cls: 'span-2' });
  const rows = [...d.tests].sort((a, b) => {
    const ra = latestRun(a); const rb = latestRun(b);
    const rank = (r) => (!r ? 1 : r.status === 'pass' ? 2 : 0);
    return rank(ra) - rank(rb) || a.id.localeCompare(b.id, undefined, { numeric: true });
  });
  return card('Tests', h('div', { class: 'table-wrap', role: 'region', 'aria-label': 'Tests', tabindex: 0, 'data-keep-scroll': 'tests' }, h('table', { class: 'table' },
    h('thead', {}, h('tr', {}, ['Test', 'Tasks', 'Latest', 'Duration', 'Ran', 'Runs', 'Required'].map((c) => h('th', { scope: 'col' }, c)))),
    h('tbody', {}, rows.map((t) => {
      const r = latestRun(t);
      return h('tr', {},
        h('td', { class: 'mono' }, t.id),
        h('td', {}, h('span', { class: 'row gap-xs wrap' }, (t.tasks || []).map((id) => taskRef(id, ctx)))),
        h('td', {}, r ? h('span', { class: `chip test-${r.status}` }, r.status) : h('span', { class: 'chip' }, 'never run')),
        h('td', { class: 'num' }, r ? duration(r.seconds) || '<1s' : '—'),
        h('td', { class: 'muted nowrap', title: r ? isoTitle(r.at) : '' }, r ? ago(r.at) : '—'),
        h('td', { class: 'num' }, (t.runs || []).length),
        h('td', {}, t.required === false ? 'optional' : 'required'));
    })))), { cls: 'span-2', sub: 'Latest run per registered test. Stale means files changed after the run.' });
}

function gapsCard(s, d, ctx) {
  const gaps = s.tasks.filter((t) => t.status !== 'cancelled' && !(d.testsByTask.get(t.id) || []).length)
    .sort((a, b) => ['review', 'running', 'blocked', 'planned', 'done'].indexOf(a.status) - ['review', 'running', 'blocked', 'planned', 'done'].indexOf(b.status));
  return card('Coverage gaps', gaps.length ? h('ul', { class: 'plain-list divided' }, gaps.slice(0, 40).map((t) => h('li', { class: 'row gap-s' },
    taskRef(t.id, ctx), h('span', { class: 'ellipsis' }, t.title), h('span', { class: 'spacer' }), taskStatus(t))))
    : empty('Every task has a test', null, 'check'),
  { sub: gaps.length ? `${gaps.length} task(s) without a registered test. In-flight work first.` : '' });
}

function findingsCard(d, ctx) {
  const list = [...d.findings].sort((a, b) => (SEV_RANK[a.severity] ?? 9) - (SEV_RANK[b.severity] ?? 9) || (b.updated || '').localeCompare(a.updated || ''));
  return card('Findings', list.length ? h('ul', { class: 'findings' }, list.map((f) => h('li', { class: `finding sev-border-${f.severity}` },
    h('div', { class: 'row gap-s wrap' }, severityChip(f.severity), h('strong', {}, f.title), h('span', { class: 'spacer' }), pill(f.status, ['verified', 'dismissed'].includes(f.status) ? '' : 'warn')),
    h('p', { class: 'muted small mono-wrap' }, f.evidence),
    h('div', { class: 'row gap-s wrap small' }, h('span', { class: 'muted' }, 'Affects'), (f.tasks || []).map((id) => taskRef(id, ctx)),
      f.fix_task ? [h('span', { class: 'muted' }, '· fix'), taskRef(f.fix_task, ctx)] : null,
      h('span', { class: 'muted' }, `· ${f.source} · ${ago(f.updated)}`)))))
    : empty('No findings', 'Failed test runs and review findings are triaged here.', 'check'),
  { sub: 'Findings must be triaged and independently verified before affected tasks complete.' });
}

export default function quality(ctx) {
  const { state: s, d } = ctx;
  const passing = d.tests.filter((t) => latestRun(t)?.status === 'pass').length;
  const never = d.tests.filter((t) => !latestRun(t)).length;
  return h('div', { class: 'page' },
    pageHead('Quality', 'Evidence that work is actually verified.'),
    h('div', { class: 'stats stats-row' },
      stat('Tests', d.tests.length), stat('Passing', passing, { tone: passing ? 'done' : '' }),
      stat('Failing or stale', d.failingTests.length, { tone: d.failingTests.length ? 'blocked' : '' }),
      stat('Never run', never), stat('Open findings', d.openFindings.length, { tone: d.openFindings.length ? 'review' : '' })),
    h('div', { class: 'grid' }, testsCard(d, ctx), findingsCard(d, ctx), gapsCard(s, d, ctx)));
}
