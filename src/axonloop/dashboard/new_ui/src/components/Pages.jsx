// Project pages. Each page reads live data: AxonLoop CLI views through /hub/new/api/plan (read-only allowlist),
// project state and settings through /hub/workspace/api, and git through /hub/new/api/git (read-only).
// Anything that changes a project (runner, settings, permissions, opening a folder, trash) asks first, naming the target.
import {useEffect, useState} from 'react';
import {app, useApp, openDialog, toast, logAction} from '../store.js';
import {wsApi, newApi} from '../api.js';
import {refreshOverview} from '../live.js';
import {projectsOf, unmatchedSessions, planCounts, sessionsForProject} from '../model.js';
import {Icon, StatusBadge} from './Icon.jsx';
import {statusOf, statusLabel, arr} from '../util.js';

export const PAGES = [
  ['overview', 'Overview', 'dashboard'],
  ['runner', 'Autonomous runner', 'bolt'],
  ['decisions', 'Owner decisions', 'person'],
  ['blockers', 'Blockers', 'blocked'],
  ['board', 'Board', 'layout'],
  ['timeline', 'Timeline', 'timeline'],
  ['tasks', 'Tasks', 'list'],
  ['agents', 'Agents', 'agents'],
  ['quality', 'Quality & findings', 'shield'],
  ['tests', 'Tests', 'flask'],
  ['logs', 'Runs & logs', 'logs'],
  ['lessons', 'Lessons', 'bulb'],
  ['health', 'Status & health', 'health'],
  ['projects', 'Projects', 'folders'],
  ['git', 'Source control', 'git'],
  ['runtime', 'Claude runtime', 'terminal'],
  ['permissions', 'Permissions', 'lock'],
  ['activity', 'Activity log', 'clock'],
  ['trash', 'Trash', 'archive']
];

// Fetch one read-only AxonLoop view. Returns {data, error, loading, reload}.
function usePlan(kind, projectId, id = '') {
  const [st, setSt] = useState({data: null, error: '', loading: false});
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!projectId || !kind) return;
    let live = true;
    setSt(s => ({...s, loading: true, error: ''}));
    newApi('plan?kind=' + encodeURIComponent(kind) + '&projectId=' + encodeURIComponent(projectId) + (id ? '&id=' + encodeURIComponent(id) : ''))
      .then(r => { if (live) setSt({data: r.data, error: '', loading: false}); })
      .catch(e => { if (live) setSt({data: null, error: e.message, loading: false}); });
    return () => { live = false; };
  }, [kind, projectId, id, n]);
  return {...st, reload: () => setN(x => x + 1)};
}

function useGit(projectId, op, path = '') {
  const [st, setSt] = useState({data: null, error: '', loading: false});
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!projectId) return;
    let live = true;
    setSt(s => ({...s, loading: true, error: ''}));
    newApi('git?op=' + op + '&projectId=' + encodeURIComponent(projectId) + (path ? '&path=' + encodeURIComponent(path) : ''))
      .then(r => { if (live) setSt({data: r, error: '', loading: false}); })
      .catch(e => { if (live) setSt({data: null, error: e.message, loading: false}); });
    return () => { live = false; };
  }, [projectId, op, path, n]);
  return {...st, reload: () => setN(x => x + 1)};
}

const Section = ({title, sub, children, actions}) => (
  <section className="panel-block">
    <div className="blockhead"><b>{title}</b>{sub ? <span className="sub">{sub}</span> : null}<span className="grow" />{actions}</div>
    {children}
  </section>
);

const Empty = ({children}) => <div className="empty">{children}</div>;
const Err = ({error}) => (error ? <div className="err" role="alert">{error}</div> : null);
const Loading = ({on}) => (on ? <div className="tiny muted">Loading…</div> : null);

// Render an array of records as a table; columns come from the first record's keys (scalars only), capped.
function Rows({rows, cols, empty = 'Nothing here yet.'}) {
  if (!Array.isArray(rows) || !rows.length) return <Empty>{empty}</Empty>;
  const keys = cols || Object.keys(rows[0]).filter(k => ['string', 'number', 'boolean'].includes(typeof rows[0][k])).slice(0, 6);
  return (
    <div className="tablewrap"><table><thead><tr>{keys.map(k => <th key={k}>{k}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={r.id || i}>{keys.map(k => <td key={k} className="ellipsis">{typeof r[k] === 'object' ? JSON.stringify(r[k]) : String(r[k] ?? '—')}</td>)}</tr>)}</tbody></table></div>
  );
}

// Key/value view for a plain object (scalars only; nested values shown compactly).
function Kv({obj, skip = []}) {
  if (!obj || typeof obj !== 'object') return <Empty>Not available.</Empty>;
  return Object.entries(obj).filter(([k]) => !skip.includes(k)).map(([k, v]) => (
    <div key={k} className="kv"><span className="muted">{k}</span>
      <span className="ellipsis">{v && typeof v === 'object' ? JSON.stringify(v).slice(0, 160) : String(v ?? '—')}</span></div>
  ));
}

