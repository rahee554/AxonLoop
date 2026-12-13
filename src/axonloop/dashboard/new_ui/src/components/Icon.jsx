// Stroke icons from the prototype's set (same paths, same 24px grid).
const PATHS = {
  logo: '<path d="m3 12 6-7h6l4 4-5 5M21 12l-6 7H9l-4-4 5-5m0 5 5-6"/>',
  chat: '<path d="M4 4h16v13H9l-5 4z"/>',
  folder: '<path d="M3 6h7l2 3h9v11H3z"/>',
  terminal: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3m6 0h4"/>',
  agents: '<rect x="6" y="7" width="12" height="12" rx="2"/><path d="M12 3v4M3 11v4m18-4v4M9 12h.01M15 12h.01m-6 4h6"/>',
  search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="m12 2 2 3 4 1 1 4 3 2-3 2-1 4-4 1-2 3-2-3-4-1-1-4-3-2 3-2 1-4 4-1z"/>',
  chev: '<path d="m9 6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  file: '<path d="M5 3h9l5 5v13H5zM14 3v6h5"/>',
  diff: '<path d="M7 3v18m10-18v18M3 7h8m2 10h8m-4-4v8"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  play: '<path d="m8 5 12 7-12 7z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="1"/>',
  send: '<path d="M12 19V5m-6 6 6-6 6 6"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
  list: '<path d="M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01"/>',
  git: '<circle cx="6" cy="5" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="6" cy="19" r="2"/><path d="M6 7v10m12-9c0 6-12 1-12 8"/>',
  flask: '<path d="M9 3h6m-5 0v7l-6 10h16l-6-10V3M7 15h10"/>',
  bug: '<rect x="7" y="7" width="10" height="13" rx="5"/><path d="M9 7 6 3m9 4 3-4M3 10h4m10 0h4M3 16h4m10 0h4m-9-7v10"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  shield: '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/>',
  archive: '<rect x="4" y="4" width="16" height="4"/><path d="M6 8v12h12V8m-9 5h6"/>',
  refresh: '<path d="M20 8a8 8 0 1 0 0 8M20 3v5h-5"/>',
  layout: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m0-7h12"/>',
  dashboard: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  bolt: '<path d="m13 2-9 12h7l-1 8 10-12h-7z"/>',
  person: '<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
  blocked: '<circle cx="12" cy="12" r="9"/><path d="M7 12h10"/>',
  timeline: '<path d="M4 4v16M4 7h12M8 12h12M5 17h10"/>',
  logs: '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M8 8h8M8 12h8M8 16h6"/>',
  bulb: '<path d="M9 18h6m-5 4h4M8 15a7 7 0 1 1 8 0l-1 3H9z"/>',
  health: '<path d="M2 12h5l3-7 4 14 3-7h5"/>',
  folders: '<rect x="8" y="7" width="13" height="13" rx="1"/><path d="M16 7V4H3v12h5"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  collapse: '<path d="m14 6-6 6 6 6M20 6l-6 6 6 6"/>',
  minus: '<path d="M5 12h14"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  alert: '<path d="M12 3 2 21h20zM12 10v5m0 3h.01"/>'
};

export function Icon({name, size = 14, className = '', title}) {
  const body = PATHS[name] || PATHS.file;
  return (
    <svg className={'ico ' + className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden={title ? undefined : 'true'} role={title ? 'img' : undefined}>
      {title ? <title>{title}</title> : null}
      <g dangerouslySetInnerHTML={{__html: body}} />
    </svg>
  );
}

// Status dot + label. States are normalised by statusOf() in util.js before they get here.
export function StatusBadge({status, label}) {
  return <span className={'status ' + status}><i className={'dot ' + status} />{label || status}</span>;
}
