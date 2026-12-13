// Owner decisions: open questions to answer, a form to record a decision, and the searchable decision log.
import { h, nextId } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { taskRef, taskStatus, pill } from '../components/badges.js';
import { pageHead, card, empty, searchInput, segmented, select } from '../components/ui.js';
import { actionButton, act, postDecision, taskIdsError, isBusy } from '../components/actions.js';
import { ago, dateTime, isoTitle, toMs, plural } from '../core/format.js';
import { decisionsAutopilot } from '../components/autopilot.js';

const LOG_PAGE = 60;

function linkedTasks(ids, ctx) {
  if (!ids?.length) return null;
  return h('ul', { class: 'rel-list' }, ids.map((id) => {
    const t = ctx.d.byId.get(id);
    return h('li', {}, h('button', { type: 'button', class: 'rel', onClick: () => ctx.openTask(id) },
      t ? taskStatus(t) : null, h('span', { class: 'mono' }, id), h('span', { class: 'rel-title' }, t ? t.title : 'Not in this plan'), icon('arrow', { size: 14 })));
  }));
}

const OTHER = 'other';
const LETTERS = 'ABCD';

/** One open question: context first, then the options as large cards, a final "Other" card, and Answer. */
function questionCard(q, ctx, ui) {
  const opts = q.options || [];
  const rec = Number.isInteger(q.recommended) && q.recommended < opts.length ? q.recommended : null;
  const draft = (ui.answers ||= {})[q.id] ||= { choice: opts.length ? (rec ?? 0) : OTHER, text: '' };
  const key = `answer-${q.id}`;
  const err = h('p', { class: 'field-error', id: `${q.id}-err`, 'aria-live': 'polite' });
  const otherId = nextId('other');
  const other = h('textarea', {
    id: otherId, class: 'input textarea', rows: 3, maxlength: 2000, 'data-key': `other-${q.id}`, required: true, 'aria-required': 'true',
    placeholder: 'Your answer, in your own words', 'aria-describedby': `${q.id}-err`,
  });
  other.value = draft.text;
  other.addEventListener('input', () => { draft.text = other.value; err.textContent = ''; other.removeAttribute('aria-invalid'); });
  const otherField = h('div', { class: 'field q-other-field', hidden: draft.choice !== OTHER },
    h('label', { for: otherId }, 'Your answer', h('span', { class: 'req', 'aria-hidden': 'true' }, ' *')), other,
    h('p', { class: 'field-help' }, 'At least 2 characters. Recorded as the decision for the linked tasks.'));
  const choices = [...opts.map((o, i) => ({ value: i, title: o, letter: LETTERS[i] || String(i + 1) })),
    { value: OTHER, title: 'Other', sub: 'None of these fits; write your own answer.', letter: '…' }];
  const cards = h('fieldset', { class: 'q-options' },
    h('legend', { class: 'sr-only' }, `Answer options for: ${q.question}`),
    choices.map((o) => {
      const input = h('input', { type: 'radio', class: 'q-radio', name: `q-${q.id}`, value: String(o.value), checked: draft.choice === o.value, 'data-key': `opt-${q.id}-${o.value}` });
      input.addEventListener('change', () => {
        if (!input.checked) return;
        draft.choice = o.value; err.textContent = '';
        otherField.hidden = o.value !== OTHER;
        if (o.value === OTHER) other.focus();
      });
      return h('label', { class: ['q-option', o.value === rec && 'is-recommended', o.value === OTHER && 'is-other'] }, input,
        h('span', { class: 'q-letter', 'aria-hidden': 'true' }, o.letter),
        h('span', { class: 'q-option-body' }, h('span', { class: 'q-option-text' }, o.title), o.sub ? h('span', { class: 'q-option-sub' }, o.sub) : null),
        o.value === rec ? h('span', { class: 'q-rec' }, icon('check', { size: 12 }), 'Recommended') : null);
    }));
  const submit = actionButton({
    key, label: 'Answer', iconName: 'check', cls: 'btn btn-primary', dataKey: `submit-${q.id}`,
    onClick: async () => {
      const body = { id: q.id };
      if (draft.choice === OTHER) {
        const text = other.value.trim();
        if (text.length < 2) { err.textContent = 'Write an answer of at least 2 characters.'; other.setAttribute('aria-invalid', 'true'); other.focus(); return; }
        body.text = text;
      } else if (Number.isInteger(draft.choice)) {
        body.choice = draft.choice;
      } else { err.textContent = 'Pick an option.'; return; }
      const r = await act(ctx, key, '/api/answer', body, (res) => {
        const n = (res?.unblocked || []).length;
        return `Recorded, ${n} task${n === 1 ? '' : 's'} unblocked`;
      });
      if (r) delete ui.answers[q.id];
    },
  });
  const highlight = ctx.route.params.get('q') === q.id;
  return h('li', { class: ['q-card', highlight && 'is-target'], id: `q-${q.id}` },
    h('div', { class: 'row gap-s wrap q-meta' }, h('span', { class: 'mono muted small' }, q.id),
      q.asked_by ? h('span', { class: 'muted small' }, `asked by ${q.asked_by}`) : null,
      q.asked_at ? h('span', { class: 'muted small', title: isoTitle(q.asked_at) }, ago(q.asked_at)) : null),
    h('h3', { class: 'q-question' }, q.question),
    q.context ? h('div', { class: 'q-context' }, h('span', { class: 'q-context-label' }, 'Context and trade-offs'), h('p', {}, q.context)) : null,
    (q.tasks || []).length ? h('div', { class: 'stack-xs' }, h('span', { class: 'q-context-label' }, `Unblocks ${plural(q.tasks.length, 'task')}`), linkedTasks(q.tasks, ctx)) : null,
    cards, otherField, err,
    h('div', { class: 'form-actions' },
      rec !== null ? actionButton({
        key: `rec-${q.id}`, label: `Accept recommendation (${LETTERS[rec] || rec + 1})`, iconName: 'check', cls: 'btn btn-ghost', dataKey: `rec-${q.id}`,
        onClick: async () => {
          const r = await act(ctx, `rec-${q.id}`, '/api/answer', { id: q.id, recommended: true }, (res) => {
            const n = (res?.unblocked || []).length;
            return `Recorded the recommended answer, ${n} task${n === 1 ? '' : 's'} unblocked`;
          });
          if (r) delete ui.answers[q.id];
        },
      }) : null,
      submit));
}

