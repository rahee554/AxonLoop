// Dialogs, command palette, toasts, and the session menu. Every destructive action (trash, kill, runner start/stop,
// settings and permission changes, opening a folder) goes through a dialog that names the exact target first.
import {useEffect, useRef, useState} from 'react';
import {app, useApp, closeDialog, openDialog, toast, logAction} from '../store.js';
import {wsApi} from '../api.js';
import {Icon} from './Icon.jsx';

export function Toasts() {
  const toasts = useApp(s => s.toasts);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map(t => <div key={t.id} className={'toast ' + (t.kind === 'error' ? 'error' : '')}>{t.text}</div>)}
    </div>
  );
}

// Generic modal: confirm, input, or the Bash kill picker. Escape and Cancel always close it; Confirm waits for onConfirm.
export function Dialog() {
  const d = useApp(s => s.dialog);
  const [value, setValue] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const ref = useRef(null);
  useEffect(() => { setValue(d && d.value ? d.value : ''); setPending(false); setError(''); }, [d]);
  useEffect(() => {
    if (!d) return;
    const first = ref.current && ref.current.querySelector('input, textarea, [data-first]');
    if (first) first.focus();
    const esc = e => { if (e.key === 'Escape' && !pending) closeDialog(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [d, pending]);
  if (!d) return null;

  const cancel = () => { if (!pending) closeDialog(); };
  const confirm = async () => {
    if (d.blocked && d.blocked(value)) return;
    setPending(true); setError('');
    try {
      await d.onConfirm(value);
      closeDialog();
    } catch (e) {
      setError(e.message || 'Request failed');
      setPending(false);
    }
  };

  return (
    <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget) cancel(); }}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={d.title} ref={ref}>
        <h2>{d.title}</h2>
        {d.body ? <p className="sub">{d.body}</p> : null}
        {d.target ? <div className="target mono">{d.target}</div> : null}
        {d.kind === 'input' ? (
          <input className="wideinput" style={{marginTop: 10}} value={value} placeholder={d.placeholder || ''}
            aria-label={d.title} maxLength={d.maxLength || 200}
            onChange={e => setValue(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); confirm(); } }} />
        ) : null}
        {d.kind === 'kill' ? <KillPicker spec={d} onPick={setValue} picked={value} /> : null}
        {d.render ? d.render() : null}
        {error ? <div className="err" role="alert">{error}</div> : null}
        <div className="modalfoot">
          <button className="btn" onClick={cancel} disabled={pending}>Cancel</button>
          <button className={'btn ' + (d.danger ? 'danger' : 'primary')} onClick={confirm}
            disabled={pending || (d.blocked && d.blocked(value))}>
            {pending ? 'Working…' : d.confirmLabel || 'Confirm'}
          </button>
        </div>
      </div>
    </div>
  );
}

// Bash kill: list the processes that match the exact command, let the user pick exactly one, then kill that pid.
function KillPicker({spec, picked, onPick}) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    let live = true;
    wsApi('bash/processes?id=' + encodeURIComponent(spec.session.transcriptId) + '&index=' + spec.row.index)
      .then(r => { if (live) setRows(Array.isArray(r && r.candidates) ? r.candidates : []); })
      .catch(e => { if (live) { setErr(e.message); setRows([]); } });
    return () => { live = false; };
  }, [spec]);
  if (rows === null) return <div className="sub">Looking for the process…</div>;
  if (!rows.length) return <div className="empty">{err || 'No running process matches this command. Nothing will be killed.'}</div>;
  return (
    <div className="pickrows" role="radiogroup" aria-label="Processes">
      {rows.map(c => (
        <label key={c.pid} className="pickrow">
          <input type="radio" name="kill-pid" checked={String(picked) === String(c.pid)} onChange={() => onPick(String(c.pid))} />
          <span className="mono">PID {c.pid}</span>
          <span className="ellipsis">{c.name || c.image || ''}</span>
          <span className="tiny muted ellipsis">{c.commandLine || c.command || ''}</span>
        </label>
      ))}
    </div>
  );
}

