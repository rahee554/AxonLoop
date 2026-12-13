// HTTP client for the new workspace. The session token lives only in this module (never in storage or logs) and is
// sent as the x-workspace-token header. Workspace routes (/hub/workspace/api) carry sessions, chats, usage, runner,
// settings and every write; the new routes (/hub/new/api) carry the read-only AxonLoop and git views.
let token = '';
export const WS_BASE = '/hub/workspace';
export const NEW_BASE = '/hub/new';
export const setToken = t => { token = typeof t === 'string' ? t : ''; };
export const getToken = () => token;

async function call(base, url, body) {
  const r = await fetch(base + '/api/' + url, {
    method: body === undefined ? 'GET' : 'POST', cache: 'no-store',
    headers: {'x-workspace-token': token, 'content-type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  let data = null;
  try { data = await r.json(); } catch { data = null; }
  if (!r.ok) {
    const err = new Error((data && data.error) || 'Request failed (HTTP ' + r.status + ')');
    err.status = r.status;
    throw err;
  }
  return data;
}
export const wsApi = (url, body) => call(WS_BASE, url, body);
export const newApi = (url, body) => call(NEW_BASE, url, body);

export async function bootstrap() {
  const r = await fetch(WS_BASE + '/api/bootstrap', {cache: 'no-store'});
  let b = null;
  try { b = await r.json(); } catch { b = null; }
  if (!r.ok || !b || !b.state) throw Error((b && b.error) || 'Bootstrap failed');
  setToken(b.token);
  return b.state;
}
