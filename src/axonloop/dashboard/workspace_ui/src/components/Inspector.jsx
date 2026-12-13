// Inspector panels (Context, Usage, Resources kept as separate panels per supervisor default). Every value is real
// or shown as an em dash with a tooltip giving the reason; nothing is estimated or simulated here.
import {chatTitle} from '../markdown.jsx';
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {fmt, mb, dur} from '../util.js';
import {Icon} from './Icons.jsx';

const NA = ({reason}) => <span className="muted" title={reason}>—</span>;
const val = (v, reason, f = fmt) => (v == null ? <NA reason={reason} /> : f(v));

export function Inspector({id}) {
  const st = useStore(), d = st.data, s = A.session(), usage = s && s.usage, u = (usage && usage.usage) || {}, r = d.resources || {}, demo = d.mode !== 'live';
  const noTurn = s ? 'No completed SDK turn reported for this chat' : 'No chat selected';
  let rows, note;
  if (id === 'context') {
    rows = [['Chat', s ? chatTitle(s) : <NA reason="No chat selected" />], ['Latest input tokens', val(u.input_tokens, noTurn)], ['Cache read tokens', val(u.cache_read_input_tokens, noTurn)],
      ['Context window', <NA reason="Model context limit not verified; no percentage is shown" />]];
    note = 'Token counts from the latest SDK result only. A utilisation bar appears only once the model context limit is verified.';
  } else if (id === 'usage') {
    rows = [['Input tokens', val(u.input_tokens, noTurn)], ['Output tokens', val(u.output_tokens, noTurn)], ['Cache read', val(u.cache_read_input_tokens, noTurn)],
      ['Cache write', val(u.cache_creation_input_tokens, noTurn)], ['Est. cost (turn)', usage && usage.cost != null ? '$' + Number(usage.cost).toFixed(4) : <NA reason="Not reported by SDK" />],
      ['Subscription limits', <NA reason="Subscription limits not available" />]];
    note = 'Latest turn of the selected chat. Subscription limits are not available.';
  } else {
    rows = [['Server RAM (RSS)', val(r.serverRss, 'Not reported', mb)], ['Host free RAM', val(r.hostFree, 'Not reported', mb)], ['Host total RAM', val(r.hostTotal, 'Not reported', mb)],
      ['Server uptime', val(r.uptime, 'Not reported', dur)], ['Database size', val(r.databaseBytes, 'Not reported', mb)], ['Process CPU', <span className="muted" title="Per-process CPU is not measured">Not measured</span>]];
    note = 'Local server process and host only. Refreshes every 10 s while this panel is visible.';
  }
  return (
    <>
      {demo && id !== 'resources' ? <div className="toolbar"><span className="pill warn" title="Demo mode: no model is called; values may be absent or simulated">Demo</span></div> : null}
      <dl className="kv">{rows.map(([k, v]) => <div key={k} className="kv-row"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <p className="note">{note}</p>
      {id === 'resources' ? <div className="toolbar"><button type="button" onClick={A.refreshResources} title="Refresh server metrics"><Icon name="refresh" /><span>Refresh</span></button></div> : null}
    </>
  );
}
