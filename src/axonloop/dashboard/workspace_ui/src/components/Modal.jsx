// role=dialog, aria-modal, focus trap; first [data-autofocus] or field receives focus. Escape is handled globally.
import {useRef, useEffect} from 'react';

export function Modal({title, form, wide, onClose, onSubmit, children}) {
  const box = useRef(null);
  useEffect(() => {
    const b = box.current; if (!b) return;
    const f = b.querySelector('[data-autofocus]') || b.querySelector('input:not([disabled]),select,textarea,button');
    if (f) f.focus();
  }, []);
  const onKeyDown = e => {
    if (e.key !== 'Tab') return;
    const items = [...box.current.querySelectorAll('button:not([disabled]),input:not([disabled]),select,textarea,summary,[tabindex="0"]')];
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  const Tag = form ? 'form' : 'div';
  return (
    <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <Tag ref={box} className={'dialog' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-labelledby="dialog-title" onKeyDown={onKeyDown} onSubmit={onSubmit}>
        <h3 id="dialog-title">{title}</h3>
        {children}
        <div className="actions">
          <button type="button" onClick={onClose}>{form ? 'Cancel' : 'Close'}</button>
          {form ? <button className="primary" type="submit">Save</button> : null}
        </div>
      </Tag>
    </div>
  );
}
