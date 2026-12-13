// Blockers: every blocked task grouped by kind, with reason history, age and the Resolve action.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { taskRef } from '../components/badges.js';
import { pageHead, searchInput, segmented, empty } from '../components/ui.js';
import { resolveButton, openQuestionsFor } from '../components/actions.js';
import { BLOCK_KINDS, KIND_LABEL, NEEDS_YOU, blockKind, latestBlocker, blockedSince, byPriority } from '../core/model.js';
import { dateTime, isoTitle, duration } from '../core/format.js';
import { blockersAutopilot } from '../components/autopilot.js';

const KIND_HELP = {
  'owner-decision': 'Only you can decide these. Record the decision and resolve.',
  credentials: 'An agent needs a secret or account access. Provide it outside the dashboard, then resolve.',
  external: 'Waiting on something outside the project.',
  capacity: 'Waiting for agent or model capacity; usually clears on its own.',
  dependency: 'Waiting on another task, often a fix task an agent planned.',
  other: 'Blocked without a recognised kind.',
};

function matches(t, q) {
  if (!q) return true;
  return [t.id, t.title, t.owner, ...(t.blockers || []).flatMap((b) => [b.reason, b.fix, b.resolution])]
    .some((v) => v && String(v).toLowerCase().includes(q));
}

function history(t) {
  const list = t.blockers || [];
  const older = list.slice(0, -1).reverse();
  if (!older.length) return null;
  return h('details', { class: 'blk-history' }, h('summary', {}, `Earlier blockers (${older.length})`),
    h('ol', { class: 'timeline-list' }, older.map((b) => h('li', {},
      h('div', { class: 'row gap-s wrap' }, h('span', { class: `chip ${b.resolved ? 'verdict-pass' : 'verdict-fail'}` }, b.resolved ? 'resolved' : 'open'),
        b.kind ? h('span', { class: 'chip' }, KIND_LABEL[b.kind] || b.kind) : null,
        b.at ? h('span', { class: 'muted small', title: isoTitle(b.at) }, dateTime(b.at)) : null),
      h('p', {}, b.reason), b.resolution ? h('p', { class: 'muted small' }, `Resolution: ${b.resolution}`) : null))));
}

function blockedCard(t, ctx) {
  const b = latestBlocker(t);
  const kind = blockKind(t);
  const since = blockedSince(t);
  const qs = openQuestionsFor(t.id, ctx.state);
  return h('li', { class: 'blk', 'data-kind': kind },
    h('div', { class: 'blk-top' },
      taskRef(t.id, ctx), h('span', { class: `chip kind-${kind}` }, KIND_LABEL[kind]),
      since ? h('span', { class: 'muted small', title: isoTitle(since) }, `blocked for ${duration((Date.now() - since) / 1000)}`) : null,
      h('span', { class: 'spacer' }),
      h('span', { class: 'kcard-prio', title: 'Priority' }, `P${t.priority ?? 50}`)),
    h('p', { class: 'blk-title' }, t.title),
    b?.reason ? h('p', { class: 'blk-reason' }, b.reason) : h('p', { class: 'muted small' }, 'No reason recorded.'),
    b?.fix ? h('p', { class: 'row gap-s wrap small' }, h('span', { class: 'muted' }, 'Fix task:'), taskRef(b.fix, ctx, { title: true })) : null,
    qs.length ? h('p', { class: 'row gap-s wrap small' }, icon('info', { size: 14 }), h('span', { class: 'muted' }, 'Open question:'),
      qs.map((q) => h('a', { href: `#/decisions?q=${encodeURIComponent(q.id)}` }, `${q.id}: ${q.question}`))) : null,
    history(t),
    h('div', { class: 'blk-actions' },
      qs.length ? h('a', { class: 'btn sm', href: `#/decisions?q=${encodeURIComponent(qs[0].id)}` }, 'Answer question') : null,
      resolveButton(t, ctx, { cls: 'btn sm' }),
      h('button', { type: 'button', class: 'btn btn-ghost sm', onClick: () => ctx.openTask(t.id) }, 'Details', icon('arrow', { size: 14 }))));
}

export default function blockers(ctx) {
  const { d, ui } = ctx;
  const all = d.blocked;
  const head = pageHead('Blockers', all.length
    ? `${all.length} blocked task${all.length === 1 ? '' : 's'}. Owner decisions, credentials and external items need you; the rest usually clear on their own.`
    : 'Tasks agents could not continue, and why.');
  if (!all.length) {
    return h('div', { class: 'page' }, head, blockersAutopilot(ctx),
      h('div', { class: 'card' }, empty('Nothing is blocked', 'When an agent blocks a task, it appears here with the reason, how long it has waited, and what you can do.', 'check')));
  }
  const counts = Object.fromEntries(BLOCK_KINDS.map((k) => [k, all.filter((t) => blockKind(t) === k).length]));
  const results = h('div', { class: 'blk-results' });
  const draw = () => {
    const q = (ui.q || '').trim().toLowerCase();
    const list = all.filter((t) => (!ui.kind || (ui.kind === 'you' ? NEEDS_YOU.has(blockKind(t)) : blockKind(t) === ui.kind)) && matches(t, q));
    if (!list.length) { results.replaceChildren(empty('No matching blocked tasks', 'Clear the search or the kind filter.', 'search')); return; }
    results.replaceChildren(
      h('p', { class: 'muted small', role: 'status' }, `${list.length} of ${all.length} blocked`),
      ...BLOCK_KINDS.map((k) => {
        const items = list.filter((t) => blockKind(t) === k).sort((a, b) => (blockedSince(a) || 0) - (blockedSince(b) || 0) || byPriority(a, b));
        if (!items.length) return null;
        return h('section', { class: 'blk-group', 'aria-labelledby': `blk-${k}` },
          h('header', { class: 'blk-group-head' }, h('h3', { id: `blk-${k}` }, KIND_LABEL[k]), h('span', { class: 'count' }, items.length),
            NEEDS_YOU.has(k) ? h('span', { class: 'pill pill-warn' }, 'needs you') : null,
            h('span', { class: 'muted small blk-help' }, KIND_HELP[k])),
          h('ul', { class: 'blk-list' }, items.map((t) => blockedCard(t, ctx))));
      }));
  };
  draw();
  const kinds = [{ value: '', label: 'All', count: all.length },
    { value: 'you', label: 'Needs you', count: all.filter((t) => NEEDS_YOU.has(blockKind(t))).length },
    ...BLOCK_KINDS.filter((k) => counts[k]).map((k) => ({ value: k, label: KIND_LABEL[k], count: counts[k] }))];
  return h('div', { class: 'page' }, head, blockersAutopilot(ctx),
    h('div', { class: 'toolbar', role: 'search' },
      searchInput(ui.q, (v) => { ui.q = v; draw(); }, 'Search blocked tasks and reasons', 'blk-search'),
      h('div', { class: 'seg-scroll' }, segmented('Filter by blocker kind', kinds, ui.kind || '', (v) => { ui.kind = v; ctx.rerender(); }))),
    results);
}

