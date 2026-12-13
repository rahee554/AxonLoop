// Bottom pane. The hub has no interactive terminal (capabilities.pty is off), so this shows what Claude Code ran:
// each Bash command in the selected session with its output, read from the transcript. The Activity tab lists the
// actions taken from this page.
import {useState} from 'react';
import {useApp, useTx, app} from '../store.js';
import {Icon} from './Icon.jsx';
import {clock} from '../util.js';

function bashRuns(messages) {
  const runs = [];
  for (const m of messages) {
    if (m.tool && m.tool.kind === 'use' && m.tool.name === 'Bash') runs.push({command: m.text, time: m.time, output: null, error: false});
    else if (m.tool && m.tool.kind === 'result' && runs.length && runs[runs.length - 1].output === null) {
      runs[runs.length - 1].output = m.text;
      runs[runs.length - 1].error = m.tool.error === true;
    }
  }
  return runs;
}

export function TerminalPane({session}) {
  const [tab, setTab] = useState('commands');
  const selected = useApp(s => s.selected);
  const log = useApp(s => s.log);
  const data = useTx(s => (selected ? s.data[selected] : undefined));
  const runs = data && data.messages ? bashRuns(data.messages).slice(-40) : [];
  const close = () => { app.set({bottomOpen: false}); };
  return (
    <div className="terminalpane" aria-label="Terminal">
      <div className="termbar">
        <button className={tab === 'commands' ? 'termactive' : ''} onClick={() => setTab('commands')}>CLAUDE COMMANDS</button>
        <button className={tab === 'activity' ? 'termactive' : ''} onClick={() => setTab('activity')}>ACTIVITY <span className="count">{log.length}</span></button>
        <div className="grow" />
        <span className="muted tiny">Read-only · no interactive shell on this hub</span>
        <button className="iconbtn" aria-label="Close terminal" onClick={close}><Icon name="close" size={12} /></button>
      </div>
      <div className="termcontent mono">
        {tab === 'commands' ? (
          !session ? <span className="muted">Select a session to see the Bash commands it ran.</span> :
          !runs.length ? <span className="muted">No Bash commands in this session yet.</span> :
          runs.map((r, i) => (
            <div key={i} className="termrun">
              <div><span className="muted">{r.time ? clock(r.time) + ' ' : ''}$</span> {r.command}</div>
              {r.output !== null ? <pre className={'termout ' + (r.error ? 'failed' : '')}>{r.output || '(no output)'}</pre> : <div className="running">running…</div>}
            </div>
          ))
        ) : (
          !log.length ? <span className="muted">Nothing done from this page yet.</span> :
          log.slice(0, 60).map((l, i) => <div key={i} className={l.kind === 'danger' ? 'failed' : ''}><span className="muted">{l.time}</span> {l.text}</div>)
        )}
      </div>
    </div>
  );
}
