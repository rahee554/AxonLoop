// Status: is everything AxonLoop relies on wired up? MCP, Claude Code, Codex, engine, update, runner.
import { h } from '../core/dom.js';
import { pageHead, card, dl, code, stat, empty } from '../components/ui.js';
import { icon } from '../components/icons.js';
import { remote, invalidate } from '../core/data.js';
import { ago } from '../core/format.js';

/** A yes/no chip: green when ok, red when not, amber when `warn` is set. */
const flag = (ok, yes = 'Yes', no = 'No', warn = false) => h('span', { class: ['chip', ok ? 'test-pass' : warn ? 'test-stale' : 'test-fail'] }, ok ? yes : no);
const unknown = (text = 'Unknown') => h('span', { class: 'chip' }, text);

function mcpCard(m) {
  const p = m.probe;
  const body = [dl([
    ['Registered in .mcp.json', flag(m.registered, 'Registered', 'Not registered')],
    ['Command', m.command ? h('code', {}, m.command) : '—'],
    ['Answers initialize', p ? flag(p.ok, `Yes, ${p.ms} ms`, 'No') : unknown('Not probed')],
    p?.ok ? ['Server', `${p.server} ${p.version} · protocol ${p.protocol} · ${p.tools} tools`] : null,
    p && !p.ok ? ['Error', h('span', { class: 'mono-wrap small' }, p.error || 'no reply')] : null,
  ])];
  if (!m.registered) body.push(h('div', { class: 'stack-s' }, h('p', { class: 'muted small' }, 'Register it by updating the project (or run doctor, which can fix it):'),
    code('python .axonloop/axonloop.py update apply', { label: 'Copy command' })));
  return card('MCP server', h('div', { class: 'stack' }, body), { sub: 'Lets agents call plan, organize, fix, analyze and search tools directly (python .axonloop/axonloop.py mcp).' });
}

function claudeCard(c) {
  const trusted = c.trusted === true ? flag(true, 'Trusted') : c.trusted === false ? flag(false, '', 'Not trusted') : unknown();
  return card('Claude Code', h('div', { class: 'stack' }, dl([
    ['CLI', c.found ? h('span', { class: 'row gap-xs wrap' }, flag(true, 'Found'), c.version ? h('span', { class: 'muted small' }, c.version) : null) : flag(false, '', 'Not on PATH')],
    ['Hooks installed', flag(c.hooks, 'Yes', 'Missing')],
    ['Agents and skills', `${c.agents} agents · ${c.skills} skills`],
    ['Settings mode', h('span', { class: 'row gap-xs wrap' }, h('span', { class: ['pill', c.settings_mode === 'autonomous' && 'pill-auto'] }, c.settings_mode),
      c.settings_match ? null : h('span', { class: 'pill pill-warn', title: `Policy says ${c.policy_mode}; run axonloop.py configure --apply` }, `policy is ${c.policy_mode}: regenerate`))],
    ['Workspace trusted', trusted],
    ['MCP server approved', flag(c.mcp_enabled, 'Yes', 'Not yet', true)],
    ['Settings file', flag(c.settings_file, 'Present', 'Missing')],
  ]), c.trusted === false && c.trust_note ? h('p', { class: 'muted small' }, c.trust_note) : null), { sub: 'What an unattended Claude session needs from this folder.' });
}

export default function status(ctx) {
  const { state: s, ui } = ctx;
  const e = remote(ctx, `/api/status${ui.fresh ? '?fresh=1' : ''}`, 20000);
  ui.fresh = false;
  const refresh = h('button', { type: 'button', class: 'btn sm', 'data-key': 'status-refresh', 'aria-busy': e.busy ? 'true' : null, disabled: e.busy,
    onClick: () => { ui.fresh = true; invalidate(ctx, '/api/status'); ctx.soft(); } }, icon('refresh', { size: 15 }), 'Check again');
  const d = e.data;
  const head = pageHead('Status', 'MCP, Claude Code, Codex, engine and runner at a glance.', refresh);
  if (!d) return h('div', { class: 'page' }, head, e.err ? empty('Could not load status', e.err, 'alert') : h('p', { class: 'muted' }, 'Checking…'));
  const upd = d.engine.update_available;
  const r = d.runner || {};
  return h('div', { class: 'page' }, head,
    h('div', { class: 'stats stats-row' },
      stat('Engine', `v${d.engine.version}`, { hint: d.engine.pinned && d.engine.pinned !== d.engine.version ? `project pins ${d.engine.pinned}` : 'matches project pin' }),
      stat('Update', upd ? d.engine.latest : 'Current', { tone: upd ? 'review' : 'done', hint: d.engine.checked_at ? `checked ${ago(d.engine.checked_at)}` : 'not checked yet' }),
      stat('MCP', d.mcp.probe?.ok ? 'Ready' : d.mcp.registered ? 'Not answering' : 'Not registered', { tone: d.mcp.probe?.ok ? 'done' : 'blocked' }),
      stat('Runner', r.running ? 'Running' : (r.state || 'Idle'), { tone: r.running ? 'running' : '', hint: r.runtime ? `${r.runtime}${r.cycles ? ` · cycle ${r.cycles}` : ''}` : '' })),
    h('div', { class: 'grid' }, mcpCard(d.mcp), claudeCard(d.claude),
      card('Codex', dl([['CLI', d.codex.found ? h('span', { class: 'row gap-xs wrap' }, flag(true, 'Found'), d.codex.version ? h('span', { class: 'muted small' }, d.codex.version) : null) : flag(false, '', 'Not on PATH', true)],
        ['Contract', 'Reads AGENTS.md natively']]), { sub: 'Optional second runtime for unattended runs.' }),
      card('Engine and project', dl([['Engine version', d.engine.version], ['Project pin', d.engine.pinned || '—'],
        ['Update available', upd ? h('span', { class: 'row gap-xs wrap' }, flag(true, d.engine.latest), h('code', {}, 'python .axonloop/axonloop.py update apply')) : h('span', { class: 'chip test-pass' }, 'Up to date')],
        ['Runner state', r.running ? 'Running' : r.state || 'Idle'], r.reason ? ['Last reason', r.reason] : null, ['Python', d.python], ['Project root', h('code', { class: 'break' }, d.root)]]))));
}
