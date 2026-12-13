// Small, safe Markdown renderer for chat text. Produces React elements only (no innerHTML, no raw HTML pass-through):
// every character of the source ends up as a React text node, so anything unrecognised is escaped by React.
// Supported: ATX headings, **bold**/__bold__, *italic*/_italic_, ~~strike~~, `code`, fenced code (language label + copy),
// bullet / numbered / nested lists, links (http/https only, new tab, rel="noopener noreferrer"), bare https URLs,
// blockquotes, GFM tables, horizontal rules. System-injected XML-like blocks (<task-notification> etc.) become
// collapsed "System notification" cards instead of raw text.
import {useState, useMemo, Fragment} from 'react';
import {Icon} from './components/Icons.jsx';

/* ---------- system-injected markup ---------- */
export const SYSTEM_TAGS = ['task-notification', 'browser_instruction', 'system-reminder', 'system_instruction', 'output-file', 'status', 'summary', 'note',
  'result', 'usage', 'task-id', 'tool-use-id', 'command-name', 'command-message', 'command-args', 'local-command-stdout', 'local-command-stderr',
  'user-prompt-submit-hook', 'subagent_tokens', 'tool_uses', 'duration_ms', 'total_tokens'];
const TAG_ALT = SYSTEM_TAGS.map(t => t.replace(/[-_]/g, m => '\\' + m)).join('|');
const OPEN_RE = new RegExp('<(' + TAG_ALT + ')(\\s[^>]*)?>', 'i');
const ANY_TAG_RE = new RegExp('</?(?:' + TAG_ALT + ')(?:\\s[^>]*)?>', 'gi');

// Split text into [{type:'text', text}] and [{type:'system', tag, body}] segments. An unclosed system tag (e.g. a
// truncated title or a message still streaming) swallows the rest of the text, so raw markup is never shown.
export function splitSystem(text) {
  const out = [];
  let rest = String(text == null ? '' : text);
  for (let guard = 0; rest && guard < 200; guard++) {
    const m = OPEN_RE.exec(rest);
    if (!m) { out.push({type: 'text', text: rest}); break; }
    if (m.index) out.push({type: 'text', text: rest.slice(0, m.index)});
    const tag = m[1].toLowerCase(), after = rest.slice(m.index + m[0].length);
    const close = new RegExp('</' + m[1].replace(/[-_]/g, x => '\\' + x) + '\\s*>', 'i').exec(after);
    out.push({type: 'system', tag, body: close ? after.slice(0, close.index) : after, open: !close});
    rest = close ? after.slice(close.index + close[0].length) : '';
  }
  return out.filter(s => s.type === 'system' || s.text.trim());
}

// Child fields of a system block: <summary>…</summary><status>…</status> -> [['summary', '…'], …] plus leftover text.
function systemFields(body) {
  const fields = [];
  const rest = body.replace(/<([a-zA-Z][\w-]*)(?:\s[^>]*)?>([\s\S]*?)<\/\1\s*>/g, (_, k, v) => { fields.push([k.toLowerCase(), v.trim()]); return ''; });
  return {fields, rest: rest.replace(ANY_TAG_RE, '').trim()};
}
const pretty = tag => tag.replace(/[-_]+/g, ' ').replace(/^\w/, c => c.toUpperCase());

function SystemCard({tag, body, label}) {
  if (label) { // whole injected message (e.g. a context-continuation summary): title + full text, collapsed
    return (
      <details className="sys-card">
        <summary><Icon name="info" size={13} className="muted" /><span className="sys-kind">System notification</span><span className="sys-title" title={label}>{label}</span></summary>
        <div className="sys-body"><pre className="sys-pre">{body}</pre></div>
      </details>
    );
  }
  const {fields, rest} = systemFields(body);
  const summary = (fields.find(f => f[0] === 'summary') || [])[1] || '';
  const status = (fields.find(f => f[0] === 'status') || [])[1] || '';
  const firstLine = cleanLine(rest);
  const title = summary || firstLine || pretty(tag);
  return (
    <details className="sys-card">
      <summary>
        <Icon name="info" size={13} className="muted" />
        <span className="sys-kind">System notification</span>
        <span className="sys-title" title={title}>{title}</span>
        {status ? <span className={'chip ' + (/complet|ok|success/i.test(status) ? 'chip-active' : /fail|error/i.test(status) ? 'chip-other' : 'chip-idle')}>{status}</span> : null}
      </summary>
      <div className="sys-body">
        <div className="micro">&lt;{tag}&gt;</div>
        {fields.length ? (
          <dl className="sys-fields">
            {fields.map(([k, v], i) => <Fragment key={i}><dt>{pretty(k)}</dt><dd>{v.includes('\n') || v.length > 120 ? <pre className="sys-pre">{v}</pre> : v}</dd></Fragment>)}
          </dl>
        ) : null}
        {rest ? <pre className="sys-pre">{rest}</pre> : null}
      </div>
    </details>
  );
}

