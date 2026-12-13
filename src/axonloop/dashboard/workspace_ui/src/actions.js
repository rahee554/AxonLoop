// UI actions: selection, data mutations through the HTTP API, docking, drawers, menus, dialogs, drag and drop, keyboard.
import {deselectTranscript, openTranscript, closeTranscript} from './transcripts.js';
import {sessionTabMeta, agentTabMeta, subagentsOf} from './discovered.js';
import {store, applySnapshot, termStore, termLoadState, termLoadStart, termLoadDone, termLoadFailed, termClear} from './store.js';
import {api} from './api.js';
import {P, PANEL_IDS, ZONES, HOME, DEFAULT_SIZES, LAYOUT_KEY, own, clone, put, clamp, upsert, byRecency, isConnected, later} from './util.js';
import {buildPreset, findPanel, findGroup, removePanel, insertGroup, stackInto, defaultWeight} from './layout/model.js';
import {computeView, zoneOf} from './layout/view.js';

const S = () => store.get();
const set = store.set;
const rt = {dragPanel: null, lastGroup: null, menuInvoker: null, dialogInvoker: null, drawerInvoker: null, preTermFocus: null, toastTimer: null};
export const view = () => computeView(S());
export const update = patch => set(patch); // plain UI state (filters, previews, composer options)
export const currentLayout = () => S().layout;

/* ---------- feedback */
export function notify(message) { set({toast: String(message)}); clearTimeout(rt.toastTimer); rt.toastTimer = setTimeout(() => set({toast: ''}), 4500); }
export async function act(fn) { try { return await fn(); } catch (e) { notify(e.message); } }