function decisionForm(ctx, ui) {
  const draft = (ui.draft ||= { text: '', topic: '', tasks: '' });
  const field = (name, label, el, help) => {
    const err = h('p', { class: 'field-error', 'aria-live': 'polite' });
    el.value = draft[name];
    el.addEventListener('input', () => { draft[name] = el.value; err.textContent = ''; el.removeAttribute('aria-invalid'); });
    return { el, err, node: h('div', { class: 'field' }, h('label', { for: el.id }, label), el, help ? h('p', { class: 'field-help' }, help) : null, err) };
  };
  const text = field('text', 'Decision *', h('textarea', { id: 'dec-text', class: 'input textarea', rows: 3, maxlength: 2000, required: true, 'aria-required': 'true', 'data-key': 'dec-text' }), '3 to 2000 characters. Agents read the decision log before planning or building.');
  const topic = field('topic', 'Topic (optional)', h('input', { id: 'dec-topic', type: 'text', class: 'input', maxlength: 200, 'data-key': 'dec-topic', placeholder: 'e.g. Pricing', autocomplete: 'off' }));
  const tasks = field('tasks', 'Linked tasks (optional)', h('input', { id: 'dec-tasks', type: 'text', class: 'input', maxlength: 600, 'data-key': 'dec-tasks', placeholder: ctx.state.tasks.length ? `e.g. ${ctx.state.tasks.slice(0, 2).map((t) => t.id).join(', ')}` : 'Task ids', autocomplete: 'off', spellcheck: 'false' }), 'Task ids separated by commas, up to 20.');
  const submit = h('button', { type: 'submit', class: 'btn btn-primary', 'data-busy-key': 'decision', 'data-locked': 'false', disabled: isBusy('decision') }, icon('note', { size: 15 }), 'Record decision');
  const form = h('form', { class: 'dec-form', novalidate: true }, text.node, h('div', { class: 'fields' }, topic.node, tasks.node), h('div', { class: 'form-actions' }, submit));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = { text: text.el.value.trim(), topic: topic.el.value.trim(), tasks: tasks.el.value.trim() };
    const checks = [
      [text, !v.text ? 'Decision is required.' : v.text.length < 3 ? 'Use at least 3 characters.' : v.text.length > 2000 ? 'Use at most 2000 characters.' : ''],
      [topic, v.topic.length > 200 ? 'Use at most 200 characters.' : ''],
      [tasks, v.tasks ? taskIdsError(v.tasks, ctx) : ''],
    ];
    let first = null;
    for (const [f, msg] of checks) {
      f.err.textContent = msg;
      if (msg) { f.el.setAttribute('aria-invalid', 'true'); first ||= f.el; } else f.el.removeAttribute('aria-invalid');
    }
    if (first) { first.focus(); return; }
    if (await postDecision(ctx, v)) { ui.draft = { text: '', topic: '', tasks: '' }; document.activeElement?.blur(); ctx.rerender(); }
  });
  return form;
}

function answerText(q) {
  const a = q.answer || {};
  const chosen = Number.isInteger(a.choice) ? q.options?.[a.choice] : null;
  return [chosen, a.text].filter(Boolean).join(' · ') || a.value || '';
}

