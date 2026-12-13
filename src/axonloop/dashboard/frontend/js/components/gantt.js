// Gantt chart from insights.timeline. Started work is drawn on a real time axis; unstarted tasks are
// forecast as ghost bars after "now", staggered by dependency depth (an ordering, not an estimate).
import { h } from '../core/dom.js';
import { toMs, clock, day, duration, dateTime } from '../core/format.js';
import { STATUS_LABEL } from '../core/model.js';

const HOUR = 3600e3;
export const ZOOMS = {
  hour: { label: 'Hour', pxPerHour: 240, tick: HOUR / 4, slot: HOUR / 2 },
  day: { label: 'Day', pxPerHour: 24, tick: 3 * HOUR, slot: 6 * HOUR },
  week: { label: 'Week', pxPerHour: 4, tick: 24 * HOUR, slot: 24 * HOUR },
};
const ORDER = ['hour', 'day', 'week'];
const MAX_WIDTH = 24000;

const tz = (ms) => new Date(ms).getTimezoneOffset() * 60e3;
const floorTo = (ms, step) => Math.floor((ms - tz(ms)) / step) * step + tz(ms);
const ceilTo = (ms, step) => Math.ceil((ms - tz(ms)) / step) * step + tz(ms);

function tickLabel(ms, zoom) {
  if (zoom === 'week') return day(ms);
  if (zoom === 'day') return new Date(ms).getHours() === 0 ? day(ms) : clock(ms);
  return clock(ms);
}

/** Pick a zoom that fits the started work in a sensible width. */
export function autoZoom(rows, now = Date.now()) {
  const starts = rows.map((r) => toMs(r.started)).filter(Boolean);
  if (!starts.length) return 'day';
  const span = now - Math.min(...starts);
  return span < 10 * HOUR ? 'hour' : span < 12 * 24 * HOUR ? 'day' : 'week';
}

