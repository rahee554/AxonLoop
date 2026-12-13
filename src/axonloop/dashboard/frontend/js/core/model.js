// Derived, read-only views over /api/state shared by every page.
import { toMs } from './format.js';

export const STATUS_LABEL = {
  ready: 'Ready', waiting: 'Waiting', planned: 'Planned', running: 'Running', review: 'In review',
  blocked: 'Blocked', done: 'Done', cancelled: 'Cancelled',
};
export const MODELS = ['haiku', 'sonnet', 'opus'];
export const OPEN = new Set(['planned', 'running', 'review', 'blocked']);

/** Blocker kinds, in the order the Blockers page groups them. Unknown kinds fall into 'other'. */
export const BLOCK_KINDS = ['owner-decision', 'credentials', 'external', 'capacity', 'dependency', 'other'];
export const KIND_LABEL = {
  'owner-decision': 'Owner decision', credentials: 'Credentials', external: 'External', capacity: 'Capacity', dependency: 'Dependency', other: 'Other',
};
/** Kinds only the owner can clear: these make up the "Needs you" list. */
export const NEEDS_YOU = new Set(['owner-decision', 'credentials', 'external']);
/** The task's current blocker is the last entry of task.blockers. */
export const latestBlocker = (t) => (t.blockers && t.blockers.length ? t.blockers[t.blockers.length - 1] : null);
export const blockKind = (t) => {
  const k = latestBlocker(t)?.kind;
  return k && KIND_LABEL[k] ? k : 'other';
};
/** When the task became blocked: the blocker's timestamp, else the task's last update. */
export const blockedSince = (t) => toMs(latestBlocker(t)?.at) ?? toMs(t.updated);
export const byPriority = (a, b) => (b.priority ?? 50) - (a.priority ?? 50) || a.id.localeCompare(b.id, undefined, { numeric: true });

/** 'ready' / 'waiting' for planned tasks, otherwise the stored status. */
export const viewStatus = (t) => (t.status === 'planned' ? (t.ready ? 'ready' : 'waiting') : t.status);

/** Runtime that owns a session: prefix before ':' (codex:, cursor:...) or claude. */
export const runtimeOf = (sessionId) => {
  const i = (sessionId || '').indexOf(':');
  return i > 0 ? sessionId.slice(0, i).toLowerCase() : 'claude';
};

function depths(byId) {
  const memo = new Map();
  const visit = (id, trail) => {
    if (memo.has(id)) return memo.get(id);
    if (trail.has(id)) return 0; // defensive: the store rejects cycles
    trail.add(id);
    const t = byId.get(id);
    let d = 0;
    for (const dep of t ? t.deps : []) if (byId.has(dep)) d = Math.max(d, visit(dep, trail) + 1);
    trail.delete(id);
    memo.set(id, d);
    return d;
  };
  for (const id of byId.keys()) visit(id, new Set());
  return memo;
}

export function derive(s) {
  const tasks = s.tasks || [];
  const byId = new Map(tasks.map((t) => [t.id, t]));
  const unblocks = new Map();
  for (const t of tasks) for (const dep of t.deps) {
    if (!unblocks.has(dep)) unblocks.set(dep, []);
    unblocks.get(dep).push(t.id);
  }
  const testsByTask = new Map();
  for (const test of Object.values(s.tests || {})) for (const id of test.tasks || []) {
    if (!testsByTask.has(id)) testsByTask.set(id, []);
    testsByTask.get(id).push(test);
  }
  const findings = Object.values(s.findings || {});
  const openFindings = findings.filter((f) => !['verified', 'dismissed'].includes(f.status));
  const phases = [...new Set(tasks.map((t) => t.phase || 'implementation'))];
  const critical = s.insights?.critical_path || [];
  const agents = s.live?.agents || [];
  const tests = Object.values(s.tests || {});
  const blocked = tasks.filter((t) => t.status === 'blocked');
  const questions = Object.values(s.questions || {});
  const openQuestions = questions.filter((q) => q.status === 'open').sort((a, b) => (toMs(a.asked_at) || 0) - (toMs(b.asked_at) || 0));
  const asked = new Set(openQuestions.flatMap((q) => q.tasks || []));
  return {
    blocked, questions, openQuestions,
    // Blocked tasks only the owner can clear and that no open question already covers.
    needsYou: blocked.filter((t) => NEEDS_YOU.has(blockKind(t)) && !asked.has(t.id)).sort(byPriority),
    readyTasks: tasks.filter((t) => t.status === 'planned' && t.ready).sort(byPriority),
    reviewTasks: tasks.filter((t) => t.status === 'review').sort(byPriority),
    byId, unblocks, testsByTask, phases, findings, openFindings, tests,
    depth: depths(byId),
    critical, criticalSet: new Set(critical),
    running: agents.filter((a) => a.display_status === 'running' || a.display_status === 'unconfirmed'),
    failingTests: tests.filter((t) => { const r = latestRun(t); return r && r.status !== 'pass'; }),
    openCount: tasks.filter((t) => OPEN.has(t.status)).length,
  };
}

