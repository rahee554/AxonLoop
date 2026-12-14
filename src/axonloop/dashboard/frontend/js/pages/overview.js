// Overview: progress, status metrics, plan health, live agents and recent activity.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { taskRef, runtimeChip } from '../components/badges.js';
import { pageHead, card, empty, ring, stat, meter, code, linkButton } from '../components/ui.js';
import { history, runtimeOf, STATUS_LABEL } from '../core/model.js';
import { ago, duration, plural } from '../core/format.js';
import { runStrip } from './action-center.js';

const SEGMENTS = ['done', 'review', 'running', 'blocked', 'ready', 'waiting'];
const UPDATE_DISMISS_KEY = 'axonloop-update-dismissed';
const UPDATE_CMD = 'python .axonloop/axonloop.py update apply';

function dismissedVersion() {
  try { return localStorage.getItem(UPDATE_DISMISS_KEY); } catch { return null; }
}

async function checkUpdate(ctx, btn) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try {
    const r = await ctx.post('/api/update/check', {});
    if (r?.available) ctx.toast(`AxonLoop ${r.latest} is available (you have ${r.current}).`, 'info');
    else if (r?.latest || r?.current) ctx.toast(`AxonLoop ${r.current || ''} is up to date.`.replace('  ', ' '), 'success');
    else ctx.toast(r?.note || 'Update check finished without a result.', 'info');
    ctx.refresh();
  } catch (err) {
    ctx.toast(`Update check failed: ${err.message}`, 'error');
  } finally {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
  }
}

/** Dismissible banner while a newer AxonLoop exists; dismissal is remembered per version. */
function updateBanner(s, ctx) {
  const u = s.update || {};
  if (!u.available || !u.latest || dismissedVersion() === u.latest) return null;
  const check = h('button', { type: 'button', class: 'btn sm', 'data-key': 'update-check' }, icon('refresh', { size: 14 }), 'Check now');
  check.addEventListener('click', () => checkUpdate(ctx, check));
  return h('section', { class: 'banner banner-update', 'aria-labelledby': 'update-title' },
    h('span', { class: 'banner-icon', 'aria-hidden': 'true' }, icon('bolt', { size: 18 })),
    h('div', { class: 'banner-body' },
      h('h3', { class: 'banner-title', id: 'update-title' }, `AxonLoop ${u.latest} is available`),
      h('p', { class: 'muted small' }, `This project runs ${u.current || s.version || 'an older version'}.${u.note ? ` ${u.note}` : ''} Update from the project root:`),
      code(UPDATE_CMD, { label: 'Copy update command' })),
    h('div', { class: 'banner-actions' }, check,
      h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': `Dismiss the ${u.latest} update notice`, title: 'Dismiss', onClick: () => {
        try { localStorage.setItem(UPDATE_DISMISS_KEY, u.latest); } catch { /* storage may be blocked */ }
        ctx.rerender();
        document.getElementById('content')?.focus({ preventScroll: true });
      } }, icon('x', { size: 15 }))));
}

function gettingStarted() {
  const step = (n, title, body) => h('li', { class: 'step' }, h('span', { class: 'step-n', 'aria-hidden': 'true' }, n),
    h('div', {}, h('h4', {}, title), body));
  return card('Get started', h('ol', { class: 'steps' },
    step(1, 'Open this folder in your AI coding agent', h('div', { class: 'stack-s' },
      h('p', { class: 'muted' }, 'Claude Code reads .claude/CLAUDE.md. Codex, Cursor, Copilot, Jules, Amp and Gemini read AGENTS.md. No extra setup is needed.'))),
    step(2, 'Ask it to onboard the project', h('div', { class: 'stack-s' },
      h('p', { class: 'muted' }, 'It inspects the code, asks only the questions it cannot infer, then plans tasks with dependencies.'),
      code('Run the project-onboard workflow', { label: 'Copy onboarding prompt' }),
      h('p', { class: 'muted small' }, 'In Claude Code you can also type the slash command:'), code('/project-onboard', { label: 'Copy slash command' }))),
    step(3, 'Watch the plan come alive here', h('p', { class: 'muted' },
      'This page updates live as agents claim, test, review and complete tasks. Check state any time with:')),
    h('li', { class: 'step step-code' }, code('python .axonloop/axonloop.py project status', { label: 'Copy status command' }))),
  { cls: 'span-2 getting-started', sub: 'This project has not been onboarded yet.' });
}