/* ---------- selection */
export const project = () => S().data.projects.find(p => p.id === S().selectedProject);
export const session = () => S().data.sessions.find(s => s.id === S().selectedSession);
export const terminal = () => S().data.terminals.find(t => t.id === S().selectedTerminal);
function select(patch) {
  const prev = S();
  set(patch);
  const s = S();
  if (prev.selectedProject !== s.selectedProject) { put('cw-project', s.selectedProject); set({relative: '', filePreview: null}); loadFiles(''); }
  if (prev.selectedSession !== s.selectedSession) {
    put('cw-session', s.selectedSession);
    const x = session(); if (x) set({model: x.model, effort: x.effort});
    if (s.selectedSession && Array.isArray(s.openChats) && !s.openChats.includes(s.selectedSession)) setOpenChats([...s.openChats, s.selectedSession]);
  }
  if (prev.selectedTerminal !== s.selectedTerminal) put('cw-terminal', s.selectedTerminal);
}
export function selectProject(p) {
  const d = S().data;
  const s = d.sessions.filter(x => x.projectId === p.id && !x.archived).sort(byRecency)[0], t = d.terminals.find(x => x.projectId === p.id);
  select({selectedProject: p.id, selectedSession: s ? s.id : null, selectedTerminal: t ? t.id : null});
}
export function selectSession(s) {
  const d = S().data, cur = terminal();
  const t = d.terminals.find(x => x.sessionId === s.id) || (cur && cur.projectId === s.projectId ? cur : d.terminals.find(x => x.projectId === s.projectId));
  deselectTranscript();
  select({selectedProject: s.projectId, selectedSession: s.id, selectedTerminal: t ? t.id : null});
  reveal('chat');
}
export function selectTerminal(t, focus) {
  const d = S().data, current = session();
  const s = d.sessions.find(x => x.id === t.sessionId) || (current && current.projectId === t.projectId ? current : d.sessions.find(x => x.projectId === t.projectId));
  select({selectedProject: t.projectId, selectedSession: s ? s.id : null, selectedTerminal: t.id});
  reveal('terminal');
  if (focus !== false) focusTerminalSoon();
}
export function setOpenChats(list) { const v = list.slice(-12); put('cw-open-chats', v); set({openChats: v}); }
export function closeChat(id) {
  const s = S(), list = (s.openChats || []).filter(x => x !== id);
  setOpenChats(list);
  if (s.selectedSession === id) { const next = s.data.sessions.find(x => list.includes(x.id) && x.projectId === s.selectedProject); select({selectedSession: next ? next.id : null}); }
}
export function collapse(key) { const c = {...S().collapsed, [key]: !S().collapsed[key]}; put('cw-collapse', c); set({collapsed: c}); }
// Open a discovered main session or subagent as a read-only, live transcript tab.
export function openDiscoveredTranscript(x) { // x: normalised session (discovered.js normSession) or agent (normAgent)
  if (!x || !x.transcriptId) { notify('This transcript cannot be opened: the server did not provide a transcript id.'); return; }
  openTranscript(x.kind === 'subagent' ? agentTabMeta(x) : sessionTabMeta(x));
  reveal('chat');
}
// Status bar: list running subagents (discovery) and running workspace chats; selecting one opens it.
export function agentsMenu(e) {
  const d = S().data, agents = subagentsOf(d.discovered).filter(a => a.state === 'active' || a.state === 'running');
  const chats = d.sessions.filter(x => x.status === 'running');
  const items = [{section: 'Subagents (discovered)'}];
  if (agents.length) for (const a of agents.slice(0, 30)) items.push({label: a.title + ' — ' + a.parentTitle, icon: 'agent', title: 'Open read-only transcript', onSelect: () => openDiscoveredTranscript(a)});
  else items.push({label: 'No active subagents reported', disabled: true, onSelect: () => {}});
  items.push({section: 'Running workspace chats'});
  if (chats.length) for (const x of chats) items.push({label: x.name || 'Chat', icon: 'chat', onSelect: () => selectSession(x)});
  else items.push({label: 'None', disabled: true, onSelect: () => {}});
  openMenu(e, 'Running agents', items);
}
/* ---------- project panel, session rename/delete, bash kill (modals live in components/ProjectPanel.jsx) */
export const openProjectPanel = p => set({projectPanel: p.id});
export const closeProjectPanel = () => set({projectPanel: null});
export const closeSessionOp = () => set({sessionOp: null});
export const closeBashOp = () => set({bashOp: null});
// Re-read the server snapshot after a mutation; failures are ignored (the next socket event refreshes anyway).
async function refreshState() { try { const d = await api('state'); if (d && Array.isArray(d.projects)) applySnapshot(d); } catch { /* next event */ } }
export async function renameTranscript(id, title) {
  const r = await api('transcript/rename', {id, title: String(title || '').trim()});
  if (r && r.error) throw Error(r.error);
  await refreshState();
  return r;
}
export async function deleteTranscript(id) {
  const r = await api('transcript/delete', {id, confirm: true});
  if (r && r.error) throw Error(r.error);
  closeTranscript(id);
  await refreshState();
  notify('Session moved to the workspace trash' + (r && r.moved_to ? ': ' + r.moved_to : '.'));
  return r;
}
export const openRename = x => x && x.transcriptId ? set({sessionOp: {kind: 'rename', id: x.transcriptId, title: x.claudeTitle != null && x.title !== x.claudeTitle ? x.title : '', original: x.claudeTitle || '', name: x.title}}) : notify('This session has no transcript id.');
export const openDelete = x => x && x.transcriptId ? set({sessionOp: {kind: 'delete', id: x.transcriptId, name: x.title}}) : notify('This session has no transcript id.');
export function transcriptMenu(e, x) {
  openMenu(e, 'Session actions', [
    {label: 'Open', icon: 'history', onSelect: () => openDiscoveredTranscript(x)},
    {label: 'Rename', icon: 'rename', onSelect: () => openRename(x)},
    {label: 'Delete', icon: 'clear', onSelect: () => openDelete(x)}]);
}
export const openBashKill = (x, c, index) => set({bashOp: {id: x.transcriptId, index, command: c.command}});
export function setCollapsed(key, value) { const c = {...S().collapsed, [key]: !!value}; put('cw-collapse', c); set({collapsed: c}); }
// From the Sessions panel: expand the discovered project in the Projects tree and scroll its row into view.
export function revealDiscovered(folder) {
  const c = {...S().collapsed, 'disc:projects': false, ['dpopen:' + folder]: true};
  put('cw-collapse', c); set({collapsed: c});
  reveal('projects');
  later(() => { const el = [...document.querySelectorAll('.disc-project')].find(r => r.dataset.folder === folder); if (el) { el.scrollIntoView({block: 'nearest'}); el.focus({preventScroll: true}); } });
}