export function gantt(timeline, ctx, requested) {
  const now = Date.now();
  const status = (r) => {
    const t = ctx.d.byId.get(r.id);
    return r.status === 'planned' ? (t?.ready ? 'ready' : 'waiting') : r.status;
  };
  const started = timeline.filter((r) => r.status !== 'planned' && toMs(r.started))
    .map((r) => {
      const s = toMs(r.started);
      const end = toMs(r.finished) || (r.status === 'done' ? toMs(r.updated) : now);
      return { ...r, s, e: Math.max(end || now, s), sub: toMs(r.submitted), view: status(r) };
    }).sort((a, b) => a.s - b.s);
  const planned = timeline.filter((r) => r.status === 'planned' || !toMs(r.started))
    .map((r) => ({ ...r, depth: ctx.d.depth.get(r.id) || 0, view: status(r), prio: ctx.d.byId.get(r.id)?.priority ?? 50 }))
    .sort((a, b) => a.depth - b.depth || b.prio - a.prio || a.id.localeCompare(b.id, undefined, { numeric: true }));
  const minDepth = planned.length ? planned[0].depth : 0;

  let zoom = requested;
  let note = '';
  let z; let start; let end; let width;
  for (let i = ORDER.indexOf(zoom); i < ORDER.length; i++) {
    zoom = ORDER[i]; z = ZOOMS[zoom];
    const maxRel = planned.length ? planned[planned.length - 1].depth - minDepth : -1;
    start = floorTo(Math.min(now, ...started.map((r) => r.s)) - z.tick / 2, z.tick);
    end = ceilTo(Math.max(now + (maxRel + 1) * z.slot, ...started.map((r) => r.e)) + z.tick / 2, z.tick);
    width = ((end - start) / HOUR) * z.pxPerHour;
    if (width <= MAX_WIDTH) break;
  }
  if (zoom !== requested) note = `Range too long for ${ZOOMS[requested].label.toLowerCase()} zoom; showing ${ZOOMS[zoom].label.toLowerCase()}.`;
  const x = (ms) => ((ms - start) / HOUR) * z.pxPerHour;
  const px = (n) => `${Math.round(n)}px`;

  const ticks = [];
  for (let t = start; t <= end; t += z.tick) ticks.push(t);
  const nowX = x(now);
  const axis = h('div', { class: 'g-axis' }, ticks.filter((t) => Math.abs(x(t) + 24 - nowX) > 46).map((t) => {
    const el = h('span', { class: 'g-tick' }, tickLabel(t, zoom));
    el.style.left = px(x(t));
    return el;
  }));
  const nowLabel = h('span', { class: 'g-now-label' }, 'now');
  nowLabel.style.left = px(x(now));
  axis.append(nowLabel);
  axis.style.width = px(width);

  const grid = h('div', { class: 'g-grid', 'aria-hidden': 'true' }, ticks.map((t) => {
    const el = h('span', { class: 'g-line' });
    el.style.left = px(x(t));
    return el;
  }));
  const nowLine = h('span', { class: 'g-now' });
  nowLine.style.left = px(x(now));
  grid.append(nowLine);
  grid.style.width = px(width);

  const row = (r, bar, sub) => {
    const track = h('div', { class: 'g-track' }, bar);
    track.style.width = px(width);
    return h('div', { class: ['g-row', ctx.d.criticalSet.has(r.id) && 'is-critical'] },
      h('button', { type: 'button', class: 'g-label', 'data-key': `g-${r.id}`, onClick: () => ctx.openTask(r.id), title: `${r.id}: ${r.title}` },
        h('span', { class: `dot st-${r.view}`, 'aria-hidden': 'true' }), h('span', { class: 'mono' }, r.id),
        h('span', { class: 'g-label-title' }, r.title), h('span', { class: 'sr-only' }, `, ${STATUS_LABEL[r.view]}, ${sub}`)),
      track);
  };

  const rows = started.map((r) => {
    const bar = h('div', { class: `g-bar st-${r.view}`, title: `${r.id} · ${STATUS_LABEL[r.view]} · ${dateTime(r.s)} → ${r.finished ? dateTime(r.e) : 'now'}`, onClick: () => ctx.openTask(r.id) });
    const w = Math.max(6, x(r.e) - x(r.s));
    bar.style.left = px(x(r.s));
    bar.style.width = px(w);
    if (r.sub && r.sub >= r.s && r.sub <= r.e) {
      const seg = h('span', { class: 'g-review' });
      seg.style.left = px(x(r.sub) - x(r.s));
      bar.append(seg);
    }
    const label = h('span', { class: 'g-dur' }, duration((r.e - r.s) / 1000));
    label.style.left = px(x(r.s) + w + 6);
    return row(r, [bar, label], `${duration((r.e - r.s) / 1000)}`);
  });
  const ghosts = planned.map((r) => {
    const s = now + (r.depth - minDepth) * z.slot + z.slot * 0.08;
    const bar = h('div', { class: `g-bar g-ghost st-${r.view}`, title: `${r.id} · ${STATUS_LABEL[r.view]} · dependency depth ${r.depth}`, onClick: () => ctx.openTask(r.id) });
    bar.style.left = px(x(s));
    bar.style.width = px(Math.max(8, x(s + z.slot * 0.84) - x(s)));
    return row(r, bar, `not started, dependency depth ${r.depth}`);
  });

  const chart = h('div', { class: 'gantt' },
    h('div', { class: 'g-head' }, h('div', { class: 'g-corner' }, 'Task'), axis),
    h('div', { class: 'g-body' }, grid,
      rows.length ? h('div', { class: 'g-sep' }, h('span', {}, 'Started work')) : null, rows,
      ghosts.length ? h('div', { class: 'g-sep' }, h('span', {}, 'Not started · ordered by dependency depth')) : null, ghosts));
  return { node: h('div', { class: 'gantt-wrap', 'data-keep-scroll': 'gantt', role: 'region', 'aria-label': 'Gantt chart', tabindex: 0 }, chart), zoom, note, nowX: x(now) };
}
