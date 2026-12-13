// Generic layout primitives: page header, cards, empty states, meters, ring, segmented controls, inputs.
import { h, svg, nextId } from '../core/dom.js';
import { icon } from './icons.js';
import { toast } from './toast.js';

export function pageHead(title, subtitle, ...actions) {
  return h('header', { class: 'page-head' },
    h('div', {}, h('h2', { class: 'page-title' }, title), subtitle ? h('p', { class: 'page-sub' }, subtitle) : null),
    actions.length ? h('div', { class: 'page-actions' }, actions) : null);
}

export function card(title, body, { action, cls = '', sub } = {}) {
  const id = nextId('card');
  return h('section', { class: ['card', cls], 'aria-labelledby': title ? id : null },
    title ? h('div', { class: 'card-head' },
      h('div', {}, h('h3', { id, class: 'card-title' }, title), sub ? h('p', { class: 'card-sub' }, sub) : null), action || null) : null,
    body);
}

export function empty(title, text, iconName = 'info', extra = null) {
  return h('div', { class: 'empty' }, h('span', { class: 'empty-icon' }, icon(iconName, { size: 20 })),
    h('p', { class: 'empty-title' }, title), text ? h('p', { class: 'empty-text' }, text) : null, extra);
}

export function linkButton(label, href) {
  return h('a', { class: 'btn btn-ghost sm', href }, label, icon('arrow', { size: 14 }));
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast('Copied to clipboard', 'success', 1800);
  } catch {
    toast('Copy failed: select the text and copy manually', 'error');
  }
}

export function code(text, { label = 'Copy command' } = {}) {
  return h('div', { class: 'code' }, h('pre', {}, h('code', {}, text)),
    h('button', { type: 'button', class: 'icon-btn sm code-copy', 'aria-label': label, title: 'Copy', onClick: () => copyText(text) }, icon('copy', { size: 15 })));
}

/** Horizontal meter; tone switches to warn/danger as the value approaches the max. */
export function meter(value, max, { label, detail } = {}) {
  const ratio = max > 0 ? Math.min(1, value / max) : 0;
  const tone = value > max ? 'danger' : ratio >= 0.85 ? 'warn' : 'ok';
  const fill = h('span', { class: 'meter-fill' });
  fill.style.width = `${Math.round(ratio * 100)}%`;
  return h('div', { class: `meter tone-${tone}` },
    label ? h('div', { class: 'meter-top' }, h('span', { class: 'meter-label' }, label), h('span', { class: 'meter-value' }, detail ?? `${value} / ${max}`)) : null,
    h('div', { class: 'meter-track', role: 'meter', 'aria-valuemin': 0, 'aria-valuemax': max, 'aria-valuenow': value, 'aria-label': label || 'Usage' }, fill));
}

export function ring(percent, { size = 112, stroke = 10, label = '' } = {}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const p = Math.max(0, Math.min(100, percent || 0));
  return h('div', { class: 'ring', role: 'img', 'aria-label': `${p}% complete${label ? `, ${label}` : ''}` },
    svg('svg', { width: size, height: size, viewBox: `0 0 ${size} ${size}`, 'aria-hidden': 'true' },
      svg('circle', { class: 'ring-track', cx: size / 2, cy: size / 2, r, 'stroke-width': stroke, fill: 'none' }),
      svg('circle', {
        class: 'ring-fill', cx: size / 2, cy: size / 2, r, 'stroke-width': stroke, fill: 'none', 'stroke-linecap': 'round',
        'stroke-dasharray': `${(c * p) / 100} ${c}`, transform: `rotate(-90 ${size / 2} ${size / 2})`,
      })),
    h('div', { class: 'ring-text' }, h('span', { class: 'ring-value' }, `${p}%`), label ? h('span', { class: 'ring-label' }, label) : null));
}

/** Radio-like button group. options: [{value, label}] */
export function segmented(name, options, value, onChange) {
  return h('div', { class: 'segmented', role: 'group', 'aria-label': name },
    options.map((o) => h('button', {
      type: 'button', class: 'seg', 'aria-pressed': String(o.value === value),
      onClick: () => { if (o.value !== value) onChange(o.value); },
    }, o.icon ? icon(o.icon, { size: 15 }) : null, o.label, o.count != null ? h('span', { class: 'seg-count' }, o.count) : null)));
}

export function searchInput(value, onInput, placeholder = 'Search', key = 'search') {
  const input = h('input', {
    type: 'search', class: 'input', value: value || '', placeholder, 'aria-label': placeholder,
    'data-search': '', 'data-key': key, autocomplete: 'off', spellcheck: 'false',
  });
  // Debounced: filtering 600+ tasks on every keystroke makes typing lag.
  let timer = 0;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => onInput(input.value), 160); });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { clearTimeout(timer); onInput(input.value); } });
  return h('label', { class: 'search' }, icon('search', { size: 16 }), input, h('kbd', { class: 'kbd', 'aria-hidden': 'true' }, '/'));
}

export function select(label, options, value, onChange, key) {
  const el = h('select', { class: 'input select', 'aria-label': label, 'data-key': key || label },
    options.map((o) => h('option', { value: o.value, selected: o.value === value }, o.label)));
  el.addEventListener('change', () => onChange(el.value));
  return el;
}

export function toggle(label, checked, onChange, key) {
  const input = h('input', { type: 'checkbox', checked: !!checked, 'data-key': key || label });
  input.addEventListener('change', () => onChange(input.checked));
  return h('label', { class: 'check' }, input, h('span', {}, label));
}

export function stat(label, value, { tone = '', href, hint } = {}) {
  const inner = [h('span', { class: 'stat-value' }, value), h('span', { class: 'stat-label' }, label), hint ? h('span', { class: 'stat-hint' }, hint) : null];
  return href ? h('a', { class: ['stat', tone && `tone-${tone}`], href }, inner) : h('div', { class: ['stat', tone && `tone-${tone}`] }, inner);
}

export function jsonDetails(summary, data) {
  return h('details', { class: 'json' }, h('summary', {}, summary), h('pre', { class: 'mono' }, JSON.stringify(data, null, 2)));
}

export function dl(rows) {
  return h('dl', { class: 'dl' }, rows.filter(Boolean).map(([k, v]) => [h('dt', {}, k), h('dd', {}, v ?? '—')]));
}