/* ---------- titles ---------- */
function cleanLine(text) {
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.replace(ANY_TAG_RE, '').replace(/<\/?[a-zA-Z][\w-]*(?:\s[^<>]*)?>/g, '').replace(/^\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)/, '').replace(/(\*\*|__|~~|`)/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim();
    if (line && !/^(```|-{3,}|\|)/.test(line)) return line;
  }
  return '';
}
// Whole messages injected by Claude Code rather than typed by the user (context-continuation summaries, local-command
// caveats, interruption markers). Matched at the start of the text, ignoring leading whitespace.
const INJECTED = [
  [/^This session is being continued from a previous conversation/i, 'Conversation continued from a previous session'],
  [/^Caveat: The messages below were generated by the user/i, 'Local command output'],
  [/^\[Request interrupted by user[^\]]*\]/i, 'Request interrupted'],
  [/^Another Claude session sent a message/i, 'Message from another Claude session'],
  [/^The (coordinator|supervisor|agent that launched you) sent a message/i, 'Message from the coordinating agent'],
  [/^\[SYSTEM NOTIFICATION/i, 'System notification'],
  [/^Please continue the conversation from where we left it off/i, 'Continue request'],
  [/^Base directory for this skill:/i, 'Skill instructions']
];
export function injectedKind(text) {
  const t = String(text || '').trimStart();
  const hit = INJECTED.find(([re]) => re.test(t));
  return hit ? hit[1] : null;
}
// Title = first meaningful user-typed line, with system-injected blocks and injected messages removed; '' when none.
export function cleanTitle(text, max = 80) {
  if (injectedKind(text)) return '';
  const plain = splitSystem(text).filter(s => s.type === 'text').map(s => s.text).join('\n');
  if (injectedKind(plain)) return '';
  const line = cleanLine(plain);
  return line ? (line.length > max ? line.slice(0, max - 1) + '…' : line) : '';
}
// Workspace chat title: the chat name unless it was derived from injected text, else the first real user-typed
// message, else "New chat".
export function chatTitle(session) {
  if (!session) return 'New chat';
  const fromName = cleanTitle(session.name);
  if (fromName) return fromName;
  for (const m of session.messages || []) {
    if (m.role !== 'user') continue;
    const t = cleanTitle(textOf(m.content));
    if (t) return t;
  }
  return 'New chat';
}
export const textOf = c => (typeof c === 'string' ? c : Array.isArray(c) ? c.map(x => (typeof x === 'string' ? x : x && typeof x.text === 'string' ? x.text : '')).join('\n') : c == null ? '' : JSON.stringify(c, null, 2));

