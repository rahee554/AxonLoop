// Transcript scroller: auto-scrolls only within 240px of the bottom, otherwise shows a "New messages" pill.
// Scroll position is remembered per session so docking moves (remounts) do not lose it.
import {useRef, useState, useLayoutEffect, useEffect} from 'react';

const memory = {};
export function ScrollBox({memoKey, contentKey, children}) {
  const box = useRef(null), near = useRef(true), prevKey = useRef(null), prevContent = useRef(null);
  const [unseen, setUnseen] = useState(false);
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    if (prevKey.current !== memoKey) { // first mount or session switch: restore
      prevKey.current = memoKey; prevContent.current = contentKey; setUnseen(false);
      const m = memory[memoKey];
      if (m && !m.near) { el.scrollTop = m.top; near.current = false; } else { el.scrollTop = el.scrollHeight; near.current = true; }
      return;
    }
    if (prevContent.current !== contentKey) {
      prevContent.current = contentKey;
      if (near.current) el.scrollTop = el.scrollHeight; else setUnseen(true);
    }
  }, [memoKey, contentKey]);
  // Streaming text grows the column without changing contentKey: follow it while the reader is near the bottom.
  const col = useRef(null);
  useEffect(() => {
    const el = box.current, c = col.current;
    if (!el || !c || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => { if (near.current) el.scrollTop = el.scrollHeight; });
    ro.observe(c);
    return () => ro.disconnect();
  }, []);
  const onScroll = () => {
    const el = box.current; if (!el || !el.clientHeight) return;
    const n = el.scrollHeight - el.scrollTop - el.clientHeight < 240;
    near.current = n; memory[memoKey] = {top: el.scrollTop, near: n};
    if (n && unseen) setUnseen(false);
  };
  const jump = () => { const el = box.current; if (el) el.scrollTop = el.scrollHeight; near.current = true; setUnseen(false); };
  return (
    <div className="scroll-wrap">
      <div className="transcript" ref={box} onScroll={onScroll} role="region" aria-label="Conversation" tabIndex={0}>
        <div className="transcript-col" ref={col}>{children}</div>
      </div>
      {unseen ? <button type="button" className="new-pill" onClick={jump}>↓ New messages</button> : null}
    </div>
  );
}
