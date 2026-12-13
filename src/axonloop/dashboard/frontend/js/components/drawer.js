// Task detail drawer (native <dialog>: focus trap, Esc to close, inert background).
import { h } from '../core/dom.js';
import { icon } from './icons.js';
import { taskStatus, statusBadge, modelChip, riskChip, severityChip, pill } from './badges.js';
import { dl, jsonDetails, empty } from './ui.js';
import { dateTime, isoTitle, ago, duration } from '../core/format.js';
import { latestRun, viewStatus, latestBlocker, blockKind, KIND_LABEL } from '../core/model.js';
import { startButton, resolveButton, startBlockReason, openQuestionsFor } from './actions.js';

const dialog = () => document.getElementById('drawer');
let currentId = null;

export function initDrawer(onClose) {
  const d = dialog();
  d.addEventListener('close', () => { currentId = null; onClose(); });
  d.addEventListener('click', (e) => { if (e.target === d) d.close(); }); // backdrop click
}

export function syncDrawer(ctx) {
  const d = dialog();
  const id = ctx.route.task;
  if (!id) { if (d.open) d.close(); return; }
  const scroll = d.querySelector('.drawer-body')?.scrollTop || 0;
  const same = id === currentId;
  currentId = id;
  d.replaceChildren(render(id, ctx));
  if (!d.open) d.showModal();
  const body = d.querySelector('.drawer-body');
  if (same && body) body.scrollTop = scroll;
  if (!same) d.querySelector('.drawer-close')?.focus();
}

function section(title, content, count) {
  return h('section', { class: 'd-section' },
    h('h3', { class: 'd-title' }, title, count != null ? h('span', { class: 'count' }, count) : null), content);
}

function taskList(ids, ctx, none) {
  if (!ids.length) return h('p', { class: 'muted small' }, none);
  return h('ul', { class: 'rel-list' }, ids.map((id) => {
    const t = ctx.d.byId.get(id);
    return h('li', {}, h('button', { type: 'button', class: 'rel', onClick: () => ctx.openTask(id) },
      t ? taskStatus(t) : statusBadge('cancelled'), h('span', { class: 'mono' }, id),
      h('span', { class: 'rel-title' }, t ? t.title : 'Unknown task'), icon('arrow', { size: 14 })));
  }));
}

function priorityEditor(t, ctx) {
  const ui = (ctx.ui.drafts ||= {});
  const input = h('input', {
    type: 'number', class: 'input input-sm', min: 0, max: 100, step: 1, value: String(ui[t.id] ?? t.priority ?? 50),
    'aria-label': 'Priority, 0 to 100', 'data-key': `prio-${t.id}`, id: 'prio-input',
  });
  const save = h('button', { type: 'submit', class: 'btn btn-primary sm' }, 'Save');
  input.addEventListener('input', () => { ui[t.id] = input.value; input.removeAttribute('aria-invalid'); });
  const form = h('form', { class: 'prio', novalidate: true, onSubmit: async (e) => {
    e.preventDefault();
    const value = Number(input.value);
    if (!Number.isInteger(value) || value < 0 || value > 100) {
      input.setAttribute('aria-invalid', 'true'); ctx.toast('Priority must be a whole number from 0 to 100', 'error'); return;
    }
    save.disabled = true;
    try {
      await ctx.post('/api/priority', { id: t.id, priority: value });
      delete ui[t.id];
      ctx.toast(`${t.id} priority set to ${value}`, 'success');
      input.blur();
      ctx.refresh();
    } catch (err) { ctx.toast(err.message, 'error'); } finally { save.disabled = false; }
  } }, input, save);
  return form;
}

/** Owner actions for this task: start a run focused on it, or resolve its blocker. */
function drawerActions(t, ctx) {
  if (t.status === 'planned') {
    const why = startBlockReason(ctx.state);
    return h('div', { class: 'd-actions' },
      startButton(ctx.state, ctx, { focus: [t.id], label: 'Start working on this', dataKey: `drawer-start-${t.id}` }),
      h('p', { class: 'muted small' }, why || (t.ready ? 'Starts an unattended run that picks this task first.' : 'Not ready yet: the run starts with its open dependencies.')));
  }
  if (t.status === 'blocked') {
    const b = latestBlocker(t);
    const qs = openQuestionsFor(t.id, ctx.state);
    return h('div', { class: 'd-actions d-actions-blocked' },
      h('div', { class: 'stack-xs' }, h('span', { class: `chip kind-${blockKind(t)}` }, KIND_LABEL[blockKind(t)]), b?.reason ? h('p', { class: 'small' }, b.reason) : null),
      h('div', { class: 'row gap-s wrap' },
        qs.length ? h('a', { class: 'btn btn-primary', href: `#/decisions?q=${encodeURIComponent(qs[0].id)}` }, 'Answer question') : null,
        resolveButton(t, ctx, { cls: qs.length ? 'btn' : 'btn btn-primary', label: 'Resolve blocker' })));
  }
  return null;
}