function progressCard(s, d) {
  const counts = { ...s.stats.counts, ready: s.stats.ready, waiting: s.stats.waiting };
  const total = SEGMENTS.reduce((n, k) => n + (counts[k] || 0), 0) || 1;
  const bar = h('div', { class: 'stackbar', role: 'img', 'aria-label': SEGMENTS.map((k) => `${counts[k] || 0} ${STATUS_LABEL[k]}`).join(', ') },
    SEGMENTS.filter((k) => counts[k]).map((k) => { const seg = h('span', { class: `seg-${k}`, title: `${STATUS_LABEL[k]}: ${counts[k]}` }); seg.style.flexGrow = counts[k]; return seg; }));
  const p = s.insights?.progress || { done: 0, total: 0, percent: 0 };
  return card('Progress', h('div', { class: 'progress-card' },
    ring(p.percent, { label: `${p.done} of ${p.total}` }),
    h('div', { class: 'progress-side' },
      h('div', { class: 'stats' },
        stat('Ready', s.stats.ready, { tone: 'ready', href: '#/board', hint: 'claimable now' }),
        stat('Running', counts.running, { tone: 'running', href: '#/board' }),
        stat('In review', counts.review, { tone: 'review', href: '#/board' }),
        stat('Blocked', counts.blocked, { tone: counts.blocked ? 'blocked' : '', href: '#/blockers' }),
        stat('Waiting', s.stats.waiting, { href: '#/board', hint: 'on dependencies' })),
      bar,
      h('ul', { class: 'legend' }, SEGMENTS.map((k) => h('li', {}, h('span', { class: `dot st-${k}`, 'aria-hidden': 'true' }), `${STATUS_LABEL[k]} ${counts[k] || 0}`))))),
  { cls: 'span-2', action: linkButton('Board', '#/board') });
}

function healthCard(s, ctx) {
  const ins = s.insights || {};
  const items = [];
  for (const w of ins.warnings || []) items.push(h('li', { class: 'health warn' }, icon('alert', { size: 16 }), h('span', {}, w)));
  for (const x of ins.stale || []) items.push(h('li', { class: 'health warn' }, icon('alert', { size: 16 }),
    h('span', {}, taskRef(x.id, ctx), ` ${x.status} for ${x.hours}h${x.owner ? ` · ${x.owner}` : ''}`)));
  for (const [a, b] of ins.duplicates || []) items.push(h('li', { class: 'health warn' }, icon('alert', { size: 16 }),
    h('span', {}, 'Possible duplicates: ', taskRef(a, ctx), ' and ', taskRef(b, ctx))));
  const backlog = meter(ins.review_backlog || 0, ins.review_limit || 10, { label: 'Review backlog', detail: `${ins.review_backlog || 0} of ${ins.review_limit || 10} allowed` });
  const necks = (ins.bottlenecks || []).filter((b) => b.unblocks > 0);
  return card('Plan health', h('div', { class: 'stack' },
    items.length ? h('ul', { class: 'health-list' }, items)
      : h('p', { class: 'health ok' }, icon('check', { size: 16 }), h('span', {}, 'No health warnings. Nothing stale, no duplicates.')),
    backlog,
    h('div', {}, h('h4', { class: 'mini-title' }, 'Bottlenecks'),
      necks.length ? h('ul', { class: 'neck-list' }, necks.map((b) => h('li', {}, taskRef(b.id, ctx, { title: true }),
        h('span', { class: 'muted small' }, `unblocks ${b.unblocks}`))))
        : h('p', { class: 'muted small' }, 'No unfinished task is holding others back.'))));
}

