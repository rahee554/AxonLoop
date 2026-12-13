// Header status strip (engine version, MCP connection) and the "update available" banner.
// Both poll their own small endpoints and degrade to "unknown" when an endpoint is missing.
import { h, $ } from '../core/dom.js';
import { BASE, post } from '../core/api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';

const POLL_MS = 30000;
const hb = { identity: null, mcp: null, mcpMissing: false, update: null, model: '', applying: false, dismissed: '' };

/** GET JSON without throwing: { ok, status, data }. status 0 means the request itself failed. */
export async function tryJson(path) {
  try {
    const res = await fetch(BASE + path, { cache: 'no-store', signal: AbortSignal.timeout(12000) });
    if (!res.ok) return { ok: false, status: res.status, data: null };
    return { ok: true, status: res.status, data: await res.json() };
  } catch {
    return { ok: false, status: 0, data: null };
  }
}

/** A displayable string or '' (never "[object Object]", "null" or "undefined"). */
export function str(v) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'string') return v === 'null' || v === 'undefined' ? '' : v.trim();
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  if (typeof v === 'object') return str(v.version ?? v.name ?? v.value ?? '');
  return '';
}

function versionText() {
  const id = hb.identity || {};
  const running = str(id.engine) || str(id.version) || (typeof id.running === 'string' ? str(id.running) : '');
  const pinned = str(id.pinned) || str(id.engine_pinned) || str(id.pinned_version);
  if (!running && !pinned) return { text: 'engine unknown', title: 'GET /api/identity did not answer' };
  if (pinned && running && pinned !== running) {
    return { text: `engine v${running} (pinned v${pinned})`, title: 'The running engine differs from the version this project pins', warn: true };
  }
  return { text: `engine v${running || pinned}`, title: pinned ? `Pinned and running v${pinned}` : `Running v${running}` };
}

function renderStrip() {
  const host = $('#statusbar');
  if (!host) return;
  const v = versionText();
  const servers = hb.mcp?.servers?.length ? hb.mcp.servers : [{ name: 'axonloop', status: 'unknown', detail: hb.mcpMissing ? 'MCP status endpoint not available on this server' : 'Status not reported yet' }];
  host.replaceChildren(
    h('span', { class: ['status-chip', v.warn && 'status-warn'], title: v.title }, v.text),
    hb.model ? h('span', { class: 'status-chip', title: `Runner model: ${hb.model}` }, hb.model) : null,
    ...servers.map((srv) => {
      const st = ['connected', 'disconnected'].includes(srv.status) ? srv.status : 'unknown';
      const name = str(srv.name) || 'mcp';
      const detail = str(srv.detail);
      const label = `MCP ${name}: ${st}`;
      return h('span', { class: 'status-chip', title: detail ? `${label}. ${detail}` : label },
        h('span', { class: `mcp-dot mcp-${st}`, role: 'img', 'aria-label': st }),
        h('span', { class: 'status-name' }, name));
    }));
}

async function applyUpdate() {
  hb.applying = true;
  renderBanner();
  try {
    const r = await post('/api/update/apply', {});
    toast(r?.message || 'Update applied. Reload the dashboard to use the new version.', 'success', 7000);
    await refresh();
  } catch (err) {
    const msg = /HTTP 404/.test(err.message) ? 'This dashboard cannot apply updates yet (endpoint not available).' : err.message;
    toast(msg, 'error');
  } finally {
    hb.applying = false;
    renderBanner();
  }
}

function renderBanner() {
  const host = $('#update-banner');
  if (!host) return;
  const u = hb.update;
  const latest = str(u?.latest);
  if (!u?.available || !latest || hb.dismissed === latest) { host.replaceChildren(); host.hidden = true; return; }
  host.hidden = false;
  const current = str(u.current);
  host.replaceChildren(h('div', { class: 'banner banner-update', role: 'region', 'aria-label': 'Update available' },
    h('span', { class: 'banner-icon', 'aria-hidden': 'true' }, icon('info', { size: 18 })),
    h('div', { class: 'banner-body' },
      h('p', { class: 'banner-title' }, `AxonLoop ${latest} is available`),
      h('p', { class: 'small muted' }, `You are running ${current || 'an older version'}.`)),
    h('div', { class: 'banner-actions' },
      h('button', { type: 'button', class: 'btn btn-primary sm', 'aria-busy': hb.applying ? 'true' : null, disabled: hb.applying, onClick: applyUpdate }, 'Apply update'),
      h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': 'Hide this update notice', onClick: () => { hb.dismissed = latest; renderBanner(); } }, icon('x', { size: 14 })))));
}

async function refresh() {
  const [id, mcp, upd, run] = await Promise.all([tryJson('/api/identity'), tryJson('/api/mcp/status'), tryJson('/api/update'), tryJson('/api/runner')]);
  if (id.ok) hb.identity = id.data;
  if (run.ok) hb.model = str(run.data?.session?.model) || str(run.data?.model);
  hb.mcp = mcp.ok ? mcp.data : null;
  hb.mcpMissing = !mcp.ok;
  hb.update = upd.ok ? upd.data : null;
  renderStrip();
  renderBanner();
}

export function initHeaderbar() {
  renderStrip();
  refresh();
  setInterval(refresh, POLL_MS);
}
