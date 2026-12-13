// role=separator, focusable; pointer capture; arrows ±16px, Shift ±64px, Home/End min/max, Enter or double-click resets.
import {useRef} from 'react';
import {clamp} from '../util.js';

export function Splitter({orientation, sign = 1, label, now, min, max, measure, apply, commit, reset}) {
  const ref = useRef(null);
  const axis = e => (orientation === 'vertical' ? e.clientX : e.clientY);
  const onPointerDown = e => {
    if (e.button !== 0) return;
    e.preventDefault();
    const el = ref.current, m = measure(el), start = axis(e);
    if (!m) return;
    try { el.setPointerCapture(e.pointerId); } catch { /* unsupported */ }
    document.body.classList.add('resizing-' + orientation); el.classList.add('active');
    const move = ev => apply(clamp(m.value + (axis(ev) - start) * sign, m.min, m.max), m);
    const up = () => {
      el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up);
      document.body.classList.remove('resizing-' + orientation); el.classList.remove('active');
      commit();
    };
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
  };
  const onKeyDown = e => {
    const keys = orientation === 'vertical' ? {ArrowLeft: -1, ArrowRight: 1} : {ArrowUp: -1, ArrowDown: 1};
    if (e.key in keys) {
      e.preventDefault();
      const m = measure(ref.current);
      if (m) { apply(clamp(m.value + (e.shiftKey ? 64 : 16) * keys[e.key] * sign, m.min, m.max), m); commit(); }
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      const m = measure(ref.current);
      if (m) { apply(e.key === 'Home' ? m.min : m.max, m); commit(); }
    } else if (e.key === 'Enter') { e.preventDefault(); reset(); }
  };
  return (
    <div ref={ref} className={'splitter ' + orientation} role="separator" tabIndex={0} aria-orientation={orientation} aria-label={label}
      aria-valuenow={Math.round(now)} aria-valuemin={Math.round(min)} aria-valuemax={Math.round(max)}
      title={label + ' (drag or arrow keys; Enter or double-click resets)'} onPointerDown={onPointerDown} onKeyDown={onKeyDown} onDoubleClick={reset} />
  );
}
