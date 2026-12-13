// HTTP API client. The session token lives only in this module (not in the store) and is sent as the
// x-workspace-token header. It is never logged.
let token = '';
export const setToken = t => { token = typeof t === 'string' ? t : ''; };
export const getToken = () => token;
// The AxonLoop hub mounts this UI at a sub-path (/hub/workspace); the base comes from <meta name="ws-base">.
export const BASE = (typeof document !== 'undefined' && document.querySelector('meta[name="ws-base"]')?.content) || '';

export async function api(url, body) {
  const r = await fetch(BASE + '/api/' + url, {method: body === undefined ? 'GET' : 'POST',
    headers: {'x-workspace-token': token, 'content-type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
  let d = null;
  try { d = await r.json(); } catch { d = null; }
  if (!r.ok) throw Error((d && d.error) || 'HTTP ' + r.status);
  return d;
}
export async function bootstrap() {
  const r = await fetch(BASE + '/api/bootstrap');
  const b = await r.json();
  if (!r.ok || !b || !b.state) throw Error((b && b.error) || 'Bootstrap failed');
  setToken(b.token);
  return b.state;
}
