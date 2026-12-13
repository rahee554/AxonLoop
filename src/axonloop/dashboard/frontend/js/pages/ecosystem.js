// Ecosystem: languages and tools in use, dependency repositories, issues to help with, similar projects ranked, footprint.
import { h } from '../core/dom.js';
import { pageHead, card, empty } from '../components/ui.js';
import { tryJson } from '../components/headerbar.js';
import { act } from '../components/actions.js';

const st = { loaded: false, loading: false, status: 0, data: null, text: '', found: null };
const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

async function load(ctx) {
  st.loading = true;
  const res = await tryJson('/api/ecosystem');
  st.loading = false; st.loaded = true; st.status = res.status; st.data = res.ok ? res.data : null;
  ctx.rerender();
}

async function run(ctx, key, body, ok) {
  const r = await act(ctx, key, '/api/ecosystem', body, ok);
  if (r && r.scan !== undefined) { st.data = r; if (r.result && body.action === 'search') st.found = r.result; ctx.rerender(); }
}

const link = (url, text) => h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, text);

export default function ecosystem(ctx) {
  if (!st.loaded && !st.loading) load(ctx);
  const head = pageHead('Ecosystem', 'What this project is built with, who maintains it, where to help, and what similar projects do.');
  if (!st.loaded) return h('div', { class: 'page' }, head, h('p', { class: 'muted' }, 'Loading…'));
  if (!st.data) return h('div', { class: 'page' }, head, empty('Not available', `GET /api/ecosystem failed${st.status ? ` (HTTP ${st.status})` : ''}. Update the engine and reload.`, 'alert'));
  const { scan = {}, research = {}, footprint = {} } = st.data;
  const btn = (key, label, body, cls = 'btn', ok) => h('button', { type: 'button', class: cls, 'data-key': key, onClick: () => run(ctx, key, body, ok) }, label);
  const input = h('input', { type: 'text', class: 'input', placeholder: 'e.g. per-tenant mailer', value: st.text, 'aria-label': 'Look for an issue or PR' });
  input.addEventListener('input', () => { st.text = input.value; });
  const langs = scan.languages || [];
  const tools = Object.entries(scan.tools || {});
  return h('div', { class: 'page' }, head,
    card('Scan', h('div', { class: 'row gap-s wrap' },
      btn('eco-scan', scan.at ? 'Rescan' : 'Scan the project', { action: 'scan' }, 'btn btn-primary', 'Scan finished'),
      btn('eco-adjust', 'Allow the detected tools', { action: 'adjust' }, 'btn', 'Permission rules added for the detected tools'),
      btn('eco-research', 'Research similar projects', { action: 'research' }, 'btn', 'Research finished')),
      { sub: scan.at ? `Last scan ${new Date(scan.at * 1000).toLocaleString()}. Only public package names and scope keywords leave this machine.` : 'Nothing scanned yet.' }),
    langs.length ? card('Languages and tools', h('div', {},
      h('div', { class: 'row gap-xs wrap' }, langs.map((l) => h('span', { class: 'chip' }, `${l.name} ${l.share}%`))),
      h('table', { class: 'table' }, h('thead', {}, h('tr', {}, ['Tool', 'Found', 'Version'].map((t) => h('th', {}, t)))),
        h('tbody', {}, tools.map(([n, t]) => h('tr', {}, h('td', { class: 'mono' }, n), h('td', {}, t.found ? 'yes' : h('span', { class: 'warn-text' }, 'missing')), h('td', { class: 'muted small' }, t.version || '-'))))))) : null,
    (scan.dependencies || []).length ? card('Dependencies and their repositories', h('table', { class: 'table' },
      h('thead', {}, h('tr', {}, ['Package', 'Registry', 'Source'].map((t) => h('th', {}, t)))),
      h('tbody', {}, scan.dependencies.map((d) => h('tr', {}, h('td', { class: 'mono' }, d.name), h('td', {}, d.registry), h('td', {}, d.url ? link(d.url, d.repo) : h('span', { class: 'muted' }, 'not found')))))))
      : null,
    card('Issues you could help with', (scan.opportunities || []).length
      ? h('ul', { class: 'list' }, scan.opportunities.map((o) => h('li', {}, link(o.url, `${o.repo}#${o.number}`), ` ${o.title} `,
        h('span', { class: 'muted small' }, `via ${o.dependency}, ${o.comments} comments, ${o.pr_exists === true ? 'a PR already exists' : o.pr_exists === false ? 'no PR yet' : 'PR status unknown (set GITHUB_TOKEN)'}`))))
      : h('p', { class: 'muted small' }, 'None found. Open, unassigned "good first issue" and "help wanted" issues of the dependency repositories appear here after a scan.'),
      { sub: 'Check before you start: an existing PR means someone is already on it.' }),
    card('Does an issue or PR already exist?', h('div', {},
      h('div', { class: 'row gap-s wrap' }, input, btn('eco-search', 'Search', { action: 'search', text: st.text })),
      st.found ? (st.found.hits.length ? h('ul', { class: 'list' }, st.found.hits.map((x) => h('li', {}, link(x.url, `${x.repo}#${x.number}`), ` ${x.kind} (${x.state}) ${x.title}`)))
        : h('p', { class: 'small' }, st.found.note || 'Nothing found.')) : null)),
    (research.top || []).length ? card('Similar projects, ranked', h('div', {},
      h('p', { class: 'muted small' }, `Searched for: ${(research.keywords || []).join(', ')}${research.language ? ` (${research.language})` : ''}`),
      h('table', { class: 'table' }, h('thead', {}, h('tr', {}, ['Score', 'Project', 'Stars', 'Pushed', 'Why'].map((t) => h('th', {}, t)))),
        h('tbody', {}, research.top.map((r) => h('tr', {}, h('td', {}, String(r.score)), h('td', {}, link(r.url, r.repo), h('div', { class: 'muted small' }, r.description)),
          h('td', {}, String(r.stars)), h('td', { class: 'small' }, r.pushed), h('td', { class: 'muted small' }, r.why.join(', '))))))),
      { sub: 'Score = stars 25%, freshness 20%, keyword fit 45%, health 10%.' }) : null,
    (research.ideas || []).length ? card('Feature ideas', h('ul', { class: 'list' }, research.ideas.map((i) => h('li', {}, i.feature, h('span', { class: 'muted small' }, ` seen in ${i.count}: ${i.seen_in.join(', ')}`)))),
      { sub: 'Features that several similar projects list and this project does not describe.' }) : null,
    card('Footprint in your project folder', h('div', {},
      h('p', { class: 'small' }, `${kb(footprint.total_bytes || 0)} in total. Caches and logs sit in .axonloop/runtime, which git ignores.`),
      h('div', { class: 'row gap-xs wrap' }, (footprint.areas || []).map((a) => h('span', { class: 'chip' }, `${a.path} ${kb(a.bytes)}`))))));
}
