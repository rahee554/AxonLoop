// AxonLoop project panel (plan statistics, runner, settings), session rename/delete and Bash kill dialogs.
// All state lives in the store (projectPanel, sessionOp, bashOp) and is opened through actions.js.
import {useEffect, useState} from 'react';
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {api} from '../api.js';
import {Modal} from './Modal.jsx';
import {Icon} from './Icons.jsx';

const msg = e => String((e && e.message) || e);
const onEsc = fn => e => { if (e.key === 'Escape') { e.stopPropagation(); fn(); } };

function Stat({label, value, cls}) {
  return <div className="pp-stat"><span className={'pp-num ' + (cls || '')}>{value == null ? '—' : value}</span><span className="micro">{label}</span></div>;
}

// Permission level of a project, in the same terms as AxonLoop's modes: standard asks before risky steps,
// autonomous runs without per-step approval, anything else (dev/bypass) skips the checks.
export function PermissionBadge({mode, trust, trusted}) {
  const m = String(mode || '').toLowerCase();
  const [cls, label, hint] = m === 'standard' ? ['good', 'Standard', 'Agents ask before risky steps.']
    : m === 'autonomous' ? ['warn', 'Autonomous', 'Agents run without per-step approval.']
    : m ? ['danger', 'Bypass (' + m + ')', 'Permission checks are skipped.']
    : ['', 'Unknown', 'Permission mode is not reported by this project.'];
  return (
    <div className="pp-perm" aria-label="Project permissions">
      <span className={'badge ' + cls} title={hint}>{label}</span>
      <span className="micro">{hint}</span>
      {trusted === false && trust ? <span className="micro warn">{trust}</span> : null}
    </div>
  );
}

// Server shape {values, keys, modes} -> the field list this panel renders. Counts and depth are numbers, mode is text.
const NUMERIC = new Set(['total', 'depth', 'haiku', 'sonnet', 'opus']);
function toFields(r) {
  const values = r.values || {};
  return (r.keys || Object.keys(values)).map(k => ({key: k, label: k, value: values[k], type: NUMERIC.has(k) ? 'number' : 'text'}));
}

function Settings({p, fields, supported, onSaved}) {
  const [vals, setVals] = useState({}), [busy, setBusy] = useState(false), [res, setRes] = useState(null);
  useEffect(() => { const v = {}; (fields || []).forEach(f => { v[f.key] = f.value; }); setVals(v); }, [fields]);
  if (!supported) return <p className="note">Project settings are not supported by this server or project.</p>;
  if (!fields || !fields.length) return <p className="note">No settings reported.</p>;
  const save = async () => {
    setBusy(true); setRes(null);
    try { const r = await api('project/settings', {projectId: p.id, values: vals}); setRes(r && r.error ? {error: r.error} : {ok: true}); if (!(r && r.error)) onSaved(); }
    catch (e) { setRes({error: msg(e)}); }
    setBusy(false);
  };
  const input = f => {
    const t = String(f.type || 'text').toLowerCase(), v = vals[f.key];
    if (t === 'bool' || t === 'boolean') return <input type="checkbox" aria-label={f.label} checked={!!v} onChange={e => setVals({...vals, [f.key]: e.target.checked})} />;
    if (t === 'number' || t === 'int' || t === 'integer') return <input type="number" aria-label={f.label} value={v == null ? '' : v} onChange={e => setVals({...vals, [f.key]: e.target.value === '' ? '' : Number(e.target.value)})} />;
    return <input type="text" aria-label={f.label} value={v == null ? '' : String(v)} onChange={e => setVals({...vals, [f.key]: e.target.value})} />;
  };
  return (
    <div className="pp-settings">
      {fields.map(f => <label key={f.key} className="pp-field"><span>{f.label || f.key}</span>{input(f)}</label>)}
      <div className="actions"><button type="button" className="primary" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Save settings'}</button></div>
      {res && res.error ? <p className="note danger" role="alert">{res.error}</p> : null}
      {res && res.ok ? <p className="note">Saved.</p> : null}
    </div>
  );
}

