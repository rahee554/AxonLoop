// Safe Markdown for chat replies. It builds React elements from plain text and never uses raw HTML or links:
// every character from the transcript is rendered as text. Supported: fenced code, headings, lists, quotes,
// paragraphs, `inline code`, **bold**, *italic*.

function inline(text) {
  const out = [];
  const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\n]+\*)/g;
  let last = 0, m, i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t[0] === '`') out.push(<code key={i++}>{t.slice(1, -1)}</code>);
    else if (t.startsWith('**')) out.push(<strong key={i++}>{t.slice(2, -2)}</strong>);
    else out.push(<em key={i++}>{t.slice(1, -1)}</em>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({text}) {
  const lines = String(text || '').replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let para = [], list = null, fence = null;
  const flushPara = () => { if (para.length) { blocks.push({t: 'p', lines: para}); para = []; } };
  const flushList = () => { if (list) { blocks.push(list); list = null; } };
  for (const line of lines) {
    if (fence !== null) {
      if (line.startsWith('```')) { blocks.push({t: 'code', text: fence.join('\n')}); fence = null; }
      else fence.push(line);
      continue;
    }
    if (line.startsWith('```')) { flushPara(); flushList(); fence = []; continue; }
    const h = line.match(/^(#{1,4}) (.*)$/);
    const ul = line.match(/^\s*[-*] (.*)$/), ol = line.match(/^\s*\d+\. (.*)$/), q = line.match(/^> ?(.*)$/);
    if (h) { flushPara(); flushList(); blocks.push({t: 'h', level: h[1].length, text: h[2]}); continue; }
    if (ul || ol) {
      flushPara();
      const kind = ul ? 'ul' : 'ol';
      if (!list || list.kind !== kind) { flushList(); list = {t: 'list', kind, items: []}; }
      list.items.push((ul || ol)[1]);
      continue;
    }
    if (q) { flushPara(); flushList(); blocks.push({t: 'quote', text: q[1]}); continue; }
    if (!line.trim()) { flushPara(); flushList(); continue; }
    flushList();
    para.push(line);
  }
  if (fence !== null) blocks.push({t: 'code', text: fence.join('\n')}); // unclosed fence while streaming
  flushPara(); flushList();

  return (
    <div className="md">
      {blocks.map((b, i) => {
        if (b.t === 'code') return <pre key={i} className="mdcode"><code>{b.text}</code></pre>;
        if (b.t === 'h') { const H = 'h' + Math.min(6, b.level + 1); return <H key={i}>{inline(b.text)}</H>; }
        if (b.t === 'quote') return <blockquote key={i}>{inline(b.text)}</blockquote>;
        if (b.t === 'list') {
          const L = b.kind === 'ol' ? 'ol' : 'ul';
          return <L key={i} className="mdlist">{b.items.map((it, j) => <li key={j}>{inline(it)}</li>)}</L>;
        }
        return <p key={i}>{b.lines.map((l, j) => <span key={j}>{inline(l)}{j < b.lines.length - 1 ? <br /> : null}</span>)}</p>;
      })}
    </div>
  );
}
