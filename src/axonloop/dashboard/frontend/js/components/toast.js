// Non-blocking notifications. Errors are announced assertively; everything else politely.
import { h } from '../core/dom.js';
import { icon } from './icons.js';

export function toast(message, kind = 'info', timeout = kind === 'error' ? 7000 : 3500) {
  const host = document.getElementById('toasts');
  if (!host) return;
  const close = () => { el.classList.add('leaving'); setTimeout(() => el.remove(), 180); };
  const el = h('div', { class: `toast toast-${kind}`, role: kind === 'error' ? 'alert' : 'status' },
    icon(kind === 'error' ? 'alert' : kind === 'success' ? 'check' : 'info'),
    h('span', { class: 'toast-text' }, message),
    h('button', { type: 'button', class: 'icon-btn sm', 'aria-label': 'Dismiss notification', onClick: close }, icon('x', { size: 14 })));
  host.append(el);
  while (host.children.length > 4) host.firstElementChild.remove();
  setTimeout(close, timeout);
}