/* ---------- files, xterm, resources */
export async function loadFiles(relative) {
  if (relative === undefined) relative = S().relative;
  const p = project();
  if (!p) { set({files: [], filePreview: null}); return; }
  await act(async () => {
    const r = await api('files?projectId=' + encodeURIComponent(p.id) + '&relative=' + encodeURIComponent(relative));
    if (S().selectedProject !== p.id) return;
    if (r.entries) set({files: r.entries, relative, filePreview: null}); else set({filePreview: {name: relative, content: r.content}});
  });
}
let xtermRequested = false;
export function loadXterm() { // optional PTY renderer served by the local server from node_modules
  if (xtermRequested || window.Terminal || !S().data.capabilities.xterm) return;
  xtermRequested = true;
  const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = '/xterm.css'; document.head.appendChild(link);
  const script = document.createElement('script'); script.src = '/xterm.js'; script.onload = () => set({xtermReady: true}); document.head.appendChild(script);
}
export async function refreshResources() { try { const d = await api('state'); set(s => ({data: {...s.data, resources: d.resources || {}}})); } catch { /* next poll */ } }
export function panelShown(id) { const v = view(); return ZONES.some(z => v.shown[z] && v.zones[z].groups.some(g => g.active === id)); }

/* ---------- layout */
function mutate(fn, custom) { // custom !== false: arrangement changed, preset becomes Custom
  const l = clone(S().layout); fn(l); if (custom !== false) l.preset = 'custom'; put(LAYOUT_KEY, l); set({layout: l});
}
export function commitLayout(custom) { const l = {...S().layout}; if (custom) l.preset = 'custom'; put(LAYOUT_KEY, l); set({layout: l}); }
export function setSize(z, v) { const l = S().layout; set({layout: {...l, sizes: {...l.sizes, [z]: Math.round(v)}}}); }
export function setWeights(a, b, total, frac) {
  const l = S().layout, zones = {};
  for (const z of ZONES) zones[z] = {...l.zones[z], groups: l.zones[z].groups.map(g => (g.id === a ? {...g, weight: total * frac} : g.id === b ? {...g, weight: total * (1 - frac)} : g))};
  set({layout: {...l, zones}});
}
export function resetWeights(a, b) { mutate(l => { for (const id of [a, b]) { const x = findGroup(l, id); if (x) x.g.weight = defaultWeight(x.g.panels); } }); }
export function applyPreset(name) {
  const s = S(), cur = s.layout; let next;
  if (name === 'custom') { if (!cur.saved) return; next = {...clone(cur), ...clone(cur.saved), preset: 'custom', saved: null}; }
  else {
    next = {...clone(cur), ...buildPreset(name, s.vw), preset: name};
    if (cur.preset === 'custom') next.saved = {zones: clone(cur.zones), sizes: clone(cur.sizes), closed: clone(cur.closed)};
  }
  put(LAYOUT_KEY, next); set({layout: next, max: null, drawer: null});
}
export const activate = (groupId, id) => mutate(l => { const f = findGroup(l, groupId); if (f) f.g.active = id; }, false);
export function hide(id) {
  const f = findPanel(S().layout, id);
  if (f && S().max === f.g.id && f.g.panels.length === 1) set({max: null});
  mutate(l => removePanel(l, id));
}
export function showInCenter(id) { mutate(l => insertGroup(l, id, 'center', null)); }
export function reveal(id, opts = {}) { // ensure visible + active; opens a closed zone or a drawer
  if (!findPanel(S().layout, id)) mutate(l => { const z = l.lastZone[id] || HOME[id]; insertGroup(l, id, z, null); l.closed[z] = false; });
  else mutate(l => { const f = findPanel(l, id); f.g.active = id; l.closed[f.z] = false; }, false);
  const v = view(), z = zoneOf(v, id);
  if (S().max && v.maxZone !== z) set({max: null});
  if (z && v.drawers[z]) { if (S().drawer !== z) openDrawer(z, opts.invoker, opts.focus); }
  else if (S().drawer) closeDrawer(false);
}
export function railToggle(id, e) {
  const invoker = e && e.currentTarget, l = S().layout, f = findPanel(l, id);
  if (!f) return reveal(id, {invoker, focus: true});
  const v = view(), z = zoneOf(v, id);
  if (v.drawers[z]) {
    if (S().drawer === z && f.g.active === id) closeDrawer(true);
    else { activate(f.g.id, id); openDrawer(z, invoker, true); }
  } else if (z !== 'center' && l.closed[z]) mutate(m => { m.closed[z] = false; findPanel(m, id).g.active = id; }, false);
  else if (f.g.active !== id) activate(f.g.id, id);
  else hide(id);
}
export function toggleZone(z) {
  const v = view();
  if (v.drawers[z]) { if (S().drawer === z) closeDrawer(true); else if (v.zones[z].groups.length) openDrawer(z, document.activeElement, true); return; }
  mutate(l => { l.closed[z] = !l.closed[z]; }, false);
}
export function openDrawer(z, invoker, focus) {
  rt.drawerInvoker = invoker || document.activeElement;
  set({drawer: z});
  if (focus !== false) later(() => focusZone(z));
}
export function closeDrawer(restore) {
  if (!S().drawer) return;
  set({drawer: null});
  if (restore && isConnected(rt.drawerInvoker)) rt.drawerInvoker.focus();
  rt.drawerInvoker = null;
}
export const toggleMax = groupId => set(s => ({max: s.max === groupId ? null : groupId, drawer: null}));
export function onResize() { set({vw: window.innerWidth, vh: window.innerHeight}); const v = view(); if (S().drawer && !v.drawers[S().drawer]) set({drawer: null}); }

