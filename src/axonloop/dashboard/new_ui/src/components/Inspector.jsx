// Right inspector for the selected session and project: agents, Bash commands (with kill), project, usage.
import {useEffect, useState} from 'react';
import {app, useApp, save} from '../store.js';
import {ensureLoaded} from '../transcripts.js';
import {liveAgents, agentTree, recentSubagents, planCounts, bashRows} from '../model.js';
import {Icon, StatusBadge} from './Icon.jsx';
import {askKill} from './Overlays.jsx';
import {fmtTokens, statusOf, statusLabel, ago, MODEL_CLASS} from '../util.js';

const TABS = ['Agents', 'Bash', 'Project', 'Usage'];

function findAgent(nodes, key) {
  for (const n of nodes) {
    if (n.key === key) return n;
    const hit = findAgent(n.children || [], key);
    if (hit) return hit;
  }
  return null;
}

function AgentDetail({node, parentTitle}) {
  const openTranscript = () => {
    if (!node.transcriptId) return;
    app.set(s => ({tabs: s.tabs.includes(node.transcriptId) ? s.tabs : [...s.tabs, node.transcriptId].slice(-10), selected: node.transcriptId, view: 'chat'}));
    ensureLoaded(node.transcriptId);
  };
  return (
    <div className="detailbox">
      <div className="linehead"><b className="ellipsis">{node.title}</b><StatusBadge status={statusOf(node.state)} label={statusLabel(node.state)} /></div>
      {[
        ['Type', node.agentType || '—'],
        ['Model', node.model || 'not reported'],
        ['Depth', node.spawnDepth != null ? String(node.spawnDepth) : '—'],
        ['Launched by', node.parentAgentId ? 'agent ' + node.parentAgentId.slice(0, 8) : parentTitle || 'session'],
        ['Last activity', ago(node.lastActivity)],
        ['Agent id', node.agentId ? node.agentId.slice(0, 12) : '—']
      ].map(([k, v]) => <div key={k} className="kv"><span className="muted">{k}</span><span className="ellipsis">{v}</span></div>)}
      {node.children && node.children.length ? <div className="tiny muted">{node.children.length} launched agent{node.children.length === 1 ? '' : 's'}</div> : null}
      <button className="btn small" onClick={openTranscript} disabled={!node.transcriptId}>Open agent transcript</button>
    </div>
  );
}

function AgentsTab({session, state}) {
  const focus = useApp(s => s.agentFocus);
  const agents = session ? liveAgents(state, session.sessionId) : [];
  const tree = agentTree(agents);
  const liveIds = new Set(agents.map(a => a.agentId).filter(Boolean));
  const recent = session ? recentSubagents(session, liveIds) : [];
  const running = agents.filter(a => statusOf(a.state) === 'running').length;
  const node = findAgent(tree, focus);
  const Tree = ({nodes, depth}) => nodes.map(n => (
    <div key={n.key}>
      <button className={'tree-item ' + (focus === n.key ? 'chosen' : '')} style={{paddingLeft: 6 + depth * 14}}
        onClick={() => app.set({agentFocus: n.key})} title={n.agentType || n.title}>
        <i className={'dot ' + statusOf(n.state)} />
        <span className="ellipsis grow">{n.title}</span>
        {n.model ? <span className={'model ' + MODEL_CLASS(n.model)}>{n.model}</span> : null}
      </button>
      {n.children.length ? <Tree nodes={n.children} depth={depth + 1} /> : null}
    </div>
  ));
  if (!session) return <div className="empty">Select a session to see its agents.</div>;
  return (
    <>
      <div className="inspecttitle"><Icon name="agents" /> Agent tree <span className="count">{running} running</span></div>
      <div className="tiny muted" style={{marginBottom: 6}}>{session.title} · {agents.length} live · {recent.length} earlier</div>
      {tree.length ? <Tree nodes={tree} depth={0} /> : <div className="empty tiny">No agents running in this session right now.</div>}
      {recent.length ? (
        <>
          <div className="tiny muted" style={{margin: '10px 0 4px'}}>Earlier in this session</div>
          {recent.slice(0, 20).map(a => (
            <button key={a.key} className="tree-item muted" onClick={() => app.set({agentFocus: a.key})}>
              <i className="dot done" /><span className="ellipsis grow">{a.title}</span>
              {a.model ? <span className={'model ' + MODEL_CLASS(a.model)}>{a.model}</span> : null}
            </button>
          ))}
        </>
      ) : null}
      {node ? <AgentDetail node={node} parentTitle={session.title} /> : null}
      {!node && agents.length ? <div className="tiny muted" style={{marginTop: 8}}>Select an agent to see its launch chain and model.</div> : null}
    </>
  );
}

