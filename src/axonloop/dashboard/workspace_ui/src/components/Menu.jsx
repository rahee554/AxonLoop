// role=menu with arrow/Home/End navigation. Escape is handled globally and returns focus to the invoker.
import {useRef, useLayoutEffect} from 'react';
import {Icon} from './Icons.jsx';

export function Menu({label, items, x, y, onClose}) {
  const box = useRef(null);
  const enabled = () => (box.current ? [...box.current.querySelectorAll('[role^=menuitem]:not([disabled])')] : []);
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    const r = el.getBoundingClientRect();
    if (r.right > window.innerWidth - 4) el.style.left = Math.max(4, window.innerWidth - r.width - 4) + 'px';
    if (r.bottom > window.innerHeight - 4) el.style.top = Math.max(4, window.innerHeight - r.height - 4) + 'px';
    const first = enabled()[0]; if (first) first.focus();
  }, []);
  const onKeyDown = e => {
    const list = enabled(), i = list.indexOf(document.activeElement);
    let n = -1;
    if (e.key === 'ArrowDown') n = (i + 1) % list.length; else if (e.key === 'ArrowUp') n = (i - 1 + list.length) % list.length;
    else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = list.length - 1;
    else if (e.key === 'Tab') { e.preventDefault(); onClose(true); return; }
    if (n >= 0 && list[n]) { e.preventDefault(); list[n].focus(); }
  };
  const stop = e => e.stopPropagation();
  return (
    <div className="menu" role="menu" aria-label={label} ref={box} style={{left: x, top: y}} onKeyDown={onKeyDown} onClick={stop} onMouseDown={stop}>
      {items.map((it, i) => ('section' in it
        ? (it.section ? <div key={'s' + i} className="menu-section" role="presentation">{it.section}</div> : <div key={'s' + i} className="menu-sep" role="separator" />)
        : <button key={i} type="button" role={it.checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={it.checked === undefined ? undefined : !!it.checked}
          tabIndex={-1} disabled={!!it.disabled} title={it.title} onClick={() => { onClose(true); it.onSelect(); }}>
          {it.checked === undefined ? null : <span className="check" aria-hidden="true">{it.checked ? <Icon name="check" size={13} /> : null}</span>}
          {it.swatch ? <span className="swatch" data-swatch={it.swatch} aria-hidden="true" /> : it.icon ? <Icon name={it.icon} /> : null}
          {it.label}
        </button>))}
    </div>
  );
}
