// Icons: lucide-react (ISC licence), imported per icon so esbuild tree-shakes the rest. One thin wrapper keeps size
// and stroke consistent and marks icons decorative; accessible names live on the buttons. data-icon aids QA.
import {Folder, FolderOpen, File, MessageSquare, MessagesSquare, SquareTerminal, Bot, Cpu, Settings, Sun, Moon, Monitor, Search, SendHorizontal,
  Check, TriangleAlert, Plus, X, Ellipsis, Maximize2, Minimize2, RefreshCw, ArrowUp, ChevronLeft, ChevronRight, ChevronDown, Square, Play,
  Eraser, Keyboard, RotateCcw, Activity, ChartColumn, Pause, Archive, Download, Sparkles, Clock, Info, FolderGit2, Palette, Layers,
  PanelLeft, PanelRight, PanelBottom, LayoutGrid, EyeOff, Ungroup, Pencil, History, Rows3, SlidersHorizontal, Import, Copy, SquareCode} from 'lucide-react';
import {STATUS_WORD} from '../util.js';

const MAP = {
  project: FolderGit2, folder: Folder, folderOpen: FolderOpen, file: File, session: MessagesSquare, chat: MessageSquare, terminal: SquareTerminal,
  agent: Bot, inspector: Info, settings: Settings, close: X, send: SendHorizontal, check: Check, alert: TriangleAlert, plus: Plus, more: Ellipsis,
  maximize: Maximize2, restore: Minimize2, search: Search, refresh: RefreshCw, up: ArrowUp, back: ChevronLeft, chevronRight: ChevronRight,
  chevronDown: ChevronDown, stop: Square, play: Play, clear: Eraser, keyboard: Keyboard, reset: RotateCcw, process: Activity,
  usage: ChartColumn, resources: Cpu, idle: Pause, archive: Archive, download: Download, brand: Sparkles, sun: Sun, moon: Moon, monitor: Monitor,
  clock: Clock, palette: Palette, stack: Layers, left: PanelLeft, right: PanelRight, bottom: PanelBottom, center: LayoutGrid, hide: EyeOff,
  unstack: Ungroup, rename: Pencil, history: History, density: Rows3, sliders: SlidersHorizontal, import: Import, copy: Copy, info: Info, code: SquareCode
};
export const ICON_NAMES = Object.keys(MAP);

export function Icon({name, size = 15, className, strokeWidth = 1.75}) {
  const Cmp = MAP[name] || Info;
  return <Cmp className={'ico' + (className ? ' ' + className : '')} data-icon={name} size={size} strokeWidth={strokeWidth} aria-hidden="true" focusable="false" />;
}

// Status dot: colour + shape (filled / hollow / ring / dashed) so colour is never the only cue.
export function Dot({status}) {
  const st = status || 'unknown', word = STATUS_WORD[st] || st;
  return (
    <svg className={'dot dot-' + st} width="10" height="10" viewBox="0 0 10 10" role="img" aria-label={word} focusable="false">
      <title>{word}</title>
      {st === 'approval' ? <circle className="dot-ring" cx="5" cy="5" r="4.5" /> : null}
      <circle className="dot-core" cx="5" cy="5" r="3" />
    </svg>
  );
}

// Icon-only button: aria-label and title are mandatory.
export function IconButton({icon, label, onClick, className = '', ...rest}) {
  return <button type="button" className={'icon ' + className} title={label} aria-label={label} onClick={onClick} {...rest}><Icon name={icon} /></button>;
}
