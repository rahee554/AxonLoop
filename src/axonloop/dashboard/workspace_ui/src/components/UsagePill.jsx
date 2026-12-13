// Header pill: tokens written in the last 5 hours and 24 hours, estimated from local Claude Code transcripts.
// Plan limits are not visible to local tools, so the pill never claims to show the quota.
import {useEffect, useState} from 'react';
import {api} from '../api.js';

const fmt = n => (n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(n || 0));

export function UsagePill() {
  const [u, setU] = useState(null);
  useEffect(() => {
    let off = false;
    const load = () => api('usage').then(v => { if (!off) setU(v); }).catch(() => { if (!off) setU({error: true}); });
    load();
    const t = setInterval(load, 60000);
    return () => { off = true; clearInterval(t); };
  }, []);
  if (!u) return null;
  if (u.error) return <span className="pill" title="Usage is not available from this server">Usage n/a</span>;
  const tip = u.note + '\nLast 5 hours: ' + (u.fiveHour || 0).toLocaleString() + ' tokens (input + output + new cache)' +
    '\nLast 24 hours: ' + (u.day || 0).toLocaleString() + ' tokens' + '\nCache reads (5 h): ' + (u.cacheReads5h || 0).toLocaleString() +
    '\nTranscript files scanned: ' + (u.files || 0);
  return <span className="pill usage-pill" title={tip} data-stat="usage">~{fmt(u.fiveHour)} in 5 h · {fmt(u.day)} in 24 h (estimate)</span>;
}