export function ProjectPanel({stats}) {
  const pid = useStore(s => s.projectPanel);
  const p = useStore(s => s.data.projects.find(x => x.id === s.projectPanel));
  const [ov, setOv] = useState(null), [fields, setFields] = useState(null), [err, setErr] = useState(''), [confirm, setConfirm] = useState(false), [busy, setBusy] = useState(false), [out, setOut] = useState(null);
  const load = () => {
    if (!pid) return;
    api('project/overview?projectId=' + encodeURIComponent(pid)).then(o => {
      setOv(o); setErr('');
      if (o && o.settings && o.settings.supported) api('project/settings?projectId=' + encodeURIComponent(pid)).then(r => setFields(r && r.supported && !r.error ? toFields(r) : null)).catch(() => setFields(null));
    }).catch(e => { setErr(/404/.test(msg(e)) ? 'This server does not provide a project overview (HTTP 404).' : msg(e)); setOv(null); });
  };
  useEffect(() => { setOv(null); setFields(null); setErr(''); setConfirm(false); setOut(null); load(); /* eslint-disable-next-line */ }, [pid]);
  if (!pid || !p) return null;
  const close = () => A.closeProjectPanel();
  const run = async action => {
    setBusy(true); setConfirm(false); setOut(null);
    try { const r = await api('project/runner', {projectId: pid, action}); setOut(r && r.error ? {error: r.error} : {text: (r && r.output) || 'Done.'}); }
    catch (e) { setOut({error: msg(e)}); }
    setBusy(false); load();
  };
  const plan = ov && ov.plan, c = (plan && plan.counts) || {}, running = !!(ov && ov.runner && ov.runner.running);
  const planOk = plan && plan.installed !== false && !plan.error;
  return (
    <Modal title={'Project · ' + p.name} form={false} wide onClose={close}>
      <div onKeyDown={onEsc(close)}>
        <div className="micro mono" title={p.path}>{p.path}</div>
        {stats ? <div className="pp-stats" aria-label="Project statistics">
          <Stat label="sessions" value={stats.sessions} /><Stat label="working" value={stats.working} cls={stats.working ? 'good' : ''} /><Stat label="running agents" value={stats.agents} cls={stats.agents ? 'good' : ''} />
        </div> : null}
        {err ? <p className="note danger" role="alert">{err}</p> : null}
        {!ov && !err ? <p className="note">Loading…</p> : null}
        {ov ? <>
          <h4 className="pp-h">Plan</h4>
          {!planOk ? <p className="note">{plan && plan.error ? plan.error : 'AxonLoop is not set up in this project (run axonloop install).'}</p> : (
            <div className="pp-stats" aria-label="Plan statistics">
              <Stat label="done" value={c.done || 0} /><Stat label="running" value={c.running || 0} cls="good" /><Stat label="blocked" value={c.blocked || 0} cls={c.blocked ? 'danger' : ''} />
              <Stat label="review" value={c.review || 0} /><Stat label="planned" value={c.planned || 0} /><Stat label="ready" value={plan.ready || 0} cls={plan.ready ? 'good' : ''} />
            </div>)}
          <h4 className="pp-h">Permissions</h4>
          <PermissionBadge mode={ov.settings && ov.settings.values && ov.settings.values.mode} trust={ov.runner && ov.runner.trust_note} trusted={ov.runner && ov.runner.trusted} />
          <h4 className="pp-h">Runner</h4>
          <div className="pp-runner">
            <span className={'badge' + (running ? ' good' : '')}>{running ? 'running' : 'stopped'}</span>
            {!confirm ? <>
              <button type="button" className="primary" disabled={busy || running || !planOk} onClick={() => setConfirm(true)}><Icon name="play" /> Start</button>
              <button type="button" disabled={busy || !running} onClick={() => run('stop')}><Icon name="stop" /> Stop</button>
            </> : <>
              <span className="warn">Start autonomous work in this project? Agents will edit files.</span>
              <button type="button" className="primary" disabled={busy} onClick={() => run('start')}>Start</button>
              <button type="button" onClick={() => setConfirm(false)}>Cancel</button>
            </>}
          </div>
          {out && out.error ? <p className="note danger" role="alert">{out.error}</p> : null}
          {out && out.text ? <pre className="code-block">{out.text}</pre> : null}
          <h4 className="pp-h">Settings</h4>
          <Settings p={p} fields={fields} supported={!!(ov.settings && ov.settings.supported) && !!fields} onSaved={load} />
        </> : null}
      </div>
    </Modal>
  );
}

