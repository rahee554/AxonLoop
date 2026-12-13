// Docking layout: four zones (left, center, right, bottom under center only), groups (tab stacks) with weighted
// splitters, zone splitters, drag-and-drop indicators, edge drop strips for hidden zones, drawers and maximize.
// Hidden zones/groups use display:none so panels stay mounted (drafts, terminal output, scroll survive).
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {P} from '../util.js';
import {computeView} from '../layout/view.js';
import {findGroup} from '../layout/model.js';
import {Icon, IconButton} from './Icons.jsx';
import {Splitter} from './Splitter.jsx';
import {ProjectTree} from './ProjectTree.jsx';
import {SessionsPanel, DirectoryPanel, ProcessesPanel} from './NavPanels.jsx';
import {ChatPanel} from './ChatPanel.jsx';
import {TerminalPanel} from './TerminalPanel.jsx';
import {Inspector} from './Inspector.jsx';
import {Settings} from './Settings.jsx';

function Panel({id}) {
  switch (id) {
    case 'projects': return <ProjectTree />;
    case 'sessions': return <SessionsPanel />;
    case 'directory': return <DirectoryPanel />;
    case 'chat': return <ChatPanel />;
    case 'terminal': return <TerminalPanel />;
    case 'processes': return <ProcessesPanel />;
    case 'settings': return <Settings />;
    default: return <Inspector id={id} />;
  }
}

function Group({g, z, v, st}) {
  const id = g.active, max = !!v.maxZone && st.max === g.id, t = st.drag && st.drag.target, over = t && t.kind === 'stack' && t.group === g.id;
  return (
    <section className={'group' + (max ? ' maximized' : '')} data-panel={id} data-gid={g.id} role="region" aria-label={P[id][1]}
      style={{flexGrow: max ? 1 : g.weight, display: v.maxZone && !max ? 'none' : undefined}} onFocus={() => A.noteGroupFocus(g.id)}>
      <div className={'group-head' + (over ? ' drop-over' : '')} onDragOver={e => A.tabsDragOver(e, g)} onDrop={e => A.tabsDrop(e, g)}>
        <div className="tabs" role="tablist" aria-label={P[id][1] + ' group tabs'} onKeyDown={e => A.tabsKey(e, g)}>
          {g.panels.map(p => (
            <button key={p} type="button" role="tab" id={'tab-' + g.id + '-' + p} aria-selected={p === id} aria-controls={'pb-' + g.id} tabIndex={p === id ? 0 : -1}
              draggable className={p === id ? 'selected' : ''} title={'Drag ' + P[p][1]} onDragStart={e => A.dragStart(e, p)} onDragEnd={A.endDrag} onClick={() => A.activate(g.id, p)}>
              <Icon name={P[p][0]} /><span className="tab-label">{P[p][1]}</span>
            </button>
          ))}
          {over ? <i className="drop-line vertical" aria-hidden="true" style={{left: t.off}} /> : null}
        </div>
        <div className="group-actions">
          <IconButton icon="more" label="Panel menu" aria-haspopup="menu" onClick={e => A.panelMenu(e, g, z)} />
          <IconButton icon={max ? 'restore' : 'maximize'} label={max ? 'Restore panel' : 'Maximize panel'} aria-pressed={max} onClick={() => A.toggleMax(g.id)} />
          <IconButton icon="close" label="Hide panel" onClick={() => A.hide(id)} />
        </div>
      </div>
      <div className="panel-body" id={'pb-' + g.id} role="tabpanel" aria-labelledby={'tab-' + g.id + '-' + id}><Panel id={id} /></div>
    </section>
  );
}