/* ---------- inline ---------- */
const safeHref = u => { try { const x = new URL(u); return x.protocol === 'http:' || x.protocol === 'https:' ? x.href : null; } catch { return null; } };
const INLINE = [
  ['code', /`([^`\n]+)`/],
  ['link', /\[([^\]\n]+)\]\(\s*([^)\s]+)(?:\s+"[^"]*")?\s*\)/],
  ['url', /\bhttps?:\/\/[^\s<>()]+[^\s<>().,;:!?'"\]]/],
  ['bold', /\*\*(?=\S)([\s\S]*?\S)\*\*|__(?=\S)([\s\S]*?\S)__/],
  ['strike', /~~(?=\S)([\s\S]*?\S)~~/],
  ['em', /\*(?=[^\s*])([^*\n]*?[^\s*])\*|(?<![\w])_(?=\S)([^_\n]*?\S)_(?![\w])/]
];
export function inline(text, key = 'i') {
  const out = [];
  let rest = text, n = 0;
  while (rest) {
    let best = null;
    for (const [type, re] of INLINE) { const m = re.exec(rest); if (m && (!best || m.index < best.m.index)) best = {type, m}; }
    if (!best) { out.push(rest); break; }
    const {type, m} = best, k = key + '.' + n++;
    if (m.index) out.push(rest.slice(0, m.index));
    if (type === 'code') out.push(<code key={k} className="md-code">{m[1]}</code>);
    else if (type === 'link') { const href = safeHref(m[2]); out.push(href ? <a key={k} href={href} target="_blank" rel="noopener noreferrer" title={href}>{inline(m[1], k)}</a> : <span key={k}>{inline(m[1], k)}</span>); }
    else if (type === 'url') { const href = safeHref(m[0]); out.push(href ? <a key={k} href={href} target="_blank" rel="noopener noreferrer">{m[0]}</a> : m[0]); }
    else if (type === 'bold') out.push(<strong key={k}>{inline(m[1] || m[2], k)}</strong>);
    else if (type === 'strike') out.push(<del key={k}>{inline(m[1], k)}</del>);
    else out.push(<em key={k}>{inline(m[1] || m[2], k)}</em>);
    rest = rest.slice(m.index + m[0].length);
  }
  return out;
}

/* ---------- blocks ---------- */
const FENCE = /^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)[^\n]*$/;
const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$/;
const HR = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const cells = line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, '|'));

function CodeBlock({lang, code}) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    const done = () => { setCopied(true); setTimeout(() => setCopied(false), 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(code).then(done, () => {});
  };
  // Long output starts collapsed (first ~12 lines visible) with an Expand control; diff blocks colour +/- lines.
  const lines = code.split(/\r?\n/), long = lines.length > 16;
  const [open, setOpen] = useState(!long);
  const isDiff = /^(diff|patch)$/i.test(lang || '');
  const body = isDiff
    ? lines.map((l, i) => <span key={i} className={/^\+(?!\+\+)/.test(l) ? 'diff-add' : /^-(?!--)/.test(l) ? 'diff-del' : undefined}>{l}{i < lines.length - 1 ? '\n' : ''}</span>)
    : code;
  return (
    <div className={'md-pre' + (open ? '' : ' collapsed')}>
      <div className="md-pre-head"><span className="md-lang">{lang || 'text'}</span><span className="micro">{lines.length} lines</span><span className="spacer" />
        <button type="button" className="small md-copy" onClick={copy} title="Copy code" aria-label={copied ? 'Copied' : 'Copy code'}><Icon name={copied ? 'check' : 'copy'} size={12} /><span>{copied ? 'Copied' : 'Copy'}</span></button>
      </div>
      <pre tabIndex={0}><code>{body}</code></pre>
      {long ? <div className="md-expand"><button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Collapse' : 'Expand all ' + lines.length + ' lines'}</button></div> : null}
    </div>
  );
}

// True when a message consists only of system-injected markup (rendered as an activity event, not a user bubble).
export function isSystemOnly(text) {
  if (injectedKind(text)) return true;
  const segs = splitSystem(text);
  return segs.length > 0 && segs.every(s => s.type === 'system');
}

function blocks(src, key = 'b', depth = 0) {
  const lines = src.replace(/\r\n?/g, '\n').split('\n'), out = [];
  let i = 0, n = 0;
  const k = () => key + '.' + n++;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m;
    if ((m = FENCE.exec(line))) {
      const fence = m[1], body = [];
      i++;
      while (i < lines.length && !new RegExp('^\\s{0,3}' + fence[0] + '{' + fence.length + ',}\\s*$').test(lines[i])) body.push(lines[i++]);
      i++;
      out.push(<CodeBlock key={k()} lang={m[2]} code={body.join('\n')} />);
      continue;
    }
    if ((m = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) { const H = 'h' + Math.min(6, m[1].length + 2); out.push(<H key={k()} className="md-h">{inline(m[2], key + 'h' + n)}</H>); i++; continue; }
    if (HR.test(line)) { out.push(<hr key={k()} className="md-hr" />); i++; continue; }
    if (/^\s{0,3}>/.test(line) && depth < 6) {
      const body = [];
      while (i < lines.length && lines[i].trim() && /^\s{0,3}>/.test(lines[i])) body.push(lines[i++].replace(/^\s{0,3}>\s?/, ''));
      out.push(<blockquote key={k()} className="md-quote">{blocks(body.join('\n'), key + 'q' + n, depth + 1)}</blockquote>);
      continue;
    }
    if (line.includes('|') && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes('-')) {
      const head = cells(line), align = cells(lines[i + 1]).map(c => (/^:-+:$/.test(c) ? 'center' : /-+:$/.test(c) ? 'right' : undefined)), rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) rows.push(cells(lines[i++]));
      const tk = key + 't' + n;
      out.push(
        <div key={k()} className="md-table-wrap"><table className="md-table">
          <thead><tr>{head.map((c, j) => <th key={j} style={align[j] ? {textAlign: align[j]} : undefined}>{inline(c, tk + 'h' + j)}</th>)}</tr></thead>
          <tbody>{rows.map((r, ri) => <tr key={ri}>{head.map((_, j) => <td key={j} style={align[j] ? {textAlign: align[j]} : undefined}>{inline(r[j] || '', tk + ri + '.' + j)}</td>)}</tr>)}</tbody>
        </table></div>
      );
      continue;
    }
    if ((m = LIST.exec(line)) && depth < 8) {
      const base = m[1].length, ordered = /\d/.test(m[2]), start = ordered ? parseInt(m[2], 10) : 1, items = [];
      while (i < lines.length) {
        const l = lines[i], lm = LIST.exec(l);
        if (lm && lm[1].length === base && /\d/.test(lm[2]) === ordered) { items.push([lm[3]]); i++; continue; }
        if (!l.trim()) { // blank line: list continues only if the next non-blank line belongs to it
          let j = i + 1; while (j < lines.length && !lines[j].trim()) j++;
          const nm = j < lines.length && LIST.exec(lines[j]);
          if (j < lines.length && ((nm && nm[1].length >= base) || /^\s+/.test(lines[j]) && (lines[j].match(/^\s*/)[0].length > base))) { items[items.length - 1].push(''); i++; continue; }
          break;
        }
        const indent = l.match(/^\s*/)[0].length;
        if (indent > base || (lm && lm[1].length > base)) { items[items.length - 1].push(l.slice(Math.min(indent, base + 2 + (ordered ? 1 : 0)))); i++; continue; }
        if (!lm && indent <= base && items.length && !FENCE.test(l) && !/^\s{0,3}(#|>)/.test(l)) { items[items.length - 1].push(l.trim()); i++; continue; } // lazy continuation
        break;
      }
      const L = ordered ? 'ol' : 'ul', lk = key + 'l' + n;
      out.push(
        <L key={k()} className="md-list" start={ordered && start !== 1 ? start : undefined}>
          {items.map((it, j) => {
            const [first, ...more] = it, sub = more.join('\n');
            return <li key={j}>{inline(first, lk + j)}{sub.trim() ? blocks(sub, lk + j + 's', depth + 1) : null}</li>;
          })}
        </L>
      );
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !FENCE.test(lines[i]) && !/^\s{0,3}(#{1,6}\s|>)/.test(lines[i]) && !HR.test(lines[i])
      && !(para.length && LIST.exec(lines[i])) && !(lines[i].includes('|') && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes('-'))) para.push(lines[i++]);
    if (!para.length) para.push(lines[i++]); // safety: always consume
    const pk = key + 'p' + n;
    out.push(<p key={k()} className="md-p">{para.flatMap((l, j) => (j ? [<br key={'br' + j} />, ...inline(l, pk + j)] : inline(l, pk + j)))}</p>);
  }
  return out;
}

// Full message renderer: system cards + markdown. Memoised on the text.
export function Markdown({text}) {
  const content = useMemo(() => (injectedKind(text) ? [<SystemCard key="inj" tag="injected" label={injectedKind(text)} body={String(text)} />] : splitSystem(text).map((seg, i) => (seg.type === 'system'
    ? <SystemCard key={'s' + i} tag={seg.tag} body={seg.body} />
    : <Fragment key={'t' + i}>{blocks(seg.text, 'm' + i)}</Fragment>))), [text]);
  return <div className="md">{content}</div>;
}