function runnerDialog(project, start) {
  openDialog({
    kind: 'confirm', danger: !start,
    title: start ? 'Start autonomous runner' : 'Stop autonomous runner',
    target: project.name + ' · ' + project.path,
    body: start
      ? 'The runner will schedule AxonLoop tasks for this project within its configured limits. It can launch agents; you can stop it at any time.'
      : 'The runner will stop scheduling new work. Tasks already running finish or are paused by AxonLoop.',
    confirmLabel: start ? 'Start runner' : 'Stop runner',
    onConfirm: async () => {
      const r = await wsApi('project/runner', {projectId: project.id, action: start ? 'start' : 'stop'});
      logAction((start ? 'Started' : 'Stopped') + ' autonomous runner · ' + project.name + (r && r.ok === false ? ' (failed)' : ''), start ? 'action' : 'danger');
      await refreshOverview(project.id);
      if (r && r.ok === false) throw Error(r.output || 'The runner did not change state.');
      toast('Runner ' + (start ? 'started' : 'stopped'));
    }
  });
}

function NoProject() { return <Empty>Pick a project in the left rail first.</Empty>; }
function NotInstalled({project}) {
  return <Empty>AxonLoop is not set up in {project.name}. The plan and runner appear once AxonLoop is installed in this folder.</Empty>;
}

function OverviewPage({project, summaries}) {
  const ov = useApp(s => s.overviews[project.id]);
  const pc = planCounts(summaries[project.id]);
  const blockers = usePlan('blockers', project.id);
  const critical = usePlan('critical', project.id);
  const runs = usePlan('runs', project.id);
  const installed = !!(ov && ov.plan && ov.plan.installed !== false);
  if (ov && !installed) return <NotInstalled project={project} />;
  const runner = (ov && ov.runner) || {};
  return (
    <>
      {pc ? (
        <div className="metricstrip">
          {[['Done', pc.done, 'done'], ['Running', pc.running, 'running'], ['Ready', pc.ready], ['Review', pc.review], ['Blocked', pc.blocked, 'blocked']]
            .map(([t, v, c]) => <div key={t}><span className="muted">{t}</span><strong className={c || ''}>{v}</strong></div>)}
        </div>
      ) : <Empty>{summaries[project.id] && summaries[project.id].error ? 'Plan summary unavailable.' : 'Loading the plan…'}</Empty>}
      <div className="pagegrid">
        <Section title="Autonomous runner" sub={runner.state || ''}
          actions={runner.running ? <button className="btn small danger" onClick={() => runnerDialog(project, false)}><Icon name="stop" size={11} /> Stop</button>
            : <button className="btn small primary" onClick={() => runnerDialog(project, true)}><Icon name="play" size={11} /> Start</button>}>
          <div className="kv"><span className="muted">Status</span><StatusBadge status={runner.running ? 'running' : 'waiting'} label={runner.running ? 'running' : 'stopped'} /></div>
          {runner.reason ? <div className="tiny muted">{runner.reason}</div> : null}
          {runner.work ? <div className="kv"><span className="muted">Work</span><span>{Object.entries(runner.work).map(([k, v]) => k + ' ' + v).join(' · ')}</span></div> : null}
        </Section>
        <Section title="Critical path"><Rows rows={critical.data} cols={['id', 'title', 'status', 'model']} empty={critical.loading ? 'Loading…' : 'No unfinished critical path.'} /><Err error={critical.error} /></Section>
      </div>
      <Section title="Blocked work" sub={blockers.data ? blockers.data.length + ' blocked' : ''}>
        <Rows rows={(blockers.data || []).slice(0, 8)} cols={['id', 'title', 'phase', 'risk']} empty={blockers.loading ? 'Loading…' : 'Nothing is blocked.'} />
        <Err error={blockers.error} />
      </Section>
      <Section title="Latest test runs"><Rows rows={(runs.data || []).slice(0, 8)} cols={['test', 'status', 'at', 'seconds']} empty={runs.loading ? 'Loading…' : 'No test runs recorded.'} /></Section>
      <Section title="Settings" sub="change them on the Settings page">
        <Kv obj={ov && ov.settings && ov.settings.values} />
      </Section>
    </>
  );
}