function Zone({z, v, st}) {
  const zone = v.zones[z], groups = zone.groups, row = zone.dir === 'row', drawer = v.drawers[z] && !v.maxZone;
  const t = st.drag && st.drag.target, over = t && t.kind === 'zone' && t.zone === z && !t.edge;
  const style = {flexDirection: row ? 'row' : 'column'};
  if (!v.shown[z]) style.display = 'none';
  else if (v.maxZone === z) style.flex = '1 1 auto';
  else if (z === 'left' || z === 'right') style.width = v.size[z];
  else if (z === 'bottom') style.height = v.size.bottom;
  const kids = [];
  groups.forEach((g, i) => {
    if (i > 0 && !v.maxZone) {
      const a = groups[i - 1], b = g;
      kids.push(<Splitter key={'gs-' + g.id} orientation={row ? 'vertical' : 'horizontal'} label={'Resize ' + P[a.active][1] + ' / ' + P[b.active][1]}
        now={100 * a.weight / (a.weight + b.weight)} min={0} max={100}
        measure={el => {
          const ea = el.previousElementSibling, eb = el.nextElementSibling; if (!ea || !eb) return null;
          const ra = ea.getBoundingClientRect(), rb = eb.getBoundingClientRect(), sa = row ? ra.width : ra.height, sb = row ? rb.width : rb.height, total = sa + sb;
          const cur = findGroup(A.currentLayout(), a.id), nxt = findGroup(A.currentLayout(), b.id); if (!cur || !nxt || total < 130) return null;
          return {value: sa, min: 60, max: total - 60, total, w: cur.g.weight + nxt.g.weight};
        }}
        apply={(px, m) => A.setWeights(a.id, b.id, m.w, px / m.total)} commit={() => A.commitLayout(true)} reset={() => A.resetWeights(a.id, b.id)} />);
    }
    kids.push(<Group key={g.id} g={g} z={z} v={v} st={st} />);
  });
  if (over) kids.push(<i key="drop" className={'drop-line ' + (row ? 'vertical' : 'horizontal')} aria-hidden="true" style={row ? {left: t.off} : {top: t.off}} />);
  if (z === 'center' && !groups.length) kids.push(
    <div key="empty" className="empty-center"><p className="muted">Center is empty.</p>
      <div className="actions"><button type="button" onClick={() => A.showInCenter('chat')}>Show Chat</button><button type="button" onClick={() => A.showInCenter('terminal')}>Show Terminal</button></div>
    </div>);
  return (
    <div className={'zone ' + z + (drawer ? ' drawer' : '') + (over ? ' drop-over' : '') + (groups.length ? '' : ' empty')} data-zone={z} style={style}
      aria-label={drawer ? (z === 'left' ? 'Left' : 'Right') + ' drawer' : undefined} onDragOver={e => A.zoneDragOver(e, z)} onDrop={e => A.zoneDrop(e, z)}>{kids}</div>
  );
}

function ZoneSplitter({z, v}) {
  if (!v.docked(z)) return null;
  const r = A.zoneSizeRange(z, v);
  return <Splitter orientation={z === 'bottom' ? 'horizontal' : 'vertical'} sign={z === 'left' ? 1 : -1} label={'Resize ' + z + ' zone'} now={v.size[z]} min={r.min} max={r.max}
    measure={() => { const vv = A.view(), rr = A.zoneSizeRange(z, vv); return {value: vv.size[z], min: rr.min, max: rr.max}; }}
    apply={px => A.setSize(z, px)} commit={() => A.commitLayout(true)} reset={() => A.resetZoneSize(z)} />;
}

function Edge({z, v, st}) {
  if (v.maxZone || (v.shown[z] && v.zones[z].groups.length)) return null;
  const t = st.drag && st.drag.target, over = t && t.kind === 'zone' && t.zone === z;
  return <div className={'edge edge-' + z + (over ? ' over' : '')} onDragOver={e => A.edgeDragOver(e, z)} onDrop={e => A.edgeDrop(e, z)}>Dock {z}</div>;
}

export function Workspace() {
  const st = useStore(), v = computeView(st);
  return (
    <main className={'workspace' + (v.maxZone ? ' has-max' : '')} aria-label="Workspace">
      <div className="upper">
        <Zone z="left" v={v} st={st} />
        <ZoneSplitter z="left" v={v} />
        <div className="center-col" style={{display: v.maxZone === 'left' || v.maxZone === 'right' ? 'none' : undefined}}>
          <Zone z="center" v={v} st={st} />
          <ZoneSplitter z="bottom" v={v} />
          <Zone z="bottom" v={v} st={st} />
          {st.drag ? <Edge z="bottom" v={v} st={st} /> : null}
        </div>
        <ZoneSplitter z="right" v={v} />
        <Zone z="right" v={v} st={st} />
      </div>
      {st.drawer && !v.maxZone ? <div className="backdrop" onMouseDown={() => A.closeDrawer(true)} /> : null}
      {st.drag ? <Edge z="left" v={v} st={st} /> : null}
      {st.drag ? <Edge z="right" v={v} st={st} /> : null}
    </main>
  );
}
export {computeView};