/* ---------- focus */
export function focusZone(z) {
  const zone = document.querySelector('.zone[data-zone=' + z + ']'); if (!zone) return;
  const g = [...zone.querySelectorAll('.group')].find(x => x.offsetParent !== null); if (!g) return;
  const t = g.querySelector('.panel-body [data-autofocus], .panel-body .xterm-helper-textarea') || g.querySelector('[role=tab][aria-selected=true]');
  if (t) t.focus();
}
export function focusTerminalSoon() { // retries briefly: a new PTY terminal mounts xterm only after the server reports its kind
  let tries = 0;
  const attempt = () => {
    const g = document.querySelector('.group[data-panel=terminal]');
    const t = g && (g.querySelector('.xterm-helper-textarea') || g.querySelector('[data-autofocus]:not([disabled])'));
    if (t) t.focus(); else if (++tries < 60) setTimeout(attempt, 75);
  };
  setTimeout(attempt, 30);
}
function cycleZone(dir) {
  const v = view(), order = ZONES.filter(z => v.shown[z] && v.zones[z].groups.length);
  if (!order.length) return;
  const a = document.activeElement, cur = a && a.closest ? a.closest('.zone') : null, ci = cur ? order.indexOf(cur.getAttribute('data-zone')) : -1;
  focusZone(order[ci < 0 ? (dir > 0 ? 0 : order.length - 1) : (ci + dir + order.length) % order.length]);
}
export const noteGroupFocus = id => { rt.lastGroup = id; };