export const latestRun = (test) => (test.runs && test.runs.length ? test.runs[test.runs.length - 1] : null);

export function filterTasks(tasks, f = {}) {
  const q = (f.q || '').trim().toLowerCase();
  return tasks.filter((t) => {
    if (f.phase && (t.phase || 'implementation') !== f.phase) return false;
    if (f.model && t.model !== f.model) return false;
    if (f.status && f.status !== t.status && f.status !== viewStatus(t)) return false;
    if (!q) return true;
    return [t.id, t.title, t.owner, t.phase, t.description, ...(t.files || [])]
      .some((v) => v && String(v).toLowerCase().includes(q));
  });
}

const TASK_VERBS = {
  claim: 'claimed', release: 'released', submit: 'submitted for review', review: 'reviewed', complete: 'completed',
  block: 'blocked', unblock: 'unblocked', recover: 'recovered', 'attach-dep': 'dependency attached',
  reopen: 'reopened', cancel: 'cancelled', priority: 'priority changed', 'fix-planned': 'fix task planned',
};
const AGENT_VERBS = {
  SessionStart: 'Session started', SessionEnd: 'Session ended', SubagentStart: 'Agent started',
  SubagentStop: 'Agent stopped', Heartbeat: 'Agent active',
};
export const NOISY_AGENT_KINDS = new Set(['Heartbeat', 'PreToolUse', 'PostToolUse']);

function describeTaskEvent(e) {
  const who = e.actor ? ` by ${e.actor}` : '';
  switch (e.action) {
    case 'import': return `Imported ${e.count ?? ''} tasks`.replace('  ', ' ');
    case 'onboard': return 'Project onboarded';
    case 'decision': return 'Decision recorded';
    case 'priority': return `Priority set${e.priority != null ? ` to ${e.priority}` : ''}`;
    case 'test-register': return `Test ${e.test} registered`;
    case 'test-run': return `Test ${e.test} ${e.status === 'pass' ? 'passed' : e.status}`;
    case 'finding-record': return `Finding ${e.finding} recorded`;
    case 'finding-triage': return `Finding ${e.finding} triaged (${e.verdict})`;
    case 'finding-verified': return `Finding ${e.finding} verified`;
    case 'commit': return `Commit ${(e.sha || '').slice(0, 8)}`;
    case 'backup-create': return 'Backup snapshot created';
    case 'settings-update': return 'Settings updated';
    case 'profile-update': return 'Project profile updated';
    default: return `${TASK_VERBS[e.action] ? TASK_VERBS[e.action][0].toUpperCase() + TASK_VERBS[e.action].slice(1) : e.action}${who}`;
  }
}

/** Unified, newest-first history of task-store events and runtime agent lifecycle. */
export function history(s) {
  const items = [];
  for (const e of s.events || []) {
    items.push({ at: toMs(e.at), source: 'task', action: e.action, task: e.task || null, text: describeTaskEvent(e), reason: e.reason || '' });
  }
  for (const e of s.live?.events || []) {
    const agent = e.agent_id ? ` ${e.agent_id}` : '';
    items.push({
      at: toMs(e.at), source: 'agent', action: e.kind, task: null, session: e.session_id, runtime: runtimeOf(e.session_id),
      text: `${AGENT_VERBS[e.kind] || e.kind}${e.kind.startsWith('Subagent') || e.kind === 'Heartbeat' ? agent : ''}${e.tool ? ` · ${e.tool}` : ''}`,
    });
  }
  return items.filter((x) => x.at != null).sort((a, b) => b.at - a.at);
}