function BashTab({session}) {
  if (!session) return <div className="empty">Select a session to see its Bash commands.</div>;
  const rows = bashRows(session);
  const running = rows.filter(r => r.state === 'running').length;
  return (
    <>
      <div className="inspecttitle"><Icon name="terminal" /> Bash commands <span className="count">{running} running</span></div>
      <div className="tiny muted" style={{marginBottom: 6}}>Commands Claude Code started in this session. Only a running command can be killed, and only after you pick its process.</div>
      {rows.length ? rows.map(row => (
        <div key={row.index} className="cmdrow">
          <div className="line"><StatusBadge status={row.state} label={row.state === 'running' ? 'running' : 'done'} /><span className="grow" />
            <span className="mono muted tiny">{row.time ? ago(row.time) : ''}</span>
            {row.state === 'running' ? <button className="btn small danger" onClick={() => askKill(session, row)}><Icon name="stop" size={11} /> Kill…</button> : null}
          </div>
          <div className="mono ellipsis" title={row.command}>{row.command}</div>
        </div>
      )) : <div className="empty tiny">No Bash commands recorded for this session.</div>}
    </>
  );
}

function ProjectTab({project, summaries}) {
  const ov = useApp(s => (project ? s.overviews[project.id] : undefined));
  if (!project) return <div className="empty">No project selected.</div>;
  const pc = planCounts(summaries[project.id]);
  const settings = ov && ov.settings && ov.settings.values;
  const runner = ov && ov.runner;
  return (
    <>
      <div className="inspecttitle"><Icon name="folder" /> {project.name}</div>
      <div className="tiny muted ellipsis" style={{marginBottom: 8}} title={project.path}>{project.path}</div>
      {pc ? (
        <div className="metricstrip">
          <div><span className="muted">done</span><strong className="done">{pc.done}</strong></div>
          <div><span className="muted">running</span><strong className="running">{pc.running}</strong></div>
          <div><span className="muted">blocked</span><strong className="blocked">{pc.blocked}</strong></div>
          <div><span className="muted">ready</span><strong>{pc.ready}</strong></div>
        </div>
      ) : <div className="empty tiny">{project.source === 'axonloop' ? 'AxonLoop plan unavailable for this project.' : 'Not an AxonLoop project.'}</div>}
      <div className="kv"><span className="muted">Autonomous runner</span>
        <StatusBadge status={runner && runner.running ? 'running' : 'waiting'} label={runner && runner.running ? 'running' : runner && runner.state ? runner.state : 'stopped'} /></div>
      {settings ? (
        <>
          <div className="kv"><span className="muted">Permission mode</span><span>{settings.mode}</span></div>
          <div className="kv"><span className="muted">Agents</span><span>{settings.total} total · depth {settings.depth}</span></div>
          <div className="kv"><span className="muted">Haiku / Sonnet / Opus</span><span>{settings.haiku} / {settings.sonnet} / {settings.opus}</span></div>
        </>
      ) : null}
      <button className="btn small" onClick={() => app.set({view: 'overview'})}>Open project overview</button>
    </>
  );
}

function UsageTab({usage}) {
  return (
    <>
      <div className="inspecttitle"><Icon name="clock" /> Usage</div>
      <div className="tiny muted" style={{marginBottom: 6}}>{usage && usage.note ? usage.note : 'Estimated from local transcript token counts.'}</div>
      <div className="kv"><span className="muted">Last 5 hours</span><span>{usage ? fmtTokens(usage.fiveHour) : '—'}</span></div>
      <div className="kv"><span className="muted">Last 24 hours</span><span>{usage ? fmtTokens(usage.day) : '—'}</span></div>
      <div className="kv"><span className="muted">Cache reads, 5 hours</span><span>{usage ? fmtTokens(usage.cacheReads5h) : '—'}</span></div>
      <div className="kv"><span className="muted">Transcript files counted</span><span>{usage ? usage.files : '—'}</span></div>
      <div className="kv"><span className="muted">Plan limits</span><span className="muted">Not available locally</span></div>
      <div className="tiny muted" style={{marginTop: 8}}>Weekly and 5-hour plan limits are not exposed to local tools, so no remaining percentage is shown.</div>
    </>
  );
}

export function Inspector({session, project}) {
  const tab = useApp(s => s.inspector);
  const state = useApp(s => s.state);
  const usage = useApp(s => s.usage);
  const summaries = useApp(s => s.summaries);
  const setTab = t => { save('inspector', t); app.set({inspector: t}); };
  return (
    <div className="inspectorinner">
      <div className="panehead">INSPECTOR</div>
      <div className="insptabs" role="tablist">
        {TABS.map(t => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>{t}</button>)}
      </div>
      <div className="inspectsection">
        {tab === 'Agents' ? <AgentsTab session={session} state={state} /> : null}
        {tab === 'Bash' ? <BashTab session={session} /> : null}
        {tab === 'Project' ? <ProjectTab project={project} summaries={summaries} /> : null}
        {tab === 'Usage' ? <UsageTab usage={usage} /> : null}
      </div>
    </div>
  );
}
