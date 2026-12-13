// Shared constants and pure helpers.
export const RAIL = 44, HEADER = 32, STATUS = 22, SPLIT = 4, CENTER_MIN = 420, DRAWER_W = 280, LAYOUT_KEY = 'cw-layout-v2';
// Panel id -> [icon, label]. Rail order follows the hierarchy: primary, navigation, inspector.
export const P = {chat: ['chat', 'Chat'], terminal: ['terminal', 'Terminal'], projects: ['project', 'Projects'], sessions: ['session', 'Sessions'],
  directory: ['folder', 'Directory'], processes: ['process', 'Processes'], context: ['inspector', 'Context'], usage: ['usage', 'Usage'], resources: ['resources', 'Resources'], settings: ['settings', 'Settings']};
export const PANEL_IDS = Object.keys(P);
export const PRIMARY = {chat: true, terminal: true};
export const HOME = {chat: 'center', terminal: 'bottom', projects: 'left', directory: 'left', sessions: 'right', processes: 'right', context: 'right', usage: 'right', resources: 'right', settings: 'right'};
export const ZONES = ['left', 'center', 'right', 'bottom'];
export const DEFAULT_SIZES = {left: 260, right: 240, bottom: 240};
const INSPECTOR = ['context', 'usage', 'resources'];
export const PRESETS = {
  classic: {label: 'Classic', zones: {left: [['projects'], ['directory']], center: [['chat']], right: [['sessions'], INSPECTOR], bottom: [['terminal']]}},
  terminal: {label: 'Terminal-first', zones: {left: [['projects']], center: [['terminal']], right: [['chat']], bottom: []}},
  split: {label: 'Split', centerDir: 'row', zones: {left: [['projects']], center: [['chat'], ['terminal']], right: [INSPECTOR], bottom: []}},
  focus: {label: 'Focus', zones: {left: [['projects']], center: [['chat']], right: [], bottom: []}}
};
export const STATUS_WORD = {running: 'Running', active: 'Active (input heuristic)', approval: 'Needs approval', failed: 'Failed', interrupted: 'Interrupted',
  completed: 'Completed', idle: 'Idle', closed: 'Closed', unknown: 'Unknown'};
export const SHORTCUTS = [['Ctrl+K', 'Search workspace'], ['Ctrl+B', 'Toggle left zone / drawer'], ['Ctrl+Alt+B', 'Toggle right zone / drawer'],
  ['Ctrl+J', 'Toggle bottom zone'], ['Ctrl+`', 'Focus terminal / return from terminal'], ['Ctrl+Shift+M', 'Maximize / restore active panel'],
  ['Ctrl+N', 'New chat in project (browsers may reserve this key)'], ['F6 / Shift+F6', 'Cycle zones'], ['Escape', 'Close menu, dialog, drawer or maximize'],
  ['Enter / Shift+Enter', 'Send message / new line'], ['Ctrl+Shift+PageUp/PageDown', 'Reorder focused panel tab'], ['Shift+F10', 'Context menu on tree row']];

export const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
export const clone = x => JSON.parse(JSON.stringify(x));
export const ls = (key, def) => { try { const v = JSON.parse(localStorage.getItem(key)); return v == null ? def : v; } catch { return def; } };
export const put = (key, v) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* storage unavailable */ } };
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const num = (v, lo, hi, def) => (typeof v === 'number' && isFinite(v) ? clamp(v, lo, hi) : def);
export const fmt = n => Number(n).toLocaleString();
export const mb = n => (n / 1048576).toFixed(1) + ' MB';
export const dur = s => { s = Math.floor(s); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : m ? `${m}m ${s % 60}s` : `${s}s`; };
export const rel = iso => { const t = Date.parse(iso); if (!t) return ''; const s = Math.max(0, (Date.now() - t) / 1000); return s < 60 ? 'now' : s < 3600 ? Math.floor(s / 60) + 'm' : s < 86400 ? Math.floor(s / 3600) + 'h' : Math.floor(s / 86400) + 'd'; };
export const lastActivity = s => (s.messages && s.messages.length ? s.messages[s.messages.length - 1].time : s.created) || '';
export const byRecency = (a, b) => { const x = lastActivity(a), y = lastActivity(b); return y > x ? 1 : y < x ? -1 : 0; };
export const isConnected = el => !!(el && document.body.contains(el));
export const upsert = (list, item) => { const i = list.findIndex(x => x.id === item.id); return i < 0 ? [...list, item] : list.map((x, j) => (j === i ? {...x, ...item} : x)); };
export const arr = x => (Array.isArray(x) ? x : []);
export const later = fn => setTimeout(fn, 0); // run after React has committed the current store update