function criticalCard(s, ctx) {
  const path = s.insights?.critical_path || [];
  return card('Critical path', path.length
    ? h('ol', { class: 'chain' }, path.map((id, i) => h('li', {}, taskRef(id, ctx), i < path.length - 1 ? icon('arrow', { size: 14 }) : null)))
    : h('p', { class: 'muted small' }, 'No open dependency chain.'),
  { sub: path.length ? `${plural(path.length, 'task')} in the longest unfinished chain` : '', action: path.length ? linkButton('Graph', '#/timeline?view=deps') : null });
}

function agentsCard(s, d) {
  const running = d.running;
  const byRuntime = {};
  for (const a of running) byRuntime[runtimeOf(a.session_id)] = (byRuntime[runtimeOf(a.session_id)] || 0) + 1;
  return card('Live agents', running.length ? h('div', { class: 'stack-s' },
    h('div', { class: 'row gap-s wrap' }, Object.entries(byRuntime).map(([rt, n]) => h('span', { class: 'row gap-xs' }, runtimeChip(rt), h('span', { class: 'small muted' }, n)))),
    h('ul', { class: 'agent-mini' }, running.slice(0, 5).map((a) => h('li', {},
      h('span', { class: `live-dot ${a.display_status}`, 'aria-hidden': 'true' }),
      h('span', { class: 'agent-mini-type' }, a.type || 'agent'),
      h('span', { class: 'muted small' }, `${a.tool ? `${a.tool} · ` : ''}${duration(a.elapsed_seconds)}`)))))
    : empty('No agents running', 'Agents appear here as soon as a runtime reports them.', 'agents'),
  { action: linkButton('Agents', '#/agents'), sub: `${plural(running.length, 'agent')} active` });
}

function activityCard(s, ctx) {
  const items = history(s).filter((x) => x.source === 'task' || !['Heartbeat', 'PreToolUse', 'PostToolUse'].includes(x.action)).slice(0, 8);
  return card('Recent activity', items.length ? h('ul', { class: 'feed' }, items.map((x) => h('li', {},
    h('span', { class: `feed-dot src-${x.source}`, 'aria-hidden': 'true' }),
    h('span', { class: 'feed-text' }, x.task ? [taskRef(x.task, ctx), ' '] : null, x.text),
    h('time', { class: 'muted small' }, ago(x.at)))))
    : empty('No activity yet', 'Events appear as agents work.', 'history'),
  { action: linkButton('History', '#/history') });
}

function phasesCard(s, d) {
  const rows = d.phases.map((p) => {
    const ts = s.tasks.filter((t) => (t.phase || 'implementation') === p && t.status !== 'cancelled');
    return { p, done: ts.filter((t) => t.status === 'done').length, total: ts.length };
  }).filter((r) => r.total);
  return card('Phases', h('div', { class: 'stack-s' }, rows.map((r) => meter(r.done, r.total, { label: r.p, detail: `${r.done}/${r.total}` }))), { cls: 'phases' });
}

export default function overview(ctx) {
  const { state: s, d } = ctx;
  const project = s.stats.project;
  const hasTasks = s.tasks.length > 0;
  const head = pageHead('Overview', project.onboarded ? (project.scope || 'Project health at a glance') : 'Welcome to AxonLoop');
  if (!hasTasks) {
    return h('div', { class: 'page' }, head, runStrip(ctx), updateBanner(s, ctx), h('div', { class: 'grid' },
      project.onboarded ? card('No tasks yet', empty('The plan is empty', 'Ask your agent to plan the task DAG: "Run the project-run workflow".', 'tasks'), { cls: 'span-2' }) : gettingStarted(),
      agentsCard(s, d), activityCard(s, ctx)));
  }
  return h('div', { class: 'page' }, head, runStrip(ctx), updateBanner(s, ctx),
    h('div', { class: 'grid' }, progressCard(s, d), healthCard(s, ctx), criticalCard(s, ctx), agentsCard(s, d), phasesCard(s, d), activityCard(s, ctx)));
}