// Rename or delete a discovered session/transcript.
export function SessionOpModal() {
  const op = useStore(s => s.sessionOp);
  const [title, setTitle] = useState(''), [busy, setBusy] = useState(false), [err, setErr] = useState('');
  useEffect(() => { setTitle(op ? op.title || '' : ''); setErr(''); setBusy(false); }, [op]);
  if (!op) return null;
  const close = () => A.closeSessionOp();
  const go = async e => {
    e.preventDefault(); setBusy(true); setErr('');
    try { await (op.kind === 'rename' ? A.renameTranscript(op.id, title) : A.deleteTranscript(op.id)); A.closeSessionOp(); }
    catch (x) { setErr(msg(x)); setBusy(false); }
  };
  const del = op.kind === 'delete';
  return (
    <Modal title={del ? 'Delete session' : 'Rename session'} form={false} onClose={close} onSubmit={go}>
      <div onKeyDown={onEsc(close)}>
        {del ? <p>Move this session to the workspace trash? It can be restored from the trash folder.</p> : <>
          <label htmlFor="f-sess-title">Title (empty restores the original title)</label>
          <input id="f-sess-title" type="text" data-autofocus value={title} onChange={e => setTitle(e.target.value)} placeholder={op.original || ''}
            onKeyDown={e => { if (e.key === 'Enter') go(e); }} /></>}
        <p className="micro" title={op.name}>{op.name}</p>
        {err ? <p className="note danger" role="alert">{err}</p> : null}
        <div className="actions"><button type="button" className={del ? 'stop' : 'primary'} disabled={busy} onClick={go}>{del ? 'Move to trash' : 'Save'}</button></div>
      </div>
    </Modal>
  );
}

// Kill a running Bash command: candidates are listed first, nothing is killed without an explicit selection.
export function BashKillModal() {
  const op = useStore(s => s.bashOp);
  const [list, setList] = useState(null), [pick, setPick] = useState(null), [err, setErr] = useState(''), [res, setRes] = useState(''), [busy, setBusy] = useState(false);
  useEffect(() => {
    setList(null); setPick(null); setErr(''); setRes(''); setBusy(false);
    if (!op) return;
    api('bash/processes?id=' + encodeURIComponent(op.id) + '&index=' + encodeURIComponent(op.index)).then(r => {
      if (r && r.error) setErr(r.error); else setList((r && r.candidates) || []);
    }).catch(e => setErr(/404/.test(msg(e)) ? 'This server does not support killing Bash processes (HTTP 404).' : msg(e)));
  }, [op]);
  if (!op) return null;
  const close = () => A.closeBashOp();
  const kill = async e => {
    e.preventDefault(); if (pick == null) return;
    setBusy(true); setErr('');
    try { const r = await api('bash/kill', {id: op.id, index: op.index, pid: pick}); if (r && r.error) setErr(r.error); else setRes('Process ' + (r && r.pid != null ? r.pid : pick) + ' was killed.'); }
    catch (x) { setErr(msg(x)); }
    setBusy(false);
  };
  return (
    <Modal title="Kill Bash process" form={false} wide onClose={close}>
      <div onKeyDown={onEsc(close)}>
        <pre className="code-block">{op.command}</pre>
        {list == null && !err ? <p className="note">Looking for matching processes…</p> : null}
        {list && !list.length ? <p className="note">No matching process found. It may already have finished.</p> : null}
        {list && list.length ? <div className="pp-procs" role="radiogroup" aria-label="Candidate processes">
          {list.map(c => (
            <label key={c.pid} className={'pp-proc' + (pick === c.pid ? ' selected' : '')}>
              <input type="radio" name="kill-pid" checked={pick === c.pid} disabled={!!res} onChange={() => setPick(c.pid)} />
              <span><strong>{c.pid}</strong> {c.name || ''} <span className="micro">parent {c.parentPid == null ? '—' : c.parentPid} · started {c.started || '—'}</span>
                <span className="micro mono pp-cmd" title={c.commandLine || ''}>{c.commandLine || ''}</span></span>
            </label>))}
        </div> : null}
        {err ? <p className="note danger" role="alert">{err}</p> : null}
        {res ? <p className="note">{res}</p> : null}
        {list && list.length && !res ? <div className="actions"><button type="button" className="stop" onClick={kill} disabled={busy || pick == null}>{pick == null ? 'Select a process' : 'Kill process ' + pick}</button></div> : null}
      </div>
    </Modal>
  );
}
