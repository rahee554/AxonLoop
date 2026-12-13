// Logs: runner, maintenance and hook logs with tail and filter.
import { h } from '../core/dom.js';
import { pageHead, card, empty, segmented, searchInput, select, copyText } from '../components/ui.js';
import { icon } from '../components/icons.js';
import { remote } from '../core/data.js';
import { bytes, ago } from '../core/format.js';

const TAILS = [100, 300, 1000];

export default function logs(ctx) {
  const { ui } = ctx;
  ui.source ||= 'runner'; ui.tail ||= 300; ui.q ??= '';
  const idx = remote(ctx, '/api/logs', 5000);
  const sources = idx.data?.sources || [];
  const cur = sources.find((x) => x.id === ui.source);
  const file = cur?.files.some((f) => f.name === ui.file) ? ui.file : cur?.files[0]?.name;
  const qs = new URLSearchParams({ tail: String(ui.tail), q: ui.q, ...(file ? { file } : {}) });
  const e = remote(ctx, `/api/logs/${ui.source}?${qs}`, 2500);
  const d = e.data || ui.last;
  if (e.data) ui.last = e.data;
  const lines = d?.lines || [];
  const list = h('ol', { class: 'log-list log-page', role: 'log', 'aria-label': `${ui.source} log`, tabindex: 0, 'data-key': 'log-list' },
    lines.length ? lines.map((l) => h('li', {}, l)) : h('li', { class: 'muted' }, e.err || (d ? (ui.q ? 'No lines match the filter.' : 'This log is empty.') : 'Loading…')));
  list.addEventListener('scroll', () => { ui.stick = list.scrollTop + list.clientHeight >= list.scrollHeight - 8; });
  requestAnimationFrame(() => { if (ui.stick !== false) list.scrollTop = list.scrollHeight; });
  const controls = h('div', { class: 'row gap-s wrap log-controls' },
    segmented('Log source', sources.length ? sources.map((x) => ({ value: x.id, label: x.label, count: x.files.length ? undefined : 0 })) : [{ value: 'runner', label: 'Runner' }], ui.source,
      (v) => { ui.source = v; ui.file = undefined; ui.stick = true; ctx.rerender(); }),
    cur && cur.files.length > 1 ? select('Log file', cur.files.map((f) => ({ value: f.name, label: `${f.name} (${bytes(f.size)})` })), file, (v) => { ui.file = v; ctx.rerender(); }, 'log-file') : null,
    searchInput(ui.q, (v) => { ui.q = v.trim(); ctx.soft(); }, 'Filter lines', 'log-filter'),
    select('Lines to show', TAILS.map((n) => ({ value: String(n), label: `Last ${n}` })), String(ui.tail), (v) => { ui.tail = Number(v); ctx.rerender(); }, 'log-tail'),
    h('button', { type: 'button', class: 'btn sm', 'data-key': 'log-copy', onClick: () => copyText(lines.join('\n')) }, icon('copy', { size: 15 }), 'Copy'));
  const meta = d?.file ? `${d.file} · ${bytes(d.size || 0)} · showing ${lines.length} of ${d.matched}${ui.q ? ` matching "${ui.q}"` : ''}${cur?.files[0]?.mtime ? ` · updated ${ago(cur.files[0].mtime)}` : ''}` : '';
  return h('div', { class: 'page' }, pageHead('Logs', 'Runner output, maintenance runs and Claude hook events.'),
    card(null, h('div', { class: 'stack-s' }, controls, d && !d.file ? empty('No log yet', `Nothing has written the ${ui.source} log in this project.`, 'logs') : list,
      meta ? h('p', { class: 'muted small' }, meta) : null)));
}
