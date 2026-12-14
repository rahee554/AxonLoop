// Agents: live sessions by runtime, claim capacity, recently finished agents, role roster and skills.
import { h } from '../core/dom.js';
import { icon } from '../components/icons.js';
import { modelChip, runtimeChip, pill } from '../components/badges.js';
import { pageHead, card, empty, meter, segmented, searchInput } from '../components/ui.js';
import { runtimeOf, MODELS } from '../core/model.js';
import { ago, duration, shortId, plural } from '../core/format.js';
import { agentHierarchy } from '../components/agent-tree.js';

const STATUS_TEXT = { running: 'Running', unconfirmed: 'No recent signal', stopped: 'Finished' };

const GENERIC = /^(work|working|run|do|implement|execute)?\s*(on\s+)?(a\s+)?(axonloop\s+)?(task|agent|worker|subtask)?\s*[:|-]?\s*$/i;
const shortTitle = (t) => String(t || '').split(/\s+/).slice(0, 5).join(' ');

/** Name an agent after its task: "<ID> <title>". Generic or "Work AxonLoop task ..." labels are rebuilt from the plan. */
export function agentLabel(a, tasks = []) {
  const raw = (a.label || '').trim();
  const id = tasks.map((t) => t.id).filter((k) => raw.includes(k)).sort((x, y) => y.length - x.length)[0];
  const generic = !raw || GENERIC.test(raw) || /^Work AxonLoop task/i.test(raw);
  if (id && generic) return `${id} ${shortTitle(tasks.find((t) => t.id === id)?.title)}`.trim();
  return generic ? a.type || 'agent' : raw;
}

function agentCard(a, tasks) {
  return h('li', { class: `agent-card is-${a.display_status}` },
    h('div', { class: 'row gap-s' }, h('span', { class: `live-dot ${a.display_status}`, 'aria-hidden': 'true' }),
      h('strong', { class: 'agent-type', title: a.type || 'agent' }, agentLabel(a, tasks)), h('span', { class: 'spacer' }), modelChip(a.configured_model)),
    h('div', { class: 'agent-meta' },
      h('span', {}, STATUS_TEXT[a.display_status] || a.display_status),
      h('span', {}, duration(a.elapsed_seconds)),
      a.tool ? h('span', { class: 'mono' }, a.tool) : null,
      h('span', { class: 'mono muted', title: a.id }, shortId(a.id, 10))));
}

function capacity(s, d) {
  const lim = s.stats.limits || {};
  const active = s.stats.active_models || {};
  const totalActive = MODELS.reduce((n, m) => n + (active[m] || 0), 0);
  const liveByModel = {};
  for (const a of d.running) if (a.configured_model) liveByModel[a.configured_model] = (liveByModel[a.configured_model] || 0) + 1;
  return card('Capacity', h('div', { class: 'stack' },
    meter(totalActive, lim.total || 0, { label: 'All running claims', detail: `${totalActive} of ${lim.total ?? '—'}` }),
    MODELS.map((m) => meter(active[m] || 0, lim.models?.[m] ?? 0, { label: `${m[0].toUpperCase()}${m.slice(1)}`, detail: `${active[m] || 0} of ${lim.models?.[m] ?? 0} · ${liveByModel[m] || 0} live` })),
    h('p', { class: 'muted small' }, `Claims count running tasks per model tier. Spawn depth ${lim.spawn_depth ?? '—'}, ${lim.reserve_for_blockers ?? 0} slot reserved for blockers.`)),
  { sub: 'Quotas are ceilings, not targets' });
}

/** Agents card: graphical hierarchy by default, the flat per-session list as a second view. */
function hierarchy(s, d, ctx) {
  const view = ctx.ui.view || 'tree';
  const tabs = segmented('Agents view', [{ value: 'tree', label: 'Hierarchy', icon: 'agents' }, { value: 'list', label: 'List', icon: 'tasks' }], view,
    (v) => { ctx.ui.view = v; ctx.rerender(); });
  return card('Agents and subagents', view === 'tree' ? agentHierarchy(s, d, ctx) : sessions(s, d),
    { cls: 'span-2 agents-card', action: tabs, sub: view === 'tree' ? 'Sessions, the agents they spawned and their subagents. Click an agent for details.' : s.live?.note });
}