export function Palette({items, onPick}) {
  const open = useApp(s => s.palette);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const inputRef = useRef(null);
  useEffect(() => { if (open) { setQ(''); setSel(0); setTimeout(() => inputRef.current && inputRef.current.focus(), 0); } }, [open]);
  useEffect(() => {
    if (!open) return undefined;
    const esc = e => { if (e.key === 'Escape') app.set({palette: false}); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [open]);
  if (!open) return null;
  const list = items.filter(i => (i.label + ' ' + (i.sub || '')).toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  const close = () => app.set({palette: false});
  const pick = i => { if (!i) return; close(); onPick(i); };
  return (
    <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget) close(); }}>
      <div className="modal palette" role="dialog" aria-modal="true" aria-label="Find a session, project or page">
        <input ref={inputRef} placeholder="Find a session, project or page…" value={q} aria-label="Find"
          onChange={e => { setQ(e.target.value); setSel(0); }}
          onKeyDown={e => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setSel(s => Math.min(s + 1, list.length - 1)); }
            if (e.key === 'ArrowUp') { e.preventDefault(); setSel(s => Math.max(s - 1, 0)); }
            if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); pick(list[sel]); }
            if (e.key === 'Escape') close();
          }} />
        <div className="palresults">
          {list.map((i, n) => (
            <button key={i.id} className={'palrow ' + (n === sel ? 'on' : '')} onMouseEnter={() => setSel(n)} onClick={() => pick(i)}>
              <Icon name={i.icon} />
              <span className="grow ellipsis">{i.label}</span>
              <span className="muted tiny ellipsis">{i.sub}</span>
            </button>
          ))}
          {!list.length ? <div className="empty">Nothing matches.</div> : null}
        </div>
      </div>
    </div>
  );
}

// Right-click or the "more" button on a session row.
export function SessionMenu({x, y, onClose, items}) {
  useEffect(() => {
    const off = () => onClose();
    const esc = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('click', off);
    window.addEventListener('keydown', esc);
    return () => { window.removeEventListener('click', off); window.removeEventListener('keydown', esc); };
  }, [onClose]);
  return (
    <div className="ctxmenu" style={{left: x, top: y}} role="menu" onClick={e => e.stopPropagation()}>
      {items.map(it => (
        <button key={it.label} role="menuitem" disabled={it.disabled} title={it.hint || ''}
          className={it.danger ? 'danger' : ''} onClick={() => { onClose(); it.run(); }}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function askRename(session) {
  openDialog({
    kind: 'input', title: 'Rename session', target: session.projectPath ? session.folderLabel + ' · ' + session.title : session.title,
    body: 'The new name is shown in this workspace only. The Claude Code transcript itself is not changed.',
    value: session.title, placeholder: 'Session name', confirmLabel: 'Rename', maxLength: 120,
    onConfirm: async value => {
      const r = await wsApi('transcript/rename', {id: session.transcriptId, title: value.trim()});
      logAction('Renamed session to “' + (r.title || '(cleared)') + '”');
      toast('Session renamed');
    }
  });
}

export function askTrash(session) {
  openDialog({
    kind: 'confirm', danger: true, title: 'Move session to trash',
    target: session.folderLabel + ' / ' + session.title,
    body: 'The transcript is moved to the AxonLoop trash folder. Nothing is deleted permanently. Active sessions cannot be trashed.',
    confirmLabel: 'Move to trash',
    onConfirm: async () => {
      await wsApi('transcript/delete', {id: session.transcriptId, confirm: true});
      logAction('Moved session to trash: ' + session.title, 'danger');
      toast('Moved to trash');
    }
  });
}

export function askKill(session, row) {
  openDialog({
    kind: 'kill', title: 'Kill Bash process', target: row.command,
    body: 'Only the process you pick below is stopped. Process tree is stopped too. Choose one before confirming.',
    session, row, value: '', danger: true, confirmLabel: 'Kill selected process',
    blocked: v => !v,
    onConfirm: async pid => {
      await wsApi('bash/kill', {id: session.transcriptId, index: row.index, pid: Number(pid)});
      logAction('Killed Bash process ' + pid + ': ' + row.command, 'danger');
      toast('Process stopped');
    }
  });
}
