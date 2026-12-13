// Header appearance menu: theme (Dark default / Light / System), density and accent, as menuitemradio groups.
// The same options are available in the Settings panel.
import {usePrefs} from '../hooks/useTheme.js';
import {THEMES, DENSITIES, ACCENTS} from '../theme.js';
import * as A from '../actions.js';
import {Icon} from './Icons.jsx';

const ICON = {system: 'monitor', light: 'sun', dark: 'moon', vscode: 'code'};
export function appearanceItems(p) {
  const radio = (key, [id, label]) => ({label, checked: p[key] === id, icon: key === 'theme' ? ICON[id] : key === 'density' ? 'density' : undefined, onSelect: () => p.set({[key]: id})});
  return [{section: 'Theme'}, ...THEMES.map(x => radio('theme', x)), {section: 'Density'}, ...DENSITIES.map(x => radio('density', x)),
    {section: 'Accent'}, ...ACCENTS.map(x => ({...radio('accent', x), swatch: x[0]})), {section: ''}, {label: 'Open Settings panel', icon: 'settings', onSelect: () => A.reveal('settings', {focus: true})}];
}
export function ThemeToggle() {
  const p = usePrefs();
  const label = `Appearance: ${THEMES.find(t => t[0] === p.theme)[1]} theme${p.theme === 'system' ? ' (' + p.resolved + ')' : ''}, ${p.density}, ${p.accent} accent`;
  return (
    <button type="button" className="theme-toggle header-btn" title={label} aria-label={label} aria-haspopup="menu" onClick={e => A.openMenu(e, 'Appearance', appearanceItems(p))}>
      <Icon name={ICON[p.theme]} size={16} /><span className="theme-text">{THEMES.find(t => t[0] === p.theme)[1]}</span>
      <span className="swatch" data-swatch={p.accent} aria-hidden="true" /><Icon name="chevronDown" size={12} />
    </button>
  );
}
