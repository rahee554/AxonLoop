// Overview action center: is work happening, why not, and what the owner can do about it.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { taskRef, taskStatus } from '../components/badges.js';
import { code } from '../components/ui.js';
import {
  act,
  startButton, startTaskButton, stopButton, runtimePicker, runtimeLabel, missingGrants, startBlockReason, resolveButton, recordDecision,
  installedRuntimes, AUTONOMY_STEPS, runtimeBlockReason, chosenRuntime,
} from '../components/actions.js';
import { KIND_LABEL, blockKind, latestBlocker, blockedSince } from '../core/model.js';
import { ago, plural, duration, toMs } from '../core/format.js';

const NEEDS_MAX = 6;
const NEXT_MAX = 5;

function statusLine(s, d) {
  const r = s.runner || {};
  const mode = s.policy?.mode || 'standard';
  const missing = missingGrants(s);
  const waitingOnYou = d.openQuestions.length + d.needsYou.length;
  const work = `${plural(d.readyTasks.length, 'task')} ready, ${d.reviewTasks.length} waiting for review, ${waitingOnYou} waiting on you.`;
  const modeText = mode !== 'autonomous' ? `The project is in ${mode} mode.`
    : missing.length ? `Autonomous mode is on, but these grants are missing: ${missing.join(', ')}.` : 'Autonomous mode is on with all grants.';
  if (r.running) {
    // The runner's own record is the source of truth: hooks may report no agents (e.g. a stalled session).
    const focus = Array.isArray(r.focus) ? r.focus.join(', ') : r.focus;
    const since = toMs(r.cycle_started);
    const lines = [[focus ? `Focused on ${focus}.` : 'No focus: works on whatever is ready or in review.',
      since ? `This cycle has run for ${duration((Date.now() - since) / 1000)}.` : ''].filter(Boolean).join(' '), work];
    if (!d.running.length) lines.push('No agent activity reported by hooks yet. If the log stays quiet, check the log below for a stalled prompt.');
    return {
      state: 'running',
      headline: `Running: cycle ${r.cycles || 1} on ${runtimeLabel(r.runtime)}${r.state && !['running', 'starting'].includes(r.state) ? ` (${r.state})` : r.state === 'starting' ? ' (starting)' : ''}`,
      detail: lines,
    };
  }
  const lines = [`${modeText} ${work}`];
  if (r.state && r.state !== 'starting') {
    const label = { paused: 'paused', finished: 'finished', stopped: 'was stopped' }[r.state] || r.state;
    lines.push(`Last run ${label}${r.reason ? `: ${r.reason}` : ''}${r.last_exit != null && r.last_exit !== '' ? ` (exit ${r.last_exit})` : ''}.`);
  }
  const why = startBlockReason(s);
  if (why && why === runtimeBlockReason(s, chosenRuntime(s))) lines.push(`Start is disabled for ${runtimeLabel(chosenRuntime(s))}; see the warning below.`);
  else if (why) lines.push(why);
  else if (!d.readyTasks.length && !d.reviewTasks.length) lines.push(waitingOnYou ? 'No work can start until the items waiting on you are cleared.' : 'There is no ready or reviewable work right now.');
  else if (!d.readyTasks.length) lines.push('No task is ready to build; a run would work through the review backlog.');
  return { state: mode === 'autonomous' ? 'idle' : 'locked', headline: 'Nothing is running.', detail: lines };
}

function logPanel(s, ui) {
  const r = s.runner || {};
  const lines = r.log_tail || [];
  if (!r.running && !lines.length) return null;
  const open = ui.logOpen ?? !!r.running;
  const list = h('ol', { class: 'log-list', role: 'log', 'aria-live': 'off', tabindex: 0, 'aria-label': 'Runner log' },
    lines.length ? lines.map((l) => h('li', {}, l)) : h('li', { class: 'muted' }, 'Waiting for output…'));
  list.addEventListener('scroll', () => {
    ui.logStick = list.scrollTop + list.clientHeight >= list.scrollHeight - 8;
    ui.logScroll = list.scrollTop;
  });
  requestAnimationFrame(() => { list.scrollTop = ui.logStick === false ? (ui.logScroll || 0) : list.scrollHeight; });
  const det = h('details', { class: 'log-panel', open },
    h('summary', {}, icon('terminal', { size: 15 }), r.running ? 'Live log' : 'Last run log', h('span', { class: 'count' }, lines.length),
      r.log ? h('span', { class: 'muted small mono ellipsis log-path', title: r.log }, r.log.split(/[\\/]/).pop()) : null),
    list);
  det.addEventListener('toggle', () => { ui.logOpen = det.open; });
  return det;
}

