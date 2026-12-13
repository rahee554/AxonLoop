// Effective (responsive) layout derived from persisted layout + window size. Never written back to storage.
import {ZONES, PRIMARY, RAIL, HEADER, STATUS, SPLIT, CENTER_MIN, DRAWER_W, clamp} from '../util.js';

export const modeFor = w => (w >= 1280 ? 'wide' : w >= 1024 ? 'medium' : w >= 760 ? 'narrow' : 'tiny');

export function computeView(s) {
  const l = s.layout, mode = modeFor(s.vw);
  let zones = l.zones;
  // Narrow widths: a side-by-side center (Split preset) falls back to Chat in center + Terminal in bottom.
  if ((mode === 'narrow' || mode === 'tiny') && zones.center.dir === 'row' && zones.center.groups.length > 1) {
    const i = zones.center.groups.findIndex(g => g.panels.includes('terminal'));
    zones = {...zones, center: {dir: 'column', groups: zones.center.groups.filter((g, j) => j !== i)}};
    if (i >= 0) zones.bottom = {dir: zones.bottom.dir, groups: [...zones.bottom.groups, l.zones.center.groups[i]]};
  }
  const drawers = {left: mode === 'narrow' || mode === 'tiny', right: mode !== 'wide', center: false, bottom: false};
  let maxZone = null;
  if (s.max) for (const z of ZONES) if (zones[z].groups.some(g => g.id === s.max)) maxZone = z;
  const shown = {};
  for (const z of ZONES) {
    const has = zones[z].groups.length > 0;
    shown[z] = maxZone ? z === maxZone : z === 'center' ? true : drawers[z] ? has && s.drawer === z : has && !l.closed[z];
  }
  const ws = s.vw - RAIL, size = {left: 0, right: 0, bottom: 0}, mins = {};
  const docked = z => shown[z] && !drawers[z] && !maxZone;
  for (const z of ['left', 'right']) {
    mins[z] = zones[z].groups.some(g => g.panels.some(p => PRIMARY[p])) ? 340 : 200;
    if (shown[z]) size[z] = drawers[z] && !maxZone ? Math.min(Math.max(DRAWER_W, mins[z]), ws - 48) : clamp(l.sizes[z], mins[z], Math.max(mins[z], 0.4 * s.vw));
  }
  // Center minimum 420px wins over sidebar widths: shrink right first, then left, down to their minimums.
  let deficit = CENTER_MIN - (ws - (docked('left') ? size.left + SPLIT : 0) - (docked('right') ? size.right + SPLIT : 0));
  for (const z of ['right', 'left']) if (deficit > 0 && docked(z)) { const cut = Math.min(deficit, size[z] - mins[z]); if (cut > 0) { size[z] -= cut; deficit -= cut; } }
  let bmax = 0.7 * (s.vh - HEADER - STATUS);
  if (mode === 'tiny') bmax = Math.min(bmax, 0.45 * s.vh);
  size.bottom = clamp(l.sizes.bottom, 120, Math.max(120, bmax));
  return {mode, zones, drawers, shown, size, mins, maxZone, bmax, ws, docked};
}
export function zoneOf(v, id) { for (const z of ZONES) if (v.zones[z].groups.some(g => g.panels.includes(id))) return z; return null; }