/* ---------- menus and dialogs */
export function closeMenu(restore) { set({menu: null}); if (restore && isConnected(rt.menuInvoker)) rt.menuInvoker.focus(); }
export function openMenu(e, label, items) {
  e.preventDefault(); e.stopPropagation();
  const el = e.currentTarget; rt.menuInvoker = el;
  const r = el.getBoundingClientRect(), fromPointer = e.type === 'contextmenu' && e.clientX;
  set({menu: {label, items, x: fromPointer ? e.clientX : r.left, y: fromPointer ? e.clientY : r.bottom + 2}});
}
export function openDialog(d) { if (!S().dialog) rt.dialogInvoker = document.activeElement; set({dialog: d, menu: null}); }
export function closeDialog() { set({dialog: null}); if (isConnected(rt.dialogInvoker)) rt.dialogInvoker.focus(); rt.dialogInvoker = null; }
export const setDialog = patch => set(s => ({dialog: {...s.dialog, ...patch}}));
export function openSearch() { openDialog({type: 'search'}); set({query: ''}); }

/* ---------- workspace records */
export const newProject = (path = '') => openDialog({type: 'project', path, name: ''});
export function newSession(p) { p = p || project(); if (!p) return newProject(); openDialog({type: 'session', projectId: p.id, name: 'New chat', model: 'sonnet', effort: 'medium'}); }
export function newTerminal(p, s) { p = p || project(); if (!p) return newProject(); openDialog({type: 'terminal', projectId: p.id, sessionId: s ? s.id : null, name: s ? 'Session terminal' : 'Terminal', shell: '', relative: ''}); }
export const rename = (kind, x) => openDialog({type: 'rename', kind, id: x.id, name: x.name});
export const info = p => act(async () => openDialog({type: 'info', project: p, info: await api('project-info?projectId=' + encodeURIComponent(p.id))}));
export const nativeHistory = p => act(async () => openDialog({type: 'history', project: p, items: await api('history?projectId=' + encodeURIComponent(p.id))}));
export async function registerProject(path, name) {
  const p = await api('projects', {path, name: name || undefined});
  set(s => ({data: {...s.data, projects: upsert(s.data.projects, p)}}));
  select({selectedProject: p.id, selectedSession: null});
  return p;
}
export async function submitDialog(e) {
  e.preventDefault();
  const d = S().dialog;
  await act(async () => {
    if (d.type === 'project') await registerProject(d.path, d.name);
    if (d.type === 'session') { const s = await api('sessions', d); set(x => ({data: {...x.data, sessions: upsert(x.data.sessions, s)}})); selectSession(s); }
    if (d.type === 'terminal') { // send only the fields the server accepts; an empty shell means "server default" and is omitted
      const body = {type: d.type, projectId: d.projectId, sessionId: d.sessionId || null, name: d.name, relative: d.relative || ''};
      if (d.shell) body.shell = d.shell;
      const t = await api('terminals', body); set(s => ({data: {...s.data, terminals: upsert(s.data.terminals, t)}})); rt.dialogInvoker = null; selectTerminal(t); }
    if (d.type === 'rename') await api('rename', d);
    closeDialog();
  });
}
export async function importHistory(projectId, item) {
  await act(async () => {
    const s = await api('sessions', {projectId, nativeId: item.sessionId, name: String(item.summary || 'Imported chat').slice(0, 120)});
    set(y => ({data: {...y.data, sessions: upsert(y.data.sessions, s)}})); closeDialog(); selectSession(s);
  });
}
export async function send() {
  const s = session(), text = (s && S().drafts[s.id]) || '';
  if (!s || s.archived || !text.trim()) return;
  await act(async () => {
    await api('message', {sessionId: s.id, text, model: S().model, effort: S().effort});
    const drafts = {...S().drafts, [s.id]: ''}; put('cw-drafts', drafts); set({drafts});
  });
}
export function draft(v) { const s = session(); if (!s) return; const drafts = {...S().drafts, [s.id]: v}; put('cw-drafts', drafts); set({drafts}); }
export const interrupt = s => act(() => api('interrupt', {sessionId: s.id}));
export const answerApproval = (id, allow) => act(() => api('approval', {id, allow}));
export const archive = s => act(() => api('archive', {sessionId: s.id, archived: !s.archived}));
export const terminalCall = (route, t) => act(async () => { await api(route, {id: t.id}); if (route === 'terminal-clear') termClear(t.id); });
// Fetch a terminal's in-memory output once (server keeps it out of snapshots); live bytes then arrive as terminal-data.
export async function loadTerminalOutput(id) {
  if (!id || termLoadState(id)) return;
  termLoadStart(id);
  try { const r = await api('terminal-output?id=' + encodeURIComponent(id)); termLoadDone(id, typeof (r && r.output) === 'string' ? r.output : ''); }
  catch (e) { termLoadFailed(id); notify('Terminal output unavailable: ' + e.message); }
}
export const terminalInput = (t, data) => act(() => api('terminal-input', {id: t.id, data}));
export const terminalResize = (t, cols, rows) => act(() => api('terminal-resize', {id: t.id, cols, rows}));
export function exportTerminal(t) { // client-side text download; output never leaves the machine
  const a = document.createElement('a'), url = URL.createObjectURL(new Blob([termStore.get()[t.id] || ''], {type: 'text/plain'}));
  a.href = url; a.download = String(t.name || 'terminal').replace(/[^\w.-]+/g, '_').slice(0, 80) + '.txt';
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function projectMenu(e, p) {
  openMenu(e, 'Project actions', [
    {label: 'New chat', icon: 'chat', onSelect: () => newSession(p)}, {label: 'New terminal', icon: 'terminal', onSelect: () => newTerminal(p)},
    {label: 'Project details', icon: 'inspector', onSelect: () => info(p)}, {label: 'Import Claude history', icon: 'history', onSelect: () => nativeHistory(p)},
    {label: 'Rename', icon: 'rename', onSelect: () => rename('projects', p)}]);
}
export function sessionMenu(e, s) {
  const p = S().data.projects.find(x => x.id === s.projectId);
  openMenu(e, 'Chat actions', [
    {label: 'Open', icon: 'chat', onSelect: () => selectSession(s)}, {label: 'New session terminal', icon: 'terminal', onSelect: () => newTerminal(p, s)},
    {label: 'Rename', icon: 'rename', onSelect: () => rename('sessions', s)}, {label: s.archived ? 'Restore' : 'Archive', icon: 'archive', onSelect: () => archive(s)}]);
}
export function terminalMenu(e, t) {
  openMenu(e, 'Terminal actions', [
    {label: t.status === 'closed' ? 'Start' : 'Stop', icon: t.status === 'closed' ? 'play' : 'stop', onSelect: () => terminalCall(t.status === 'closed' ? 'terminal-start' : 'terminal-stop', t)},
    {label: 'Rename', icon: 'rename', onSelect: () => rename('terminals', t)},
    {label: 'Mark idle', icon: 'idle', title: 'Manual status; idle detection is a heuristic', onSelect: () => terminalCall('terminal-idle', t)},
    {label: 'Clear output', icon: 'clear', onSelect: () => terminalCall('terminal-clear', t)}, {label: 'Export output', icon: 'download', onSelect: () => exportTerminal(t)}]);
}
export function panelMenu(e, g, z) {
  const s = S(), id = g.active, items = [{section: 'Move ' + P[id][1] + ' to'}];
  for (const zz of ZONES) items.push({label: 'Move to ' + zz, icon: zz, disabled: zz === z && g.panels.length === 1, onSelect: () => dropTo(id, {kind: 'zone', zone: zz, before: null})});
  const others = PANEL_IDS.filter(p => p !== id && !g.panels.includes(p) && findPanel(s.layout, p));
  if (others.length) { items.push({section: 'Stack with'}); others.forEach(p => items.push({label: P[p][1], icon: P[p][0], onSelect: () => mutate(l => { const f = findPanel(l, p); stackInto(l, id, f.g.id, f.g.panels.length); })})); }
  items.push({section: 'Panel'});
  items.push({label: 'Unstack', icon: 'unstack', disabled: g.panels.length < 2, onSelect: () => mutate(l => { const f = findPanel(l, id), next = l.zones[f.z].groups[f.gi + 1]; insertGroup(l, id, f.z, next ? next.id : null); })});
  items.push({label: s.max === g.id ? 'Restore' : 'Maximize', icon: s.max === g.id ? 'restore' : 'maximize', onSelect: () => toggleMax(g.id)});
  items.push({label: 'Hide', icon: 'hide', onSelect: () => hide(id)});
  openMenu(e, P[id][1] + ' panel actions', items);
}

/* ---------- drag and drop docking (HTML5 DnD; only our own tab drags are accepted) */
export function dragStart(e, p) {
  e.dataTransfer.setData('text/plain', p); e.dataTransfer.effectAllowed = 'move'; rt.dragPanel = p;
  later(() => { if (rt.dragPanel === p) set({drag: {panel: p, target: null}}); }); // never mutate the DOM inside dragstart
}
export function endDrag() { if (rt.dragPanel || S().drag) { rt.dragPanel = null; set({drag: null}); } }
export function setTarget(t) { const cur = S().drag && S().drag.target; if (JSON.stringify(cur) !== JSON.stringify(t)) set({drag: {panel: rt.dragPanel, target: t}}); }
const accepting = () => !!rt.dragPanel && !S().max;
function zoneTarget(e, z) {
  const el = e.currentTarget, row = view().zones[z].dir === 'row', zr = el.getBoundingClientRect(), pos = row ? e.clientX : e.clientY;
  const groups = [...el.children].filter(c => c.classList.contains('group') && c.offsetParent !== null);
  let i = groups.length;
  for (let j = 0; j < groups.length; j++) { const r = groups[j].getBoundingClientRect(); if (pos < (row ? (r.left + r.right) / 2 : (r.top + r.bottom) / 2)) { i = j; break; } }
  let off = 0;
  if (groups.length) { const r = groups[Math.min(i, groups.length - 1)].getBoundingClientRect(); off = i < groups.length ? (row ? r.left - zr.left : r.top - zr.top) : (row ? r.right - zr.left : r.bottom - zr.top); }
  return {kind: 'zone', zone: z, before: i < groups.length ? groups[i].getAttribute('data-gid') : null, off: Math.round(off), row};
}
function tabTarget(e, g) {
  if (g.panels.length === 1 && g.panels[0] === rt.dragPanel) return null;
  const strip = e.currentTarget.querySelector('.tabs'), tabs = [...strip.querySelectorAll('[role=tab]')], sr = strip.getBoundingClientRect();
  let i = tabs.length;
  for (let j = 0; j < tabs.length; j++) { const r = tabs[j].getBoundingClientRect(); if (e.clientX < (r.left + r.right) / 2) { i = j; break; } }
  const r = tabs.length ? tabs[Math.min(i, tabs.length - 1)].getBoundingClientRect() : sr;
  return {kind: 'stack', group: g.id, index: i, off: Math.round((i < tabs.length ? r.left : r.right) - sr.left + strip.scrollLeft)};
}
export function zoneDragOver(e, z) { if (!accepting()) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setTarget(zoneTarget(e, z)); }
export function zoneDrop(e, z) { if (!accepting()) return; e.preventDefault(); const p = rt.dragPanel, t = zoneTarget(e, z); endDrag(); dropTo(p, t); }
export function tabsDragOver(e, g) { if (!accepting()) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'move'; setTarget(tabTarget(e, g)); }
export function tabsDrop(e, g) { if (!accepting()) return; e.preventDefault(); e.stopPropagation(); const p = rt.dragPanel, t = tabTarget(e, g); endDrag(); dropTo(p, t); }
export function edgeDragOver(e, z) { if (!rt.dragPanel) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setTarget({kind: 'zone', zone: z, before: null, off: 0, edge: true}); }
export function edgeDrop(e, z) { if (!rt.dragPanel) return; e.preventDefault(); const p = rt.dragPanel; endDrag(); dropTo(p, {kind: 'zone', zone: z, before: null}); }
export function dropTo(p, t) {
  if (!t || !own(P, p)) return;
  if (t.kind === 'stack') mutate(l => stackInto(l, p, t.group, t.index));
  else { mutate(l => { insertGroup(l, p, t.zone, t.before); l.closed[t.zone] = false; }); if (view().drawers[t.zone]) openDrawer(t.zone, null, false); }
}
export function tabsKey(e, g) {
  const tabs = [...e.currentTarget.querySelectorAll('[role=tab]')], i = tabs.indexOf(document.activeElement);
  if (i < 0) return;
  const id = g.panels[i];
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === 'PageUp' || e.key === 'PageDown')) {
    e.preventDefault();
    const to = e.key === 'PageUp' ? i - 1 : i + 2;
    if (to < 0 || to > g.panels.length) return;
    mutate(l => stackInto(l, id, g.id, to));
    later(() => { const el = document.getElementById('tab-' + g.id + '-' + id); if (el) el.focus(); });
    return;
  }
  let n = -1;
  if (e.key === 'ArrowRight') n = (i + 1) % tabs.length; else if (e.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length;
  else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = tabs.length - 1;
  if (n >= 0) { e.preventDefault(); tabs[n].focus(); }
}
export const zoneSizeRange = (z, v) => {
  if (z === 'bottom') return {min: 120, max: Math.max(120, v.bmax)};
  const other = z === 'left' ? 'right' : 'left', otherW = v.docked(other) ? v.size[other] + 4 : 0;
  return {min: v.mins[z], max: Math.max(v.mins[z], Math.min(0.4 * S().vw, v.ws - otherW - 4 - 420))};
};
export const resetZoneSize = z => { setSize(z, DEFAULT_SIZES[z]); commitLayout(true); };

