// Pure selectors over the workspace state. Missing server values stay null and the UI shows an em dash.
// Matching rules mirror the existing workspace: a transcript folder belongs to a project when its decoded path equals
// the project path, its folder name equals Claude Code's encoding of that path, or its recorded cwd is the path.
import {arr, normPath, encodeFolder, projectName, clean, parseTime} from './util.js';

export const projectsOf = state => arr(state && state.projects);
export const itemsOf = state => arr(state && state.discovered && state.discovered.projects && state.discovered.projects.items);
export const discoveryStatus = state => (state && state.discovered && state.discovered.projects && state.discovered.projects.status) || 'pending';

// Normalised session. transcriptId opens the chat; sessionId ties its subagents to it.
export function normSession(s, item) {
  const prompt = clean(s.firstPrompt || s.summary || '', 160);
  const title = 'title' in s ? clean(s.title || '', 120) : prompt;
  return {
    transcriptId: s.transcriptId || null,
    sessionId: String(s.sessionId || s.id || ''),
    state: s.state || s.status || 'unknown',
    lastActivity: s.lastActivity || null,
    title: title || 'Untitled session',
    untitled: !title,
    prompt,
    cwd: s.cwd || (item && item.path) || null,
    folder: item ? item.folder : null,
    projectPath: item ? item.path || null : null,
    folderLabel: item ? projectName(item.path) || item.folder : '',
    subagentList: arr(s.subagents).filter(x => x && typeof x === 'object'),
    subagentCount: typeof s.subagentCount === 'number' ? s.subagentCount : arr(s.subagents).length,
    bash: arr(s.bash),
    matchedProcess: s.matchedProcess === true
  };
}

const sessionCache = new WeakMap();
// All sessions, active first, then most recent. Memoised per discovery snapshot.
export function allSessions(state) {
  const dp = state && state.discovered;
  if (!dp) return [];
  if (sessionCache.has(dp)) return sessionCache.get(dp);
  const out = itemsOf(state).flatMap(it => arr(it.sessions).map(s => normSession(s, it)))
    .sort((a, b) => ((b.state === 'active') - (a.state === 'active')) || (parseTime(b.lastActivity) - parseTime(a.lastActivity)));
  sessionCache.set(dp, out);
  return out;
}

const matches = (session, project) => {
  const want = normPath(project.path);
  return (session.projectPath && normPath(session.projectPath) === want)
    || (session.folder && session.folder.toLowerCase() === encodeFolder(project.path))
    || (session.cwd && normPath(session.cwd) === want);
};
export function sessionsForProject(state, project) {
  if (!project || !project.path) return [];
  return allSessions(state).filter(s => matches(s, project));
}
// Claude Code folders that match no registered project (shown under "Other folders", never hidden).
export function unmatchedSessions(state) {
  const projects = projectsOf(state);
  return allSessions(state).filter(s => !projects.some(p => p.path && matches(s, p)));
}

// Live subagents of one session (discovered.agents.items), normalised.
export function liveAgents(state, sessionId) {
  const ag = state && state.discovered && state.discovered.agents;
  return arr(ag && ag.items).filter(a => a && a.sessionId === sessionId).map(normAgent);
}
export function normAgent(a) {
  const type = clean(a.agentType || '', 40);
  const desc = clean(a.title || a.description || a.name || '', 80);
  return {
    key: a.agentId || a.transcriptId || Math.random().toString(36).slice(2),
    transcriptId: a.transcriptId || null,
    agentId: a.agentId || null,
    sessionId: a.sessionId || null,
    parentAgentId: a.parentAgentId || null,
    spawnDepth: typeof a.spawnDepth === 'number' ? a.spawnDepth : null,
    state: a.state || 'unknown',
    model: a.model || null,
    agentType: type || null,
    title: desc || type || 'Agent ' + String(a.agentId || '').slice(0, 8),
    lastActivity: a.lastActivity || null
  };
}

// Nest agents under the agent that launched them (parentAgentId). Unknown parents become roots.
export function agentTree(agents) {
  const byId = new Map(agents.filter(a => a.agentId).map(a => [a.agentId, {...a, children: []}]));
  const roots = [];
  for (const node of byId.values()) {
    const parent = node.parentAgentId && byId.get(node.parentAgentId);
    if (parent && parent !== node) parent.children.push(node);
    else roots.push(node);
  }
  for (const a of agents) if (!a.agentId) roots.push({...a, children: []});
  return roots;
}

// Finished subagents of a session that are no longer live, newest first (capped by the server).
export function recentSubagents(session, liveIds) {
  if (!session) return [];
  return [...session.subagentList]
    .sort((a, b) => parseTime(b.lastActivity) - parseTime(a.lastActivity))
    .filter(a => !liveIds.has(a.agentId))
    .map(a => ({
      key: a.agentId || a.transcriptId, transcriptId: a.transcriptId || null, agentId: a.agentId || null,
      title: clean(a.title || a.description || a.name || '', 80) || 'Agent ' + String(a.agentId || '').slice(0, 8),
      agentType: clean(a.agentType || '', 40) || null, state: 'done', model: a.model || null, lastActivity: a.lastActivity || null
    }));
}

// Plan counts for the rail and overview. Null when AxonLoop is not installed or the summary failed.
export function planCounts(summary) {
  if (!summary || summary.error || !summary.counts) return null;
  const c = summary.counts;
  return {done: c.done || 0, running: c.running || 0, blocked: c.blocked || 0, review: c.review || 0,
    planned: c.planned || 0, cancelled: c.cancelled || 0, ready: summary.ready || 0, waiting: summary.waiting || 0};
}

export function bashRows(session) {
  return arr(session && session.bash).map((c, i) => ({
    index: typeof c.index === 'number' ? c.index : i,
    command: c.command || '',
    state: c.state === 'running' ? 'running' : 'done',
    time: c.time || null
  }));
}
