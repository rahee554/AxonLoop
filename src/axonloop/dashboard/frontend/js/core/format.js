// Formatting helpers for times (ISO strings or epoch seconds), durations and sizes.

/** Milliseconds since epoch from an ISO string or epoch seconds; null when unknown. */
export function toMs(value) {
  if (value == null || value === '') return null;
  if (typeof value === 'number') return value < 1e12 ? value * 1000 : value;
  const ms = Date.parse(value);
  return Number.isNaN(ms) ? null : ms;
}

export function duration(seconds) {
  if (seconds == null || Number.isNaN(seconds)) return '';
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m${s % 60 && m < 10 ? ` ${s % 60}s` : ''}`;
  const hrs = Math.floor(m / 60);
  if (hrs < 48) return `${hrs}h${m % 60 ? ` ${m % 60}m` : ''}`;
  return `${Math.floor(hrs / 24)}d ${hrs % 24}h`;
}

export function ago(value, now = Date.now()) {
  const ms = toMs(value);
  if (ms == null) return '';
  const diff = (now - ms) / 1000;
  if (Math.abs(diff) < 45) return 'just now';
  return diff > 0 ? `${duration(diff)} ago` : `in ${duration(-diff)}`;
}

const dtf = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const tf = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' });
const df = new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' });

export function dateTime(value) {
  const ms = toMs(value);
  return ms == null ? '—' : dtf.format(ms);
}
export function clock(value) {
  const ms = toMs(value);
  return ms == null ? '' : tf.format(ms);
}
export function day(value) {
  const ms = toMs(value);
  return ms == null ? '' : df.format(ms);
}
export function isoTitle(value) {
  const ms = toMs(value);
  return ms == null ? '' : new Date(ms).toLocaleString();
}

export function bytes(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i ? 1 : 0)} ${units[i]}`;
}

export const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
export const shortId = (id, n = 8) => (id && id.length > n + 2 ? `${id.slice(0, n)}…` : id || '');

/** Last two path segments, prefixed with an ellipsis when the path is longer: C:\a\b\c\d -> …/c/d */
export function shortPath(path, keep = 2) {
  const parts = String(path || '').split(/[\/]+/).filter(Boolean);
  return parts.length > keep + 1 ? `…/${parts.slice(-keep).join('/')}` : String(path || '');
}
