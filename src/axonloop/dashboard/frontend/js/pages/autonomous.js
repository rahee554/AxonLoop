// Autonomous: unattended runs (status, start/stop, runtime, trust, live log) and what the owner needs to do.
import { h } from '../core/dom.js';
import { pageHead } from '../components/ui.js';
import { actionCenter } from './action-center.js';

export default function autonomous(ctx) {
  const r = ctx.state.runner || {};
  return h('div', { class: 'page' },
    pageHead('Autonomous', r.running ? 'An unattended run is working on the plan.' : 'Start unattended runs and clear what is waiting on you.'),
    actionCenter(ctx));
}
