// Docking layout model (pure). Persisted under cw-layout-v2:
// {v:2, preset, zones:{left|center|right|bottom:{dir, groups:[{id, panels[], active, weight}]}}, sizes, closed, lastZone, saved}
import {P, PANEL_IDS, PRIMARY, ZONES, PRESETS, DEFAULT_SIZES, RAIL, LAYOUT_KEY, own, num, clamp, ls} from '../util.js';

let gseq = 0;
export const gid = () => 'g' + Date.now().toString(36) + (gseq++).toString(36);
export const defaultWeight = panels => (panels.some(p => PRIMARY[p]) ? 2 : 1);
export const newGroup = (panels, weight) => ({id: gid(), panels: [...panels], active: panels[0], weight: weight || defaultWeight(panels)});

export function buildPreset(name, vw) {
  const p = PRESETS[name] || PRESETS.classic, zones = {};
  for (const z of ZONES) {
    const row = z === 'center' && p.centerDir === 'row';
    zones[z] = {dir: z === 'bottom' || row ? 'row' : 'column', groups: p.zones[z].map(ps => newGroup(ps, row ? 1 : 0))};
  }
  const sizes = {...DEFAULT_SIZES};
  if (name === 'terminal') sizes.right = Math.max(340, Math.round(0.38 * (vw - RAIL)));
  return {zones, sizes, closed: {left: false, right: false, bottom: false}};
}
function validZones(raw) {
  if (!raw || typeof raw !== 'object') throw Error('zones');
  const seen = {}, ids = {}, zones = {};
  for (const z of ZONES) {
    const src = raw[z] && typeof raw[z] === 'object' ? raw[z] : {}, groups = [];
    for (const g of Array.isArray(src.groups) ? src.groups : []) {
      if (!g || typeof g !== 'object') continue;
      const panels = (Array.isArray(g.panels) ? g.panels : []).filter(p => typeof p === 'string' && own(P, p) && !seen[p]);
      if (!panels.length) continue;
      panels.forEach(p => { seen[p] = true; });
      const id = typeof g.id === 'string' && /^[\w-]{1,40}$/.test(g.id) && !ids[g.id] ? g.id : gid();
      ids[id] = true;
      groups.push({id, panels, active: panels.includes(g.active) ? g.active : panels[0], weight: num(g.weight, 0.05, 50, defaultWeight(panels))});
    }
    zones[z] = {dir: src.dir === 'row' || src.dir === 'column' ? src.dir : (z === 'bottom' ? 'row' : 'column'), groups};
  }
  return zones;
}
const validSizes = r => { r = r && typeof r === 'object' ? r : {}; return {left: num(r.left, 120, 4000, 260), right: num(r.right, 120, 4000, 240), bottom: num(r.bottom, 80, 4000, 240)}; };
const validClosed = r => { r = r && typeof r === 'object' ? r : {}; return {left: r.left === true, right: r.right === true, bottom: r.bottom === true}; };
export function validLayout(raw) {
  if (!raw || raw.v !== 2) throw Error('layout version');
  const out = {v: 2, zones: validZones(raw.zones), sizes: validSizes(raw.sizes), closed: validClosed(raw.closed),
    preset: raw.preset === 'custom' || (typeof raw.preset === 'string' && own(PRESETS, raw.preset)) ? raw.preset : 'custom', lastZone: {}, saved: null};
  // Unknown panel ids are dropped; panels missing from the arrangement are hidden and lastZone says where to restore them.
  if (raw.lastZone && typeof raw.lastZone === 'object') for (const p of PANEL_IDS) if (ZONES.includes(raw.lastZone[p])) out.lastZone[p] = raw.lastZone[p];
  if (raw.saved) { try { out.saved = {zones: validZones(raw.saved.zones), sizes: validSizes(raw.saved.sizes), closed: validClosed(raw.saved.closed)}; } catch { out.saved = null; } }
  return out;
}
function migrateOld() { // v1 keys: cw-layout (arrays of arrays), cw-tabs, cw-sizes, cw-hidden-zones
  const old = ls('cw-layout', null);
  if (!old || typeof old !== 'object' || !Array.isArray(old.center)) return null;
  const tabs = ls('cw-tabs', {}) || {}, zones = {};
  for (const z of ZONES) zones[z] = {groups: (Array.isArray(old[z]) ? old[z] : []).filter(Array.isArray).map(g => ({panels: g, active: tabs[[...g].sort().join('|')]}))};
  return {v: 2, preset: 'custom', zones, sizes: ls('cw-sizes', {}), closed: {}, lastZone: ls('cw-hidden-zones', {})};
}
export function loadLayout(vw) {
  const fresh = () => ({v: 2, preset: 'classic', lastZone: {}, saved: null, ...buildPreset('classic', vw)});
  let raw = null;
  try { raw = JSON.parse(localStorage.getItem(LAYOUT_KEY)); } catch { raw = null; }
  if (!raw) raw = migrateOld();
  if (!raw) return fresh();
  try { return validLayout(raw); } catch { return fresh(); }
}
export function findPanel(l, id) {
  for (const z of ZONES) { const gs = l.zones[z].groups; for (let i = 0; i < gs.length; i++) if (gs[i].panels.includes(id)) return {z, gi: i, g: gs[i]}; }
  return null;
}
export function findGroup(l, id) {
  for (const z of ZONES) { const gs = l.zones[z].groups; for (let i = 0; i < gs.length; i++) if (gs[i].id === id) return {z, gi: i, g: gs[i]}; }
  return null;
}
function dropFromGroup(g, id) {
  const i = g.panels.indexOf(id); g.panels.splice(i, 1);
  if (g.active === id) g.active = g.panels[Math.min(i, g.panels.length - 1)];
}
export function removePanel(l, id) {
  const src = findPanel(l, id); if (!src) return;
  l.lastZone[id] = src.z;
  if (src.g.panels.length === 1) l.zones[src.z].groups.splice(src.gi, 1); else dropFromGroup(src.g, id);
}
export function insertGroup(l, id, z, before) { // new group for `id` in zone `z`, before group id `before` (null = end)
  const src = findPanel(l, id); let g;
  if (src && src.g.panels.length === 1) { if (before === src.g.id) return; l.zones[src.z].groups.splice(src.gi, 1); g = src.g; }
  else { if (src) dropFromGroup(src.g, id); g = newGroup([id]); }
  const list = l.zones[z].groups; let i = before ? list.findIndex(x => x.id === before) : -1;
  if (i < 0) i = list.length;
  list.splice(i, 0, g);
}
export function stackInto(l, id, targetId, index) {
  if (!findGroup(l, targetId)) return;
  const src = findPanel(l, id);
  if (src && src.g.id === targetId) { // reorder inside the same stack
    const from = src.g.panels.indexOf(id); src.g.panels.splice(from, 1);
    if (index > from) index--;
    src.g.panels.splice(clamp(index, 0, src.g.panels.length), 0, id); src.g.active = id; return;
  }
  if (src) { if (src.g.panels.length === 1) l.zones[src.z].groups.splice(src.gi, 1); else dropFromGroup(src.g, id); }
  const t = findGroup(l, targetId).g;
  t.panels.splice(clamp(index, 0, t.panels.length), 0, id); t.active = id;
}