function sessions(s, d) {
  const live = s.live || {};
  const agents = live.agents || [];
  const active = (live.sessions || []).filter((x) => x.status === 'running' || agents.some((a) => a.session_id === x.id && a.display_status !== 'stopped'));
  if (!active.length) return empty('No active sessions', 'Claude Code reports through hooks; other runtimes report with axonloop.py agents (see Workspace).', 'agents');
  const groups = {};
  for (const x of active) (groups[runtimeOf(x.id)] ||= []).push(x);
  return h('div', { class: 'stack' }, Object.entries(groups).map(([rt, list]) => h('div', { class: 'runtime-group' },
    h('h4', { class: 'runtime-head' }, runtimeChip(rt), h('span', { class: 'muted small' }, plural(list.length, 'session'))),
    list.map((x) => {
      const mine = agents.filter((a) => a.session_id === x.id && a.display_status !== 'stopped');
      return h('div', { class: 'session' },
        h('div', { class: 'session-head' }, h('span', { class: 'mono', title: x.id }, shortId(x.id.replace(/^[^:]+:/, ''), 14)),
          h('span', { class: 'muted small' }, `started ${ago(x.started)} · last signal ${ago(x.updated)}`)),
        mine.length ? h('ul', { class: 'agent-grid' }, mine.map((a) => agentCard(a, s.tasks || []))) : h('p', { class: 'muted small' }, 'Main session only; no sub-agents running.'));
    }))));
}

function finished(s) {
  const tasks = s.tasks || [];
  const done = (s.live?.agents || []).filter((a) => a.display_status === 'stopped').sort((a, b) => b.updated - a.updated).slice(0, 10);
  return card('Recently finished', done.length ? h('ul', { class: 'plain-list divided' }, done.map((a) => h('li', { class: 'row gap-s wrap' },
    runtimeChip(runtimeOf(a.session_id)), h('strong', { class: 'ellipsis', title: a.type || 'agent' }, agentLabel(a, tasks)), modelChip(a.configured_model),
    h('span', { class: 'spacer' }), h('span', { class: 'muted small' }, `ran ${duration(a.elapsed_seconds)} · ${ago(a.updated)}`))))
    : empty('Nothing finished yet', null, 'check'));
}

function roster(s, ctx) {
  const ui = ctx.ui;
  const all = s.roster?.agents || [];
  const list = h('div', {});
  const groups = ['specialist', 'critic', 'worker'];
  const draw = () => {
    const q = (ui.q || '').toLowerCase();
    const items = all.filter((a) => (!ui.group || a.group === ui.group) && (!q || `${a.name} ${a.description}`.toLowerCase().includes(q)));
    list.replaceChildren(items.length ? h('ul', { class: 'roster' }, items.map((a) => h('li', { class: 'role' },
      h('div', { class: 'row gap-s' }, h('strong', { class: 'mono role-name' }, a.name), h('span', { class: 'spacer' }), modelChip(a.model)),
      h('p', { class: 'muted small' }, a.description), a.effort ? h('span', { class: 'role-effort' }, `effort: ${a.effort}`) : null)))
      : empty('No matching roles', null, 'search'));
  };
  draw();
  const seg = segmented('Role group', [{ value: '', label: 'All', count: all.length }, ...groups.map((g) => ({ value: g, label: `${g[0].toUpperCase()}${g.slice(1)}s`, count: all.filter((a) => a.group === g).length }))],
    ui.group || '', (v) => { ui.group = v; ctx.rerender(); });
  return card('Role roster', h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, seg, searchInput(ui.q, (v) => { ui.q = v; draw(); }, 'Search roles')), list),
    { cls: 'span-2', sub: 'Briefs in .claude/agents. Any runtime can use them; model is a tier, not a vendor lock.' });
}

function skills(s) {
  const list = s.roster?.skills || [];
  return card('Skills', list.length ? h('ul', { class: 'skills' }, list.map((x) => h('li', {}, h('code', {}, `/${x.name}`), h('span', { class: 'muted small' }, x.description))))
    : empty('No skills found', null, 'bolt'), { cls: 'span-2', sub: 'Plain Markdown procedures in .claude/skills; slash commands in Claude Code.' });
}

export default function agentsPage(ctx) {
  const { state: s, d } = ctx;
  return h('div', { class: 'page' },
    pageHead('Agents', 'Who is working right now, and who is available.', pill(`${d.running.length} active`, d.running.length ? 'live' : '')),
    h('div', { class: 'grid' }, hierarchy(s, d, ctx), capacity(s, d), finished(s), roster(s, ctx), skills(s)),
    h('p', { class: 'muted small foot-note' }, icon('info', { size: 14 }), ' Runtime is taken from the session prefix: codex:, cursor:, gemini: ... and no prefix means Claude Code.'));
}