/* ---------- global keyboard (capture phase, so it runs before xterm and inputs) */
export function onGlobalKey(e) {
  const a = document.activeElement, inTerm = !!(a && a.closest && a.closest('.term'));
  const mod = e.ctrlKey || e.metaKey, s = S();
  if (e.key === 'F6' && !mod) { e.preventDefault(); cycleZone(e.shiftKey ? -1 : 1); return; }
  if (mod && e.code === 'Backquote') {
    e.preventDefault();
    if (inTerm) { const back = isConnected(rt.preTermFocus) ? rt.preTermFocus : document.querySelector('.composer textarea'); if (back) back.focus(); }
    else { rt.preTermFocus = a; reveal('terminal', {focus: false}); focusTerminalSoon(); }
    return;
  }
  if (inTerm) return; // shells own Ctrl+K, Ctrl+C, Escape, Ctrl+B, Ctrl+J
  if (e.key === 'Escape') {
    if (s.menu) { e.preventDefault(); closeMenu(true); }
    else if (s.dialog) { e.preventDefault(); closeDialog(); }
    else if (s.drawer) { e.preventDefault(); closeDrawer(true); }
    else if (s.max) { e.preventDefault(); set({max: null}); }
    return;
  }
  if (!mod || s.dialog) return;
  if (e.code === 'KeyK' && !e.shiftKey && !e.altKey) { e.preventDefault(); openSearch(); }
  else if (e.code === 'KeyB' && !e.shiftKey) { e.preventDefault(); toggleZone(e.altKey ? 'right' : 'left'); }
  else if (e.code === 'KeyJ' && !e.shiftKey && !e.altKey) { e.preventDefault(); toggleZone('bottom'); }
  else if (e.code === 'KeyM' && e.shiftKey) {
    e.preventDefault();
    const g = a && a.closest ? a.closest('.group') : null, id = g ? g.getAttribute('data-gid') : rt.lastGroup;
    if (id) toggleMax(id);
  } else if (e.code === 'KeyN' && !e.shiftKey && !e.altKey) { e.preventDefault(); newSession(); }
}
export const clearDragTargetIfUnhandled = e => { if (S().drag && S().drag.target && !e.defaultPrevented) setTarget(null); };
export const clamped = clamp;
