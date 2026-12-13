// Pure selectors over server discovery data (discovered.projects / .agents / .processes). Nothing is inferred:
// missing values stay null and the UI shows an em dash with a tooltip.
import {arr} from './util.js';
import {cleanTitle} from './markdown.jsx';

export const projectName = it => (it.path ? String(it.path).split(/[\\/]/).filter(Boolean).pop() : it.folder);

// One discovered session, normalised. Server fields: id, cwd, firstPrompt, lastActivity, state, subagentCount, matchedProcess.
// Titles and prompts are cut to different lengths; compare without the ellipsis.
const sameText = (a, b) => { const x = a.replace(/…$/, ''), y = b.replace(/…$/, ''); return x.startsWith(y) || y.startsWith(x); };
export function normSession(s, i, it) {
  const subs = typeof s.subagentCount === 'number' ? s.subagentCount : Array.isArray(s.subagents) ? s.subagents.length : typeof s.subagents === 'number' ? s.subagents : null;
  // title = Claude's own session title (server field `title`); firstPrompt is secondary and shown only when it differs.
  // A server without the `title` field (older build) falls back to the cleaned first prompt; `title: null` means
  // Claude has not titled the session, shown as "Untitled session".
  const prompt = cleanTitle(s.firstPrompt || s.summary || '', 160);
  const title = 'title' in s ? cleanTitle(s.title || '', 120) : prompt;
  return {id: String(s.sessionId || s.id || i), state: s.state || s.status || 'unknown', subagents: subs, lastActivity: s.lastActivity || s.updatedAt || s.mtime || null,
    transcriptId: s.transcriptId || null, claudeTitle: 'claudeTitle' in s ? cleanTitle(s.claudeTitle || '', 120) : null, kind: s.kind || 'session', subagentList: Array.isArray(s.subagents) ? s.subagents.filter(x => x && typeof x === 'object') : [],
    title: title || 'Untitled session', untitled: !title, prompt, promptDiffers: !!prompt && !sameText(prompt, title), cwd: s.cwd || (it && it.path) || null, matchedProcess: s.matchedProcess === true,
    folder: it ? it.folder : null, project: it ? projectName(it) : '', projectPath: it ? it.path || null : null,
    bash: Array.isArray(s.bash) ? s.bash : []};
}

const stamp = x => Date.parse(x.lastActivity) || 0;
// Active first, then most recent activity.
export const bySessionActivity = (a, b) => ((b.state === 'active') - (a.state === 'active')) || stamp(b) - stamp(a);

let memoIn = null, memoOut = [];
export function allDiscoveredSessions(discovered) {
  const dp = discovered && discovered.projects;
  if (dp === memoIn) return memoOut;
  memoIn = dp;
  memoOut = arr(dp && dp.items).flatMap(it => arr(it.sessions).map((s, i) => normSession(s, i, it))).sort(bySessionActivity);
  return memoOut;
}

// Discovered sessions belonging to one workspace project. A transcript folder matches when its decoded path equals
// the project path, or its folder name equals Claude Code's encoding of that path (every non-alphanumeric -> '-');
// a session in another folder also matches when its recorded cwd is the project path (e.g. started from VS Code).
const normPath = p => String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
const encodeFolder = p => String(p || '').replace(/[^a-zA-Z0-9]/g, '-').toLowerCase();
// Memoised per discovered.projects reference (replaced only when the server reports a change) and project path.
const byProjects = new WeakMap();
export function sessionsForProject(discovered, project) {
  if (!project || !project.path) return [];
  const dp = discovered && discovered.projects;
  let cache = dp && byProjects.get(dp);
  if (dp && !cache) { cache = new Map(); byProjects.set(dp, cache); }
  if (cache && cache.has(project.path)) return cache.get(project.path);
  const want = normPath(project.path), enc = encodeFolder(project.path);
  const out = allDiscoveredSessions(discovered).filter(x => (x.projectPath && normPath(x.projectPath) === want) || (x.folder && x.folder.toLowerCase() === enc) || (x.cwd && normPath(x.cwd) === want));
  if (cache) cache.set(project.path, out);
  return out;
}

// Running subagents reported by discovery (transcript-based). Returns null when the server provides no agents field.
export function discoveredAgents(discovered) {
  const ag = discovered && discovered.agents;
  if (!ag || ag.status === 'unavailable') return null;
  return arr(ag.items).filter(a => !a.state || a.state === 'active' || a.state === 'running');
}

// Transcript tab metadata for a normalised discovered session.
export const sessionTabMeta = x => ({id: x.transcriptId, kind: 'session', title: x.title, project: x.project, projectPath: x.projectPath});

// Subagents reported by discovery (discovered.agents.items), normalised, each with its parent session's title.
export function subagentsOf(discovered, sessionId) {
  const ag = discovered && discovered.agents;
  return arr(ag && ag.items).filter(a => !sessionId || a.sessionId === sessionId).map(a => normAgent(a, discovered));
}
export function normAgent(a, discovered) {
  const parent = allDiscoveredSessions(discovered).find(x => x.id === a.sessionId);
  const type = cleanTitle(a.agentType || '', 40), desc = cleanTitle(a.title || a.description || a.name || '', 80);
  // The description names the agent; the type ("general-purpose", "Explore") goes in the tooltip, not the label.
  const name = desc || type;
  return {transcriptId: a.transcriptId || null, kind: a.kind || 'subagent', agentId: a.agentId || null, sessionId: a.sessionId || null, state: a.state || 'unknown',
    parentAgentId: a.parentAgentId || null, spawnDepth: a.spawnDepth || null, model: a.model || null, agentType: type || null,
    lastActivity: a.lastActivity || null, title: name || 'Agent ' + String(a.agentId || '').slice(0, 8), parentTitle: parent ? parent.title : 'Session ' + String(a.sessionId || '').slice(0, 8),
    project: parent ? parent.project : '', projectPath: parent ? parent.projectPath : (a.project || null), folder: a.folder || (parent && parent.folder) || null};
}
export const agentTabMeta = a => ({id: a.transcriptId, kind: 'subagent', title: a.title, parentTitle: a.parentTitle, project: a.project, projectPath: a.projectPath});

// Every subagent of a discovered session (server field session.subagents: [{agentId, transcriptId, kind, lastActivity}],
// newest first, capped at 100), with state: 'active' when discovery lists it in discovered.agents, otherwise 'idle'.
const SUB_CAP = 100;
export function allSubagentsOf(discovered, session) {
  if (!session) return [];
  const ag = discovered && discovered.agents;
  const activeItems = arr(ag && ag.items).filter(a => a.sessionId === session.id), active = new Set(activeItems.map(a => a.agentId));
  const modelOf = id => { const a = activeItems.find(x => x.agentId === id); return a ? a.model || null : null; };
  return [...(session.subagentList || [])]
    .sort((a, b) => (Date.parse(b.lastActivity) || 0) - (Date.parse(a.lastActivity) || 0))
    .slice(0, SUB_CAP)
    .map(a => {
      const name = cleanTitle(a.title || a.description || a.name || '', 80);
      return {transcriptId: a.transcriptId || null, kind: 'subagent', agentId: a.agentId || null, sessionId: session.id, state: active.has(a.agentId) ? 'active' : 'idle', model: a.model || modelOf(a.agentId),
        lastActivity: a.lastActivity || null, title: name || 'Agent ' + String(a.agentId || '').slice(0, 8), parentTitle: session.title,
        project: session.project, projectPath: session.projectPath, folder: session.folder};
    });
}
