// Appearance preferences, persisted under one versioned localStorage key: cw-prefs-v1 =
//   {v:1, theme:'vscode'|'dark'|'light'|'system', density:'comfortable'|'compact', accent:<preset id>}
// VS Code Dark is the default theme, blue the default accent. applyPrefs() runs at bundle evaluation, before React mounts; dist/index.html loads the
// bundle synchronously in <head>, so <html data-theme/data-density/data-accent> are set before first paint
// (CSP forbids inline scripts, so there is no inline snippet). All colours/sizes are CSS custom properties keyed on these.
const KEY = 'cw-prefs-v1';
// Two themes only: VS Code Dark (the dark one) and a plain Light. Saved values for removed themes fall back to VS Code Dark.
export const THEMES = [['vscode', 'VS Code Dark'], ['light', 'Light']];
export const DENSITIES = [['comfortable', 'Comfortable'], ['compact', 'Compact']];
export const ACCENTS = [['blue', 'Blue'], ['green', 'Green'], ['purple', 'Purple'], ['orange', 'Orange'], ['pink', 'Pink'], ['cyan', 'Cyan']];
const DEFAULTS = {v: 1, theme: 'vscode', density: 'comfortable', accent: 'blue'};
const ids = list => list.map(x => x[0]);
const media = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const listeners = new Set();

function load() {
  let raw = null;
  try { raw = JSON.parse(localStorage.getItem(KEY)); } catch { raw = null; }
  const p = {...DEFAULTS};
  if (raw && raw.v === 1) {
    if (ids(THEMES).includes(raw.theme)) p.theme = raw.theme;
    if (ids(DENSITIES).includes(raw.density)) p.density = raw.density;
    if (ids(ACCENTS).includes(raw.accent)) p.accent = raw.accent;
  }
  return p;
}
let prefs = load();
let version = 0;

export const getPrefs = () => prefs;
export const resolvedTheme = () => (prefs.theme === 'system' ? (media && media.matches ? 'dark' : 'light') : prefs.theme);
export const prefsVersion = () => version;
export function applyPrefs() {
  const root = document.documentElement, r = resolvedTheme();
  root.setAttribute('data-theme', r);
  root.setAttribute('data-theme-pref', prefs.theme);
  root.setAttribute('data-density', prefs.density);
  root.setAttribute('data-accent', prefs.accent);
  root.style.colorScheme = r === 'light' ? 'light' : 'dark';
  version++;
  listeners.forEach(fn => fn());
}
export function setPrefs(patch) {
  const next = {...prefs, ...patch};
  if (!ids(THEMES).includes(next.theme) || !ids(DENSITIES).includes(next.density) || !ids(ACCENTS).includes(next.accent)) return;
  prefs = next;
  try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch { /* storage unavailable */ }
  applyPrefs();
}
export function subscribePrefs(fn) { listeners.add(fn); return () => listeners.delete(fn); }
// xterm cannot consume CSS variables, so it reads resolved token values.
export const cssToken = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
if (media) media.addEventListener('change', () => { if (prefs.theme === 'system') applyPrefs(); });
