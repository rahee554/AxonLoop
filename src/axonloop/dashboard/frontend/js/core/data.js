// Fetch-on-render for pages that need more than /api/state: one cached entry per key, refetched when older than maxAge.
import { getJson } from './api.js';

/**
 * Returns { data, err, busy } for `path`. A page re-renders (softly, never while the owner is typing) when the answer arrives.
 * Live updates re-render pages often, so maxAge keeps this to one request per interval.
 */
export function remote(ctx, path, maxAge = 15000) {
  const cache = (ctx.ui.remote ||= {});
  const e = (cache[path] ||= { data: null, err: '', busy: false, at: 0 });
  if (!e.busy && Date.now() - e.at > maxAge) {
    e.busy = true;
    getJson(path)
      .then((d) => { e.data = d; e.err = ''; })
      .catch((err) => { e.err = err.message || String(err); })
      .finally(() => {
        e.busy = false; e.at = Date.now();
        // A filter box being typed in keeps focus across a forced render (pages mark it with data-key); other inputs wait for blur.
        if (document.activeElement?.hasAttribute?.('data-search')) ctx.rerender(); else ctx.soft();
      });
  }
  return e;
}

/** Forget cached answers (all, or those under a prefix) so the next render refetches. */
export function invalidate(ctx, prefix = '') {
  for (const [k, e] of Object.entries(ctx.ui.remote || {})) if (k.startsWith(prefix)) e.at = 0;
}