function historySection(ctx) {
  const done = ctx.d.questions.filter((q) => q.status !== 'open')
    .sort((a, b) => (toMs(b.answer?.at || b.withdrawn?.at || b.asked_at) || 0) - (toMs(a.answer?.at || a.withdrawn?.at || a.asked_at) || 0));
  if (!done.length) return null;
  return h('details', { class: 'q-history' }, h('summary', {}, `History: answered and withdrawn questions (${done.length})`),
    h('ul', { class: 'plain-list divided' }, done.map((q) => h('li', { class: 'stack-xs' },
      h('div', { class: 'row gap-s wrap' }, h('span', { class: 'mono muted small' }, q.id),
        h('span', { class: `chip ${q.status === 'answered' ? 'verdict-pass' : ''}` }, q.status),
        q.answer?.at ? h('span', { class: 'muted small', title: isoTitle(q.answer.at) }, `${dateTime(q.answer.at)}${q.answer.by ? ` by ${q.answer.by}` : ''}`) : null),
      h('p', { class: 'q-hist-q' }, q.question),
      q.status === 'answered' ? h('p', { class: 'small' }, h('span', { class: 'muted' }, 'Answer: '), answerText(q))
        : h('p', { class: 'muted small' }, typeof q.withdrawn === 'object' && q.withdrawn?.reason ? `Withdrawn: ${q.withdrawn.reason}` : 'Withdrawn'),
      (q.tasks || []).length ? h('div', { class: 'row gap-xs wrap' }, q.tasks.map((id) => taskRef(id, ctx))) : null))));
}

function decisionLog(ctx, ui) {
  const all = ctx.state.decisions || [];
  const results = h('div', { class: 'stack-s' });
  const linked = [...new Set(all.flatMap((x) => x.tasks || []))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const draw = () => {
    const q = (ui.logQ || '').trim().toLowerCase();
    const list = all.filter((x) => (!ui.by || (ui.by === 'owner' ? x.by === 'owner' : x.by !== 'owner'))
      && (!ui.task || (x.tasks || []).includes(ui.task))
      && (!q || [x.text, x.topic, x.question, ...(x.tasks || [])].some((v) => v && String(v).toLowerCase().includes(q))));
    const shown = list.slice(0, ui.logLimit || LOG_PAGE);
    results.replaceChildren(
      h('p', { class: 'muted small', role: 'status' }, `${list.length} of ${plural(all.length, 'decision')}`),
      list.length ? h('ol', { class: 'dec-log' }, shown.map((x) => h('li', { class: 'dec' },
        h('div', { class: 'row gap-s wrap' },
          h('time', { class: 'muted small', title: isoTitle(x.at) }, dateTime(x.at)),
          h('span', { class: ['chip', x.by === 'owner' ? 'by-owner' : 'by-agent'] }, x.by || 'agent'),
          x.topic ? pill(x.topic) : null, x.question ? h('span', { class: 'mono muted small' }, x.question) : null),
        h('p', { class: 'dec-text' }, x.text),
        (x.tasks || []).length ? h('div', { class: 'row gap-xs wrap' }, x.tasks.map((id) => taskRef(id, ctx))) : null)))
        : empty('No matching decisions', all.length ? 'Clear the search or filters.' : 'Decisions appear here once you or an agent records one.', 'note'),
      list.length > shown.length ? h('button', { type: 'button', class: 'btn sm', onClick: () => { ui.logLimit = shown.length + LOG_PAGE; draw(); } }, `Show ${Math.min(LOG_PAGE, list.length - shown.length)} more`) : null);
  };
  draw();
  return card('Decision log', h('div', { class: 'stack' },
    h('div', { class: 'toolbar', role: 'search' },
      searchInput(ui.logQ, (v) => { ui.logQ = v; ui.logLimit = 0; draw(); }, 'Search decisions', 'dec-search'),
      segmented('Decided by', [{ value: '', label: 'All' }, { value: 'owner', label: 'Owner' }, { value: 'agent', label: 'Agents' }], ui.by || '', (v) => { ui.by = v; ctx.rerender(); }),
      linked.length ? select('Filter by linked task', [{ value: '', label: 'Any task' }, ...linked.map((id) => ({ value: id, label: id }))], ui.task || '', (v) => { ui.task = v; ui.logLimit = 0; draw(); }, 'dec-task') : null),
    results, historySection(ctx)), { sub: 'Newest first. Agents read this before they plan or build.' });
}

export default function decisions(ctx) {
  const { d, ui, route } = ctx;
  const open = d.openQuestions;
  const target = route.params.get('q');
  if (target && ui.scrolledTo !== target) {
    ui.scrolledTo = target;
    requestAnimationFrame(() => document.getElementById(`q-${target}`)?.scrollIntoView({ block: 'start' }));
  }
  return h('div', { class: 'page' },
    pageHead('Owner decisions', open.length ? `${plural(open.length, 'question')} waiting for you. Answering unblocks the linked tasks.` : 'Questions agents need you to answer, and every decision on record.'),
    decisionsAutopilot(ctx),
    card('Waiting for you', open.length ? h('ol', { class: 'q-list' }, open.map((q) => questionCard(q, ctx, ui)))
      : empty('No open questions', 'When an agent needs a decision only you can make, it asks here with options and a recommendation.', 'check'),
    { sub: open.length ? 'Oldest first.' : '' }),
    card('Record a decision', decisionForm(ctx, ui), { sub: 'For anything agents should follow from now on.' }),
    decisionLog(ctx, ui));
}