function trustNotice(s) {
  const r = s.runner || {};
  if (r.trusted !== false) return null;
  const codex = !!r.clis?.codex;
  return h('div', { class: 'ac-warn', role: 'note' }, icon('alert', { size: 17 }),
    h('div', { class: 'stack-xs' },
      h('strong', {}, 'Claude Code does not trust this folder yet'),
      h('p', {}, r.trust_note || 'An unattended Claude session would stall on the folder trust prompt.'),
      h('p', { class: 'muted small' }, `Open the folder in Claude Code once and accept the trust prompt, then reload.${codex ? ' Codex runs are still allowed.' : ''}`)));
}

function modeNotice(s, ctx) {
  const mode = s.policy?.mode || 'standard';
  const set = (m) => act(ctx, 'mode-' + m, '/api/mode', { mode: m },
    (r) => `Mode ${r.mode} applied to .claude/settings.json (${r.default_mode || 'default'}). Start a new Claude Code session for it to take effect.`);
  return h('div', { class: 'ac-mode' },
    h('p', {}, h('strong', {}, 'Mode: '), mode === 'autonomous'
      ? 'autonomous, all permissions granted, no prompts. Written to .claude/settings.json.'
      : mode === 'dev' ? 'dev (isolated machine). Switch with the CLI: configure --mode dev --isolated.'
        : 'standard. Agents ask before risky actions, so unattended runs stall.'),
    h('div', { class: 'row gap-s wrap' },
      mode !== 'autonomous' ? h('button', { type: 'button', class: 'btn btn-primary', 'data-key': 'mode-autonomous', onClick: () => set('autonomous') }, 'Switch to autonomous (full permissions)') : null,
      mode !== 'standard' ? h('button', { type: 'button', class: 'btn', 'data-key': 'mode-standard', onClick: () => set('standard') }, 'Switch to standard') : null));
}

function questionRow(q, ctx) {
  const rec = Number.isInteger(q.recommended) ? q.options?.[q.recommended] : null;
  return h('li', { class: 'need need-question' },
    h('div', { class: 'need-main' },
      h('div', { class: 'row gap-s wrap' }, h('span', { class: 'chip kind-question' }, 'Question'), h('span', { class: 'mono muted small' }, q.id),
        q.asked_at ? h('span', { class: 'muted small' }, `asked ${ago(q.asked_at)}`) : null),
      h('p', { class: 'need-title' }, q.question),
      rec ? h('p', { class: 'need-reason' }, h('span', { class: 'muted' }, 'Recommended: '), rec) : null,
      (q.tasks || []).length ? h('div', { class: 'row gap-xs wrap' }, q.tasks.slice(0, 4).map((id) => taskRef(id, ctx)), q.tasks.length > 4 ? h('span', { class: 'muted small' }, `+${q.tasks.length - 4}`) : null) : null),
    h('a', { class: 'btn sm', href: `#/decisions?q=${encodeURIComponent(q.id)}`, 'data-key': `answer-${q.id}` }, 'Answer'));
}

function blockedRow(t, ctx) {
  const b = latestBlocker(t);
  const since = blockedSince(t);
  return h('li', { class: 'need' },
    h('div', { class: 'need-main' },
      h('div', { class: 'row gap-s wrap' }, taskRef(t.id, ctx), h('span', { class: `chip kind-${blockKind(t)}` }, KIND_LABEL[blockKind(t)]),
        since ? h('span', { class: 'muted small' }, `blocked ${ago(since).replace(' ago', '')}`) : null),
      h('p', { class: 'need-title' }, t.title),
      b?.reason ? h('p', { class: 'need-reason' }, b.reason) : null),
    resolveButton(t, ctx));
}