function RunnerPage({project, summaries}) {
  const ov = useApp(s => s.overviews[project.id]);
  const policy = usePlan('policy', project.id);
  const runner = (ov && ov.runner) || {};
  return (
    <>
      <Section title="Runner" sub={runner.state || ''}
        actions={runner.running ? <button className="btn danger" onClick={() => runnerDialog(project, false)}><Icon name="stop" size={11} /> Stop runner</button>
          : <button className="btn primary" onClick={() => runnerDialog(project, true)}><Icon name="play" size={11} /> Start runner</button>}>
        <Kv obj={runner} skip={['work']} />
        {runner.work ? <div className="kv"><span className="muted">Work</span><span>{Object.entries(runner.work).map(([k, v]) => k + ' ' + v).join(' · ')}</span></div> : null}
        <p className="tiny muted">Starting and stopping always asks first. Agent limits and modes are on the Settings page.</p>
      </Section>
      <Section title="Autonomy policy" sub="from AxonLoop (read-only here)"><Kv obj={policy.data} skip={['schema_version']} /><Err error={policy.error} /></Section>
      <Section title="Concurrent work" sub={summaries[project.id] ? 'active models' : ''}>
        <Kv obj={summaries[project.id] && summaries[project.id].active_models} />
      </Section>
    </>
  );
}

function DecisionsPage({project}) {
  const bl = usePlan('blockers', project.id);
  const decisions = (bl.data || []).filter(t => arr(t.blockers).some(b => b.kind === 'owner-decision'));
  return (
    <>
      <Section title="Owner decisions" sub={decisions.length + ' waiting'}>
        <p className="tiny muted">These need your answer. Record a decision with the AxonLoop CLI in the project folder, for example <span className="mono">python .axonloop/axonloop.py task decision &lt;task-id&gt; …</span>. The workspace does not record decisions on your behalf.</p>
        {decisions.length ? decisions.map(t => (
          <div key={t.id} className="taskmini">
            <div className="linehead"><span className="mono">{t.id}</span><StatusBadge status={statusOf(t.status)} label={statusLabel(t.status)} /></div>
            <b>{t.title}</b>
            {arr(t.blockers).filter(b => b.kind === 'owner-decision').map((b, i) => <p key={i} className="tiny">{b.reason}</p>)}
          </div>
        )) : <Empty>{bl.loading ? 'Loading…' : 'No owner decisions are waiting.'}</Empty>}
        <Err error={bl.error} />
      </Section>
    </>
  );
}

function BlockersPage({project}) {
  const bl = usePlan('blockers', project.id);
  return (
    <Section title="Blocked tasks" sub={(bl.data || []).length + ' blocked'} actions={<button className="btn small" onClick={bl.reload}><Icon name="refresh" size={11} /> Reload</button>}>
      {(bl.data || []).length ? (bl.data || []).map(t => (
        <div key={t.id} className="taskmini">
          <div className="linehead"><span className="mono">{t.id}</span><StatusBadge status={statusOf(t.status)} label={statusLabel(t.status)} /><span className="grow" /><span className="tiny muted">{t.phase || ''}</span></div>
          <b>{t.title}</b>
          {arr(t.blockers).map((b, i) => <p key={i} className="tiny">{b.kind ? '[' + b.kind + '] ' : ''}{b.reason}{b.fix ? ' · fix: ' + b.fix : ''}</p>)}
        </div>
      )) : <Empty>{bl.loading ? 'Loading…' : 'No blocked tasks.'}</Empty>}
      <Err error={bl.error} />
    </Section>
  );
}