function render(id, ctx) {
  const close = h('button', { type: 'button', class: 'icon-btn drawer-close', 'aria-label': 'Close task details', onClick: () => dialog().close() }, icon('x'));
  const t = ctx.d.byId.get(id);
  if (!t) {
    return h('div', { class: 'drawer-inner' }, h('header', { class: 'drawer-head' }, h('h2', { id: 'drawer-title' }, id), close),
      h('div', { class: 'drawer-body' }, empty('Task not found', 'It may have been removed from the plan.')));
  }
  const tests = ctx.d.testsByTask.get(id) || [];
  const findings = ctx.d.findings.filter((f) => (f.tasks || []).includes(id) || f.fix_task === id);
  const unblocks = ctx.d.unblocks.get(id) || [];
  const critical = ctx.d.criticalSet.has(id);
  return h('div', { class: 'drawer-inner' },
    h('header', { class: 'drawer-head' },
      h('div', { class: 'drawer-headline' },
        h('div', { class: 'row gap-s wrap' }, h('span', { class: 'mono muted' }, t.id), taskStatus(t), modelChip(t.model), riskChip(t.risk),
          critical ? pill('Critical path', 'accent') : null),
        h('h2', { id: 'drawer-title', class: 'drawer-title' }, t.title)),
      close),
    h('div', { class: 'drawer-body' },
      drawerActions(t, ctx),
      t.description && t.description !== `${t.title}.` ? h('p', { class: 'lead' }, t.description) : null,
      t.why ? h('p', { class: 'muted' }, h('strong', {}, 'Why: '), t.why) : null,
      h('div', { class: 'd-grid' },
        dl([
          ['Status', taskStatus(t)], ['Phase', t.phase || 'implementation'], ['Model', modelChip(t.model)],
          ['Risk', t.risk || 'normal'], ['Owner', t.owner || 'Unassigned'], ['Priority', priorityEditor(t, ctx)],
        ]),
        dl([
          ['Created', h('span', { title: isoTitle(t.created) }, dateTime(t.created))],
          ['Started', h('span', { title: isoTitle(t.started_at) }, dateTime(t.started_at))],
          ['Submitted', h('span', { title: isoTitle(t.submitted_at) }, dateTime(t.submitted_at))],
          ['Finished', h('span', { title: isoTitle(t.finished_at) }, dateTime(t.finished_at))],
          ['Updated', ago(t.updated)],
        ])),
      t.finding ? h('p', { class: 'note' }, icon('alert', { size: 16 }), `Fix task for finding ${t.finding}`) : null,
      section('Acceptance criteria', h('ul', { class: 'checklist' }, t.acceptance.map((a) => h('li', { class: t.status === 'done' ? 'met' : '' },
        icon(t.status === 'done' ? 'check' : 'info', { size: 15 }), h('span', {}, a)))), t.acceptance.length),
      section('Depends on', taskList(t.deps, ctx, 'No dependencies: can start any time.'), t.deps.length),
      section('Unblocks', taskList(unblocks, ctx, 'Nothing depends on this task.'), unblocks.length),
      section('Owned files', h('ul', { class: 'files' }, t.files.map((f) => h('li', {}, icon('file', { size: 14 }), h('code', {}, f)))), t.files.length),
      section('Tests', tests.length ? h('ul', { class: 'plain-list' }, tests.map((x) => {
        const run = latestRun(x);
        return h('li', { class: 'row gap-s' }, h('span', { class: 'mono' }, x.id),
          run ? h('span', { class: `chip test-${run.status}` }, run.status) : h('span', { class: 'chip' }, 'never run'),
          run ? h('span', { class: 'muted small' }, `${duration(run.seconds)} · ${ago(run.at)}`) : null, x.required ? null : pill('optional'));
      })) : h('p', { class: 'muted small' }, 'No registered tests cover this task yet.'), tests.length),
      findings.length ? section('Findings', h('ul', { class: 'plain-list' }, findings.map((f) => h('li', { class: 'row gap-s wrap' },
        severityChip(f.severity), h('span', {}, f.title), pill(f.status)))), findings.length) : null,
      section('Evidence', t.evidence.length ? h('ol', { class: 'timeline-list' }, t.evidence.map((e) => h('li', {},
        h('span', { class: 'muted small', title: isoTitle(e.at) }, dateTime(e.at)), h('p', {}, e.text)))) : h('p', { class: 'muted small' }, 'No evidence submitted yet.'), t.evidence.length),
      section('Reviews', t.reviews.length ? h('ol', { class: 'timeline-list' }, t.reviews.map((r) => h('li', {},
        h('div', { class: 'row gap-s' }, h('strong', {}, r.reviewer), h('span', { class: `chip verdict-${r.verdict}` }, r.verdict),
          h('span', { class: 'muted small' }, dateTime(r.at))), h('p', {}, r.evidence)))) : h('p', { class: 'muted small' },
        viewStatus(t) === 'review' ? 'Waiting for an independent reviewer.' : 'No reviews recorded.'), t.reviews.length),
      t.blockers.length ? section('Blockers', h('ol', { class: 'timeline-list' }, t.blockers.map((b) => h('li', {},
        h('div', { class: 'row gap-s' }, h('span', { class: `chip ${b.resolved ? 'verdict-pass' : 'verdict-fail'}` }, b.resolved ? 'resolved' : 'open'),
          h('span', { class: 'muted small' }, dateTime(b.at))), h('p', {}, b.reason), b.resolution ? h('p', { class: 'muted small' }, `Resolution: ${b.resolution}`) : null))), t.blockers.length) : null,
      h('p', { class: 'note subtle' }, icon('lock', { size: 15 }), 'Status changes go through the agent CLI with evidence. Here you can set priority, start a run on a planned task or resolve a blocker.'),
      jsonDetails('Raw task JSON', t)));
}
