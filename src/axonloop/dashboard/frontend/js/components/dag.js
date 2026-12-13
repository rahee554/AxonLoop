// Layered dependency graph: one column per dependency depth, barycentre ordering, critical path highlighted.
import { svg } from '../core/dom.js';
import { STATUS_LABEL, viewStatus } from '../core/model.js';

const W = 196; const H = 56; const GX = 60; const GY = 14; const PAD = 16;
const clip = (s, n) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

export function dag(tasks, ctx) {
  const nodes = tasks.filter((t) => t.status !== 'cancelled');
  const ids = new Set(nodes.map((t) => t.id));
  const layers = [];
  for (const t of nodes) {
    const d = ctx.d.depth.get(t.id) || 0;
    (layers[d] ||= []).push(t);
  }
  const pos = new Map();
  layers.forEach((layer, d) => {
    const score = (t) => {
      const ys = t.deps.filter((x) => pos.has(x)).map((x) => pos.get(x).i);
      return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : -1;
    };
    layer.sort((a, b) => score(a) - score(b) || (b.priority ?? 50) - (a.priority ?? 50) || a.id.localeCompare(b.id, undefined, { numeric: true }));
    layer.forEach((t, i) => pos.set(t.id, { i, x: PAD + d * (W + GX), y: PAD + i * (H + GY) }));
  });
  const width = PAD * 2 + layers.length * (W + GX) - GX;
  const height = PAD * 2 + Math.max(1, ...Array.from(layers, (l) => (l ? l.length : 0))) * (H + GY) - GY;
  const cIndex = new Map(ctx.d.critical.map((id, i) => [id, i]));
  const isCritEdge = (a, b) => cIndex.has(a) && cIndex.get(a) + 1 === cIndex.get(b);

  const edges = [];
  for (const t of nodes) for (const dep of t.deps) {
    if (!ids.has(dep) || !pos.has(dep)) continue;
    const a = pos.get(dep); const b = pos.get(t.id);
    const x1 = a.x + W; const y1 = a.y + H / 2; const x2 = b.x - 4; const y2 = b.y + H / 2; const mid = (x1 + x2) / 2;
    const crit = isCritEdge(dep, t.id);
    edges.push(svg('path', { class: ['dag-edge', crit && 'is-critical'], d: `M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`, 'marker-end': `url(#${crit ? 'dag-arrow-crit' : 'dag-arrow'})` }));
  }
  const open = (id) => ctx.openTask(id);
  const nodeEls = nodes.map((t) => {
    const p = pos.get(t.id); const st = viewStatus(t); const crit = ctx.d.criticalSet.has(t.id);
    return svg('g', {
      class: ['dag-node', `st-${st}`, crit && 'is-critical'], transform: `translate(${p.x} ${p.y})`, tabindex: 0, role: 'button',
      'aria-label': `${t.id}: ${t.title}, ${STATUS_LABEL[st]}${crit ? ', critical path' : ''}`, 'data-key': `dag-${t.id}`,
      onClick: () => open(t.id), onKeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(t.id); } },
    },
    svg('rect', { class: 'dag-box', width: W, height: H, rx: 9 }),
    svg('rect', { class: 'dag-stripe', width: 4, height: H - 16, x: 7, y: 8, rx: 2 }),
    svg('text', { class: 'dag-id', x: 20, y: 22 }, t.id),
    svg('text', { class: 'dag-status', x: W - 12, y: 22, 'text-anchor': 'end' }, STATUS_LABEL[st]),
    svg('text', { class: 'dag-title', x: 20, y: 41 }, clip(t.title, 27)),
    svg('title', {}, `${t.id}: ${t.title}`));
  });
  const marker = (id) => svg('marker', { id, viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' },
    svg('path', { d: 'M0 0L8 4L0 8z' }));
  return svg('svg', { class: 'dag', width, height, viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': 'Task dependency graph' },
    svg('defs', {}, marker('dag-arrow'), marker('dag-arrow-crit')), svg('g', {}, edges), svg('g', {}, nodeEls));
}
