// Small pure helpers. Nothing here touches the DOM or the network.
export const arr = x => (Array.isArray(x) ? x : []);

export const projectName = p => (p ? String(p).split(/[\\/]/).filter(Boolean).pop() || p : '');
export const normPath = p => String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
export const encodeFolder = p => String(p || '').replace(/[^a-zA-Z0-9]/g, '-').toLowerCase();

// Trim, collapse whitespace and cut to n characters (titles and prompts from transcripts can be long).
export const clean = (s, n = 120) => {
  const t = String(s || '').replace(/\s+/g, ' ').trim();
  return t.length > n ? t.slice(0, n - 1) + '…' : t;
};

export const parseTime = iso => {
  const t = Date.parse(iso || '');
  return Number.isFinite(t) ? t : 0;
};
export const ago = iso => {
  const t = parseTime(iso);
  if (!t) return '—';
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return 'now';
  if (s < 3600) return Math.round(s / 60) + 'm';
  if (s < 86400) return Math.round(s / 3600) + 'h';
  return Math.round(s / 86400) + 'd';
};
export const clock = iso => {
  const t = parseTime(iso);
  return t ? new Date(t).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) : '';
};

export const fmtTokens = n => {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '—';
  if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + 'k';
  return String(n);
};

// Server states (active / idle / running / done / ...) -> one visual vocabulary used across the page.
const STATUS = {
  active: 'running', running: 'running', working: 'running',
  idle: 'waiting', waiting: 'waiting', review: 'waiting', stopped: 'waiting', planned: 'waiting', ready: 'waiting',
  blocked: 'blocked',
  done: 'done', finished: 'done', pass: 'done', complete: 'done', completed: 'done',
  failed: 'failed', error: 'failed', fail: 'failed', cancelled: 'waiting'
};
export const statusOf = s => STATUS[String(s || '').toLowerCase()] || 'waiting';
export const statusLabel = s => {
  const v = String(s || 'unknown');
  return v === 'active' ? 'running' : v === 'idle' ? 'idle' : v;
};

export const MODEL_CLASS = m => String(m || '').toLowerCase().replace(/[^a-z]/g, '');