function needsYou(s, d, ctx) {
  const total = d.openQuestions.length + d.needsYou.length;
  const rows = [...d.openQuestions.map((q) => questionRow(q, ctx)), ...d.needsYou.map((t) => blockedRow(t, ctx))].slice(0, NEEDS_MAX);
  return h('section', { class: 'ac-panel', 'aria-labelledby': 'ac-needs' },
    h('div', { class: 'ac-panel-head' }, h('h3', { id: 'ac-needs' }, 'Needs you'), h('span', { class: ['count', total && 'count-danger'] }, total)),
    total ? h('ul', { class: 'needs' }, rows)
      : h('p', { class: 'ac-empty' }, icon('check', { size: 15 }), 'Nothing is waiting on you.'),
    total > NEEDS_MAX ? h('a', { class: 'btn btn-ghost sm', href: d.openQuestions.length > NEEDS_MAX ? '#/decisions' : '#/blockers' }, `See all ${total}`, icon('arrow', { size: 14 })) : null);
}

/** Startable now: planned tasks whose dependencies are done, each with its own Start, plus Start next. */
function startableNow(s, d, ctx) {
  const list = s.startable || [];
  const first = list.find((t) => t.startable);
  const row = (t) => h('li', { class: 'next' },
    h('div', { class: 'need-main' },
      h('div', { class: 'row gap-s wrap' }, taskRef(t.id, ctx), h('span', { class: 'kcard-prio', title: 'Priority' }, `P${t.priority}`), h('span', { class: `chip model-${t.model}` }, t.model),
        t.risk !== 'normal' ? h('span', { class: 'chip risk-high' }, t.risk) : null, d.criticalSet.has(t.id) ? h('span', { class: 'kcard-crit', title: 'On the critical path' }, icon('flame', { size: 13 })) : null),
      h('p', { class: 'need-title' }, t.title),
      t.why.length ? h('p', { class: 'need-reason' }, t.why.join('. ')) : null),
    startTaskButton(s, ctx, t.id, { extra: t.startable ? '' : t.why.join('. ') }));
  return h('section', { class: 'ac-panel', 'aria-labelledby': 'ac-startable' },
    h('div', { class: 'ac-panel-head' }, h('h3', { id: 'ac-startable' }, 'Startable now'), h('span', { class: ['count'] }, list.length),
      h('span', { class: 'spacer' }),
      first ? startTaskButton(s, ctx, first.id, { label: 'Start next', cls: 'btn btn-primary sm', dataKey: 'start-next' }) : null),
    list.length ? h('ul', { class: 'needs' }, list.slice(0, 8).map(row))
      : h('p', { class: 'ac-empty' }, icon('info', { size: 15 }), 'No task is ready: every planned task waits on a dependency, or nothing is planned.'),
    list.length > 8 ? h('a', { class: 'btn btn-ghost sm', href: '#/tasks' }, `See all ${list.length}`, icon('arrow', { size: 14 })) : null,
    d.reviewTasks.length ? h('div', { class: 'row' }, startButton(s, ctx, { focus: d.reviewTasks.slice(0, NEXT_MAX).map((t) => t.id), label: `Review ${Math.min(NEXT_MAX, d.reviewTasks.length)} waiting`, cls: 'btn btn-ghost sm', dataKey: 'start-review-batch' })) : null);
}

function nextUp(s, d, ctx) {
  const ready = d.readyTasks.slice(0, NEXT_MAX);
  const review = ready.length ? [] : d.reviewTasks.slice(0, NEXT_MAX);
  const items = ready.length ? ready : review;
  const verb = ready.length ? 'Start working' : 'Start reviewing';
  const head = (s.insights?.critical_path || []).map((id) => d.byId.get(id)).find((t) => t && t.status !== 'done' && t.status !== 'cancelled');
  const row = (t) => h('li', { class: 'next' },
    h('div', { class: 'need-main' },
      h('div', { class: 'row gap-s wrap' }, taskRef(t.id, ctx), h('span', { class: 'kcard-prio', title: 'Priority' }, `P${t.priority ?? 50}`), d.criticalSet.has(t.id) ? h('span', { class: 'kcard-crit', title: 'On the critical path' }, icon('flame', { size: 13 })) : null),
      h('p', { class: 'need-title' }, t.title)),
    startButton(s, ctx, { focus: [t.id], label: verb, cls: 'btn sm', dataKey: `start-${t.id}` }));
  return h('section', { class: 'ac-panel', 'aria-labelledby': 'ac-next' },
    h('div', { class: 'ac-panel-head' }, h('h3', { id: 'ac-next' }, 'Next up'),
      h('span', { class: 'muted small' }, ready.length ? `${d.readyTasks.length} ready` : review.length ? `nothing ready · ${d.reviewTasks.length} in review` : '')),
    items.length ? h('ul', { class: 'needs' }, items.map(row))
      : h('p', { class: 'ac-empty' }, icon('info', { size: 15 }), 'No ready or reviewable tasks. Clear what is waiting on you, or plan more work.'),
    review.length > 1 ? h('div', { class: 'row' }, startButton(s, ctx, { focus: review.map((t) => t.id), label: `Review these ${review.length}`, cls: 'btn btn-ghost sm', dataKey: 'start-review-batch' })) : null,
    head ? h('p', { class: 'ac-crit small' }, icon('flame', { size: 14 }), h('span', {}, 'Critical path starts at '), taskRef(head.id, ctx, { title: true }), taskStatus(head)) : null);
}