function BoardPage({project}) {
  const t = usePlan('tasks', project.id);
  const lanes = ['planned', 'running', 'review', 'blocked', 'done'];
  const tasks = arr(t.data);
  return (
    <>
      <p className="tiny muted">Status lanes read from the AxonLoop plan (read-only). Task changes go through the CLI.</p>
      <div className="kanban">
        {lanes.map(s => {
          const cards = tasks.filter(x => x.status === s);
          return (
            <div key={s} className="kanban-col">
              <div className="linehead"><StatusBadge status={statusOf(s)} label={s} /><span className="grow" /><span className="count">{cards.length}</span></div>
              {cards.map(x => (
                <div key={x.id} className="kanban-task">
                  <div className="linehead"><span className="mono sub">{x.id}</span><span className="grow" /><span className="tiny muted">{x.risk || ''}</span></div>
                  <b>{x.title}</b>
                  <span className={'model ' + String(x.model || '').toLowerCase()}>{x.model || '—'}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <Err error={t.error} />
    </>
  );
}

function TimelinePage({project}) {
  const t = usePlan('tasks', project.id);
  const crit = usePlan('critical', project.id);
  const runs = usePlan('runs', project.id);
  const log = useGit(project.id, 'log');
  return (
    <>
      <Section title="Recent runs" sub="recorded by AxonLoop, newest first">
        <Rows rows={runs.data} cols={['test', 'status', 'exit_code', 'seconds', 'at']} empty={runs.loading ? 'Loading…' : (runs.error || 'No runs recorded.')} />
      </Section>
      <Section title="Commits" sub="history of this project's repository">
        {log.data && log.data.repo === false ? <Empty>This project is not a git repository.</Empty>
          : <Rows rows={log.data && log.data.commits} cols={['hash', 'date', 'author', 'subject']} empty={log.loading ? 'Loading…' : (log.error || 'No commits.')} />}
      </Section>
      <Section title="Critical path" sub="unfinished work that blocks the most">
        <Rows rows={crit.data} cols={['id', 'title', 'status', 'model']} empty={crit.loading ? 'Loading…' : 'Nothing on the critical path.'} />
      </Section>
      <Section title="Dependencies" sub="each task and what it waits for">
        {arr(t.data).length ? arr(t.data).map(x => (
          <div key={x.id} className="eventrow"><span className="mono sub">{x.id}</span><StatusBadge status={statusOf(x.status)} label={statusLabel(x.status)} />
            <span className="ellipsis grow">{x.title}</span><span className="tiny muted">{arr(x.deps).length ? 'after ' + arr(x.deps).join(', ') : 'no dependencies'}</span></div>
        )) : <Empty>{t.loading ? 'Loading…' : 'No tasks.'}</Empty>}
      </Section>
    </>
  );
}

function TasksPage({project}) {
  const t = usePlan('tasks', project.id);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('all');
  const [picked, setPicked] = useState('');
  const detail = usePlan('task', picked ? project.id : '', picked);
  const rows = arr(t.data).filter(x => (status === 'all' || x.status === status) && (x.id + ' ' + x.title).toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <div className="pageactions">
        <input className="filterinput" placeholder="Filter by id or title…" value={q} onChange={e => setQ(e.target.value)} aria-label="Filter tasks" />
        <select value={status} onChange={e => setStatus(e.target.value)} aria-label="Status">
          {['all', 'planned', 'running', 'review', 'blocked', 'done', 'cancelled'].map(s => <option key={s} value={s}>{s}</option>)}
        </select>
        <span className="tiny muted">{rows.length} of {arr(t.data).length}</span>
      </div>
      <div className="tablewrap"><table><thead><tr><th>ID</th><th>Task</th><th>Status</th><th>Model</th><th>Phase</th><th>Risk</th></tr></thead>
        <tbody>{rows.map(x => (
          <tr key={x.id} className={picked === x.id ? 'chosen' : ''} onClick={() => setPicked(x.id)}>
            <td className="mono">{x.id}</td><td><button className="task-title" onClick={() => setPicked(x.id)}>{x.title}</button></td>
            <td><StatusBadge status={statusOf(x.status)} label={statusLabel(x.status)} /></td><td>{x.model || '—'}</td><td>{x.phase || '—'}</td><td>{x.risk || '—'}</td>
          </tr>
        ))}</tbody></table></div>
      {picked ? (
        <Section title={'Task ' + picked} sub={detail.loading ? 'loading…' : ''}>
          {detail.data ? (
            <div className="detailbox">
              <div className="kv"><span className="muted">Why</span><span>{detail.data.why || '—'}</span></div>
              <div className="kv"><span className="muted">Files</span><span>{arr(detail.data.files).join(', ') || '—'}</span></div>
              <div className="kv"><span className="muted">Acceptance</span><span>{arr(detail.data.acceptance).join(' · ') || '—'}</span></div>
              <div className="kv"><span className="muted">Dependencies</span><span>{arr(detail.data.deps).join(', ') || 'none'}</span></div>
              {arr(detail.data.blockers).length ? <div className="kv"><span className="muted">Blockers</span><span>{arr(detail.data.blockers).map(b => b.reason).join(' · ')}</span></div> : null}
            </div>
          ) : null}
          <Err error={detail.error} />
        </Section>
      ) : null}
      <Err error={t.error} />
    </>
  );
}

function AgentsPage({project, state}) {
  const agents = usePlan('agents', project.id);
  const summary = useApp(s => s.summaries[project.id]);
  const claude = sessionsForProject(state, project).flatMap(s => arr(s.subagentList));
  return (
    <>
      <div className="metricstrip">
        <div><span className="muted">AxonLoop agents</span><strong>{arr(agents.data).length}</strong></div>
        <div><span className="muted">Claude subagents seen</span><strong>{claude.length}</strong></div>
        <div><span className="muted">Max concurrent</span><strong>{summary && summary.limits ? summary.limits.total : '—'}</strong></div>
        <div><span className="muted">Max depth</span><strong>{summary && summary.limits ? summary.limits.spawn_depth : '—'}</strong></div>
      </div>
      <Section title="AxonLoop agents" sub="from the AxonLoop agent records"><Rows rows={agents.data} cols={['id', 'type', 'status', 'label', 'configured_model', 'elapsed_seconds']} empty={agents.loading ? 'Loading…' : 'No AxonLoop agents recorded.'} /><Err error={agents.error} /></Section>
      <Section title="Claude Code subagents" sub="from transcripts, live and recent">
        <p className="tiny muted">Open a session in the left rail to see its agent tree and each agent’s launch chain.</p>
      </Section>
    </>
  );
}

function QualityPage({project}) {
  const t = usePlan('testing', project.id);
  const f = usePlan('findings', project.id);
  const fx = usePlan('fixers', project.id);
  return (
    <>
      <Section title="Test evidence" sub="each required test and its latest result"><Rows rows={t.data} cols={['id', 'required']} empty={t.loading ? 'Loading…' : 'No test requirements.'} /><Err error={t.error} /></Section>
      <Section title="Findings"><Rows rows={f.data} empty={f.loading ? 'Loading…' : 'No open findings.'} /><Err error={f.error} /></Section>
      <Section title="Fixers"><Rows rows={fx.data} empty={fx.loading ? 'Loading…' : 'No fixers assigned.'} /><Err error={fx.error} /></Section>
    </>
  );
}

function TestsPage({project}) {
  const t = usePlan('testing', project.id);
  const runs = usePlan('runs', project.id);
  return (
    <>
      <Section title="Required tests" sub="latest recorded result">
        {arr(t.data).length ? arr(t.data).map(x => (
          <div key={x.id} className="eventrow"><span className="mono sub">{x.id}</span>
            <StatusBadge status={x.last ? statusOf(x.last.status) : 'waiting'} label={x.last ? x.last.status : 'never run'} />
            <span className="ellipsis grow">{arr(x.tasks).join(', ')}</span><span className="tiny muted">{x.last ? x.last.seconds + 's' : ''}</span></div>
        )) : <Empty>{t.loading ? 'Loading…' : 'No tests are required.'}</Empty>}
        <Err error={t.error} />
      </Section>
      <Section title="Run history"><Rows rows={runs.data} cols={['test', 'status', 'exit_code', 'seconds', 'at']} empty={runs.loading ? 'Loading…' : 'No runs recorded.'} /></Section>
      <p className="tiny muted">Tests are run by AxonLoop, not from this page. This page shows the recorded results only.</p>
    </>
  );
}

function LogsPage({project}) {
  const runs = usePlan('runs', project.id);
  const [q, setQ] = useState('');
  const lines = arr(runs.data).filter(r => JSON.stringify(r).toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <div className="pageactions"><input className="filterinput" placeholder="Filter runs…" value={q} onChange={e => setQ(e.target.value)} aria-label="Filter runs" />
        <button className="btn small" onClick={runs.reload}><Icon name="refresh" size={11} /> Reload</button></div>
      <pre className="logblock">{lines.length ? lines.map(r => `${r.at || ''}  ${String(r.status || '').padEnd(6)}  ${r.test || ''}  exit=${r.exit_code ?? '—'}  ${r.seconds ?? '—'}s`).join('\n') : (runs.loading ? 'Loading…' : 'No runs recorded.')}</pre>
      <Err error={runs.error} />
    </>
  );
}

function LessonsPage({project}) {
  const l = usePlan('learn', project.id);
  return (
    <Section title="Lessons" sub="saved by AxonLoop from past work">
      {arr(l.data).length ? <div className="lesson-grid">{arr(l.data).map(x => (
        <div key={x.id} className="pagecard"><div className="sub">{x.category} · {x.kind}</div><p>{x.text}</p></div>
      ))}</div> : <Empty>{l.loading ? 'Loading…' : 'No lessons recorded.'}</Empty>}
      <Err error={l.error} />
    </Section>
  );
}

function HealthPage({project}) {
  const h = usePlan('health', project.id);
  const doc = usePlan('doctor', project.id);
  const res = usePlan('resources', project.id);
  const [rt, setRt] = useState(null);
  const [rtErr, setRtErr] = useState('');
  useEffect(() => { newApi('runtime').then(setRt).catch(e => setRtErr(e.message)); }, []);
  return (
    <>
      <div className="pagegrid">
        <Section title="Plan health" actions={<button className="btn small" onClick={h.reload}><Icon name="refresh" size={11} /> Recheck</button>}>
          <Kv obj={h.data} skip={['stale', 'warnings', 'critical_path', 'progress', 'duplicates', 'bottlenecks']} />
          {arr(h.data && h.data.warnings).map((w, i) => <div key={i} className="err">{w}</div>)}
          {arr(h.data && h.data.stale).map(s => <div key={s.id} className="tiny">Stale: {s.id} ({s.status}, {s.hours}h, {s.owner})</div>)}
          <Err error={h.error} />
        </Section>
        <Section title="Environment (AxonLoop)"><Kv obj={doc.data} skip={['platform', 'root']} /><Kv obj={res.data} /><Err error={doc.error || res.error} /></Section>
        <Section title="Claude Code on this machine">
          {rt ? (
            <>
              <div className="kv"><span className="muted">claude</span><StatusBadge status={rt.claude.found ? 'done' : 'waiting'} label={rt.claude.found ? (rt.claude.version || 'found') : 'not found'} /></div>
              {rt.claude.error ? <div className="err">{rt.claude.error}</div> : null}
              <div className="kv"><span className="muted">codex</span><span>{rt.codex.found ? 'found' : 'not found'}</span></div>
            </>
          ) : <div className="tiny muted">{rtErr ? 'Unavailable: ' + rtErr : 'Checking…'}</div>}
        </Section>
      </div>
    </>
  );
}

function ProjectsPage() {
  const state = useApp(s => s.state);
  const projects = projectsOf(state);
  const unmatched = unmatchedSessions(state);
  const [path, setPath] = useState('');
  const [name, setName] = useState('');
  const open = () => {
    const p = path.trim();
    openDialog({
      kind: 'confirm', title: 'Open project folder', target: p,
      body: 'Adds this folder to the workspace. Its AxonLoop files are read, but nothing in it is run or changed.',
      confirmLabel: 'Open folder',
      blocked: () => !p,
      onConfirm: async () => {
        await wsApi('projects', {path: p, name: name.trim() || undefined});
        logAction('Opened project folder ' + p);
        setPath(''); setName('');
        toast('Folder opened');
      }
    });
  };
  return (
    <>
      <Section title="Projects" sub={projects.length + ' registered'}>
        {projects.length ? (
          <div className="tablewrap"><table><thead><tr><th>Project</th><th>Source</th><th>Version</th><th>Path</th><th /></tr></thead>
            <tbody>{projects.map(p => (
              <tr key={p.id}><td>{p.name}</td><td>{p.source}</td><td>{p.version || '—'}</td><td className="mono ellipsis">{p.path}</td>
                <td><button className="btn small" onClick={() => app.set({projectId: p.id, view: 'overview'})}>Open</button></td></tr>
            ))}</tbody></table></div>
        ) : <Empty>No projects yet.</Empty>}
      </Section>
      <Section title="Open a folder" sub="registers a folder; nothing is executed">
        <div className="pageactions">
          <input className="wideinput mono" placeholder="Folder path, e.g. D:\Projects\my-app" value={path} onChange={e => setPath(e.target.value)} aria-label="Folder path" />
          <input placeholder="Name (optional)" value={name} onChange={e => setName(e.target.value)} aria-label="Project name" />
          <button className="btn primary" disabled={!path.trim()} onClick={open}>Open folder…</button>
        </div>
      </Section>
      <Section title="Other Claude Code folders" sub={unmatched.length + ' not registered'}>
        {unmatched.length ? unmatched.slice(0, 50).map(s => (
          <div key={s.transcriptId || s.sessionId} className="eventrow"><span className="ellipsis grow">{s.folderLabel}</span><span className="tiny muted">{s.title}</span></div>
        )) : <Empty>Every Claude Code folder is a registered project.</Empty>}
      </Section>
    </>
  );
}

function GitPage({project}) {
  const [file, setFile] = useState('');
  const [view, setView] = useState('status');
  const st = useGit(project.id, 'status');
  const log = useGit(project.id, 'log');
  const diff = useGit(file ? project.id : '', 'diff', file);
  const repo = st.data && st.data.repo;
  return (
    <>
      <div className="cap-note"><b>Source control · read-only</b><div className="sub">Shows status, history and diffs from {project.name}. Staging, committing and pushing are not available here; use your own git tools.</div></div>
      <div className="pageactions">
        <div className="seg" role="group" aria-label="Git view">
          <button className={view === 'status' ? 'on' : ''} onClick={() => setView('status')}>Changes</button>
          <button className={view === 'log' ? 'on' : ''} onClick={() => setView('log')}>History</button>
        </div>
        <span className="mono">{st.data && st.data.branch ? st.data.branch : ''}</span>
        <span className="grow" />
        <button className="btn small" onClick={() => { st.reload(); log.reload(); }}><Icon name="refresh" size={11} /> Refresh</button>
      </div>
      <Err error={st.error || log.error} />
      {st.data && !repo ? <Empty>This folder is not a git repository.</Empty> : null}
      {repo && view === 'status' ? (
        <div className="git-split">
          <Section title={'Changed files · ' + arr(st.data.files).length}>
            {arr(st.data.files).length ? arr(st.data.files).map(f => (
              <button key={f.path} className={'gitfile ' + (file === f.path ? 'git-selected' : '')} onClick={() => setFile(f.path)}>
                <span className="mark">{(f.index + f.worktree).trim() || '?'}</span><span className="ellipsis mono">{f.path}</span>
              </button>
            )) : <Empty>Working tree clean.</Empty>}
            {st.data.truncated ? <div className="tiny muted">Showing the first 500 files.</div> : null}
          </Section>
          <Section title="Diff" sub={file || 'select a file'}>
            {diff.data && diff.data.diff ? (
              <div className="git-diff">{diff.data.diff.split('\n').map((l, i) => <div key={i} className={l.startsWith('+') ? 'add' : l.startsWith('-') ? 'del' : ''}>{l}</div>)}</div>
            ) : <Empty>{diff.loading ? 'Loading…' : file ? 'No diff for this file (it may be untracked).' : 'Select a file to see its diff.'}</Empty>}
            <Err error={diff.error} />
          </Section>
        </div>
      ) : null}
      {repo && view === 'log' ? (
        <Section title="Recent commits">
          <Rows rows={log.data && log.data.commits} cols={['hash', 'author', 'date', 'subject']} empty={log.loading ? 'Loading…' : 'No commits.'} />
        </Section>
      ) : null}
    </>
  );
}

function RuntimePage() {
  const state = useApp(s => s.state);
  const [rt, setRt] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { newApi('runtime').then(setRt).catch(e => setErr(e.message)); }, []);
  const caps = (state && state.capabilities) || {};
  const rows = [
    ['Session transcripts', caps.transcripts ? 'available' : 'off', 'Claude Code transcripts are read from disk (read-only).'],
    ['Agent SDK streaming', caps.sdk ? 'available' : 'not connected', 'Needed for interactive questions and approvals from the workspace.'],
    ['Interactive terminal (PTY)', caps.pty ? 'available' : 'off', 'The Bash pane shows commands Claude Code ran; it is not a shell.'],
    ['Browser terminal (xterm)', caps.xterm ? 'available' : 'off', '']
  ];
  return (
    <>
      <Section title="Claude Code CLI">
        {rt ? <>
          <div className="kv"><span className="muted">claude</span><StatusBadge status={rt.claude.found ? 'done' : 'waiting'} label={rt.claude.found ? (rt.claude.version || 'found') : 'not found'} /></div>
          {rt.claude.error ? <div className="err">{rt.claude.error}</div> : null}
        </> : <Empty>{err ? 'Unavailable: ' + err : 'Checking…'}</Empty>}
      </Section>
      <Section title="Hub capabilities">
        <Rows rows={rows.map(([a, b, c]) => ({capability: a, status: b, note: c}))} cols={['capability', 'status', 'note']} />
      </Section>
    </>
  );
}

function PermissionsPage({project}) {
  const ov = useApp(s => s.overviews[project.id]);
  const policy = usePlan('policy', project.id);
  const values = (ov && ov.settings && ov.settings.values) || {};
  const modes = (ov && ov.settings && ov.settings.modes) || ['standard', 'autonomous'];
  const change = mode => {
    if (mode === values.mode) return;
    openDialog({
      kind: 'confirm', danger: mode === 'autonomous', title: 'Change permission mode',
      target: project.name + ': ' + (values.mode || '?') + ' → ' + mode,
      body: mode === 'autonomous'
        ? 'Autonomous lets AxonLoop schedule and run work without asking each time. Use it only when you trust the plan.'
        : 'Standard keeps the usual confirmations for agents and runner actions.',
      confirmLabel: 'Change mode',
      onConfirm: async () => {
        await wsApi('project/settings', {projectId: project.id, values: {mode}});
        logAction('Permission mode for ' + project.name + ': ' + mode, mode === 'autonomous' ? 'danger' : 'action');
        await refreshOverview(project.id);
        toast('Permission mode updated');
      }
    });
  };
  return (
    <>
      <Section title="Mode" sub={project.name}>
        <div className="settingsrow"><span>Permission mode</span>
          <select value={values.mode || ''} onChange={e => change(e.target.value)} aria-label="Permission mode">
            {modes.map(m => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
      </Section>
      <Section title="AxonLoop policy" sub="read-only"><Kv obj={policy.data} skip={['schema_version']} /><Err error={policy.error} /></Section>
    </>
  );
}

function SettingsPage({project}) {
  const ov = useApp(s => s.overviews[project.id]);
  const keys = (ov && ov.settings && ov.settings.keys) || [];
  const base = (ov && ov.settings && ov.settings.values) || {};
  const [vals, setVals] = useState({});
  useEffect(() => { setVals({}); }, [project.id, ov]);
  const numeric = ['total', 'depth', 'haiku', 'sonnet', 'opus'];
  const changed = Object.entries(vals).filter(([k, v]) => String(base[k]) !== String(v));
  const save = () => openDialog({
    kind: 'confirm', title: 'Save project settings', target: project.name,
    body: changed.map(([k, v]) => k + ': ' + base[k] + ' → ' + v).join(' · '),
    confirmLabel: 'Save settings',
    onConfirm: async () => {
      const values = Object.fromEntries(changed.map(([k, v]) => [k, numeric.includes(k) ? Number(v) : v]));
      await wsApi('project/settings', {projectId: project.id, values});
      logAction('Saved settings for ' + project.name + ': ' + Object.keys(values).join(', '));
      setVals({});
      await refreshOverview(project.id);
      toast('Settings saved');
    }
  });
  if (!keys.length) return <Empty>Settings are not available: AxonLoop is not installed in this folder.</Empty>;
  return (
    <>
      <Section title="Agent limits" sub="saved to the project through AxonLoop">
        {keys.map(k => (
          <div key={k} className="settingsrow"><label htmlFor={'cfg-' + k}>{k}</label>
            {k === 'mode' ? (
              <select id={'cfg-' + k} value={vals[k] ?? base[k]} onChange={e => setVals(v => ({...v, [k]: e.target.value}))}>
                {(ov.settings.modes || []).map(m => <option key={m} value={m}>{m}</option>)}
              </select>
            ) : (
              <input id={'cfg-' + k} type="number" min="0" max="100" style={{width: 75}} value={vals[k] ?? base[k] ?? ''}
                onChange={e => setVals(v => ({...v, [k]: e.target.value}))} />
            )}
          </div>
        ))}
        <div className="pageactions">
          <button className="btn primary" disabled={!changed.length} onClick={save}>Save… ({changed.length} change{changed.length === 1 ? '' : 's'})</button>
        </div>
      </Section>
    </>
  );
}

function ActivityPage() {
  const log = useApp(s => s.log);
  return (
    <Section title="Activity from this page" sub="actions you took here, this session only">
      {log.length ? log.map((l, i) => <div key={i} className={'eventrow ' + (l.kind === 'danger' ? 'failed' : '')}><span className="mono sub">{l.time}</span><span>{l.text}</span></div>)
        : <Empty>Nothing yet. Sends, renames, trash, kills and runner or settings changes appear here.</Empty>}
    </Section>
  );
}

function TrashPage() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { newApi('trash').then(setData).catch(e => setErr(e.message)); }, []);
  return (
    <>
      <div className="cap-note"><b>Moved sessions</b><div className="sub">Trashed transcripts are kept in the AxonLoop trash folder and are never permanently deleted. Restoring from here is not available yet.</div></div>
      <Section title="Trash" sub={data ? data.items.length + ' items' : ''}>
        {data && data.items.length ? data.items.map(it => (
          <div key={it.name} className="eventrow"><span className="mono sub">{it.name}</span><span className="ellipsis grow">{it.files.join(', ')}</span><span className="tiny muted">{it.fileCount} file{it.fileCount === 1 ? '' : 's'}</span></div>
        )) : <Empty>{err || (data ? 'Trash is empty.' : 'Loading…')}</Empty>}
      </Section>
    </>
  );
}

const RENDER = {
  overview: (p, sm) => <OverviewPage project={p} summaries={sm} />,
  runner: (p, sm) => <RunnerPage project={p} summaries={sm} />,
  decisions: p => <DecisionsPage project={p} />,
  blockers: p => <BlockersPage project={p} />,
  board: p => <BoardPage project={p} />,
  timeline: p => <TimelinePage project={p} />,
  tasks: p => <TasksPage project={p} />,
  agents: (p, sm, st) => <AgentsPage project={p} state={st} />,
  quality: p => <QualityPage project={p} />,
  tests: p => <TestsPage project={p} />,
  logs: p => <LogsPage project={p} />,
  lessons: p => <LessonsPage project={p} />,
  health: p => <HealthPage project={p} />,
  projects: () => <ProjectsPage />,
  git: p => <GitPage project={p} />,
  runtime: () => <RuntimePage />,
  permissions: p => <PermissionsPage project={p} />,
  settings: p => <SettingsPage project={p} />,
  activity: () => <ActivityPage />,
  trash: () => <TrashPage />
};

// Loads overview + plan for the selected project, then renders the requested page.
export function Pages({view, project, state, summaries}) {
  const title = (PAGES.find(p => p[0] === view) || [null, view])[1];
  useEffect(() => { if (project) { refreshOverview(project.id); } }, [project && project.id, view]);
  const needsProject = !['projects', 'runtime', 'activity', 'trash'].includes(view);
  const render = RENDER[view];
  return (
    <>
      <div className="sessionhead">
        <div className="grow">
          <div className="sessiontitle">{title}</div>
          <div className="sub">{project ? project.name + ' · AxonLoop' : 'AxonLoop'}</div>
        </div>
        <button className="btn small" onClick={() => app.set({view: 'chat'})}>Back to chat</button>
      </div>
      <div className="pagebody">
        {needsProject && !project ? <NoProject /> : render ? render(project, summaries, state) : <Empty>This page is not available.</Empty>}
      </div>
    </>
  );
}
