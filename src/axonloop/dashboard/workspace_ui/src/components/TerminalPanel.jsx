// Terminal panel: tab strip of the project's terminals, actions, meta line (cwd · kind · status), and the view:
// xterm for PTY (when the optional renderer is installed) or output + single input line with history for pipe mode.
import {Component, createRef, useEffect} from 'react';
import {useStore, useTermOutput, termLoadState} from '../store.js';
import * as A from '../actions.js';
import {clamp} from '../util.js';
import {cssToken, subscribePrefs} from '../theme.js';
import {Dot, IconButton} from './Icons.jsx';

const xtermTheme = () => ({background: cssToken('--term-bg'), foreground: cssToken('--term-fg'), cursor: cssToken('--term-fg'), selectionBackground: cssToken('--select-bg')});

class TerminalView extends Component {
  host = createRef(); pre = createRef(); last = ''; size = ''; state = {command: '', history: [], index: 0};
  componentDidMount() { this.mount(); this.scroll(); this.unsub = subscribePrefs(() => { if (this.xterm) this.xterm.options.theme = xtermTheme(); }); }
  componentDidUpdate(prev) {
    const t = this.props.term, pt = prev.term;
    if (pt?.id !== t?.id || pt?.kind !== t?.kind || (!this.xterm && window.Terminal && t?.kind === 'pty')) { this.dispose(); this.mount(); }
    else if (this.xterm) {
      const out = this.props.output || '';
      if (out.startsWith(this.last)) this.xterm.write(out.slice(this.last.length)); else { this.xterm.reset(); this.xterm.write(out); }
      this.last = out;
    }
    this.scroll();
  }
  componentWillUnmount() { this.dispose(); if (this.unsub) this.unsub(); }
  dispose() { this.observer?.disconnect(); this.xterm?.dispose(); this.observer = null; this.xterm = null; this.last = ''; this.size = ''; }
  mount() {
    const t = this.props.term;
    if (!t || t.kind !== 'pty' || !window.Terminal || !this.host.current) return;
    this.xterm = new window.Terminal({fontSize: 12, scrollback: 3000, theme: xtermTheme(), cursorBlink: false});
    this.xterm.open(this.host.current);
    // Shell keys pass through to the PTY; only F6 and Ctrl+` escape to the app.
    this.xterm.attachCustomKeyEventHandler?.(e => !(e.key === 'F6' || ((e.ctrlKey || e.metaKey) && e.code === 'Backquote')));
    this.last = this.props.output || ''; this.xterm.write(this.last);
    this.xterm.onData(data => this.props.send(data));
    const resize = () => {
      const el = this.host.current; if (!el || !this.xterm || el.clientWidth < 20 || el.clientHeight < 20) return; // hidden zone: keep size
      const cols = Math.max(2, Math.floor(el.clientWidth / 7.4)), rows = Math.max(2, Math.floor(el.clientHeight / 17)), key = cols + 'x' + rows;
      if (key === this.size) return;
      this.size = key; this.xterm.resize(cols, rows); this.props.resize(cols, rows);
    };
    if (window.ResizeObserver) { this.observer = new ResizeObserver(resize); this.observer.observe(this.host.current); }
    resize();
  }
  scroll() { const p = this.pre.current; if (p) p.scrollTop = p.scrollHeight; }
  submit = e => {
    e.preventDefault();
    const command = this.state.command;
    this.props.send(command + '\n');
    this.setState(s => ({command: '', history: [...s.history, command].slice(-100), index: Math.min(100, s.history.length + 1)}));
  };
  onKeyDown = e => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault();
    const i = clamp(this.state.index + (e.key === 'ArrowUp' ? -1 : 1), 0, this.state.history.length);
    this.setState({index: i, command: this.state.history[i] || ''});
  };
  render() {
    const t = this.props.term;
    if (!t) return <div className="empty-note">No terminal for this project. Use + to open one.</div>;
    const pty = t.kind === 'pty' && window.Terminal, closed = t.status === 'closed';
    return (
      <div className="term">
        {pty ? <div className="terminal-host" ref={this.host} />
          : <pre className="terminal-output" ref={this.pre} tabIndex={0} aria-label="Terminal output">{this.props.output || (termLoadState(t.id) === 'loading' ? 'Loading output…' : 'Shell ready. Enter a command below.')}</pre>}
        {pty ? null : (
          <form className="terminal-input" onSubmit={this.submit}>
            <span className="good mono" aria-hidden="true">$</span>
            <input aria-label="Terminal command" data-autofocus placeholder={closed ? 'Terminal stopped' : 'Command…'} value={this.state.command} disabled={closed}
              autoComplete="off" spellCheck={false} onChange={e => this.setState({command: e.target.value})} onKeyDown={this.onKeyDown} />
            <button className="primary" disabled={closed}>Run</button>
          </form>
        )}
      </div>
    );
  }
}

export function TerminalPanel() {
  const st = useStore(), t = A.terminal(), p = A.project(), ts = st.data.terminals.filter(x => x.projectId === p?.id);
  const output = useTermOutput(t && t.id);
  // Output is not in the snapshot: fetch it once per terminal (and again after a reconnect snapshot).
  useEffect(() => { if (t && !termLoadState(t.id)) A.loadTerminalOutput(t.id); });
  const kind = t ? (t.kind === 'pty' ? (window.Terminal ? 'PTY' : 'PTY (xterm not loaded)') : 'pipe (no TTY)') : '';
  const tabsKey = e => {
    const tabs = [...e.currentTarget.querySelectorAll('[role=tab]')], i = tabs.indexOf(document.activeElement);
    if (i < 0 || (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft')) return;
    e.preventDefault(); tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length]?.focus();
  };
  return (
    <>
      <div className="term-bar">
        <div className="term-tabs" role="tablist" aria-label="Project terminals" onKeyDown={tabsKey}>
          {ts.map(x => (
            <button key={x.id} type="button" role="tab" aria-selected={x.id === t?.id} tabIndex={x.id === t?.id ? 0 : -1} className={x.id === t?.id ? 'selected' : ''}
              onClick={() => A.selectTerminal(x)} onContextMenu={e => A.terminalMenu(e, x)}><Dot status={x.status} /><span className="tab-label">{x.name}</span></button>
          ))}
        </div>
        <IconButton icon="plus" label="New terminal" onClick={() => A.newTerminal()} />
        {t ? <IconButton icon={t.status === 'closed' ? 'play' : 'stop'} label={t.status === 'closed' ? 'Start terminal' : 'Stop terminal'} onClick={() => A.terminalCall(t.status === 'closed' ? 'terminal-start' : 'terminal-stop', t)} /> : null}
        {t ? <IconButton icon="clear" label="Clear output" onClick={() => A.terminalCall('terminal-clear', t)} /> : null}
        {t ? <IconButton icon="more" label="Terminal actions" aria-haspopup="menu" onClick={e => A.terminalMenu(e, t)} /> : null}
      </div>
      {t ? <div className="term-meta" title={(t.cwd || '') + (t.note ? '\n' + t.note : '')}>{(t.cwd || t.relative || '.') + ' · ' + kind + ' · ' + t.status}</div> : null}
      <TerminalView key={t?.id || 'none'} term={t} output={output} send={data => A.terminalInput(t, data)} resize={(cols, rows) => A.terminalResize(t, cols, rows)} />
    </>
  );
}