export function actionCenter(ctx) {
  const { state: s, d } = ctx;
  const ui = (ctx.ui.ac ||= {});
  const r = s.runner || {};
  const st = statusLine(s, d);
  const controls = r.running ? [stopButton(s, ctx)]
    : [runtimePicker(s, ctx), startButton(s, ctx, { dataKey: 'runner-start' })];
  const clis = installedRuntimes(s).map((x) => x.label).join(' and ');
  return h('section', { class: ['card', 'action-center', `ac-${st.state}`], 'aria-labelledby': 'ac-title' },
    h('div', { class: 'ac-status' },
      h('span', { class: 'ac-dot', 'aria-hidden': 'true' }),
      h('div', { class: 'ac-text' },
        h('h2', { id: 'ac-title', class: 'ac-headline' }, st.headline),
        [].concat(st.detail).map((line) => h('p', { class: 'ac-detail' }, line))),
      h('div', { class: 'ac-controls' }, controls,
        !r.running && clis ? h('span', { class: 'muted small ac-clis' }, `Installed: ${clis}`) : null)),
    trustNotice(s),
    modeNotice(s, ctx),
    logPanel(s, ui),
    h('div', { class: 'ac-grid' }, needsYou(s, d, ctx), s.startable ? startableNow(s, d, ctx) : nextUp(s, d, ctx)),
    h('div', { class: 'ac-quick' },
      h('button', { type: 'button', class: 'btn sm', 'data-key': 'quick-decision', onClick: () => recordDecision(ctx) }, icon('note', { size: 15 }), 'Record a decision'),
      h('a', { class: 'btn sm', href: '#/blockers' }, icon('blockers', { size: 15 }), 'Open blockers', d.blocked.length ? h('span', { class: 'count' }, d.blocked.length) : null),
      h('a', { class: 'btn sm', href: '#/decisions' }, icon('user', { size: 15 }), 'Owner decisions', d.openQuestions.length ? h('span', { class: 'count count-danger' }, d.openQuestions.length) : null)));
}

/** One-line run status for Overview: state, one Start or Stop button, links to Autonomous and Owner decisions. */
export function runStrip(ctx) {
  const { state: s, d } = ctx;
  const r = s.runner || {};
  const you = d.openQuestions.length + d.needsYou.length;
  let text;
  if (r.running) {
    const since = toMs(r.cycle_started) || toMs(r.started);
    text = ['Running', `cycle ${r.cycles || 1}`, runtimeLabel(r.runtime), since ? duration((Date.now() - since) / 1000) : null].filter(Boolean).join(' · ');
  } else {
    text = ['Idle', `${d.readyTasks.length} ready`, `${d.reviewTasks.length} in review`, `${you} need you`].join(' · ');
  }
  return h('section', { class: ['run-strip', r.running && 'is-running'], 'aria-label': 'Run status' },
    h('span', { class: 'ac-dot', 'aria-hidden': 'true' }),
    h('span', { class: 'run-strip-text' }, text),
    h('span', { class: 'spacer' }),
    r.running ? stopButton(s, ctx, { cls: 'btn btn-danger sm', dataKey: 'strip-stop' }) : startButton(s, ctx, { cls: 'btn sm', dataKey: 'strip-start' }),
    h('a', { class: 'btn btn-ghost sm', href: '#/autonomous' }, 'Autonomous'),
    h('a', { class: 'btn btn-ghost sm', href: '#/decisions' }, 'Owner decisions', d.openQuestions.length ? h('span', { class: 'count count-danger' }, d.openQuestions.length) : null));
}
