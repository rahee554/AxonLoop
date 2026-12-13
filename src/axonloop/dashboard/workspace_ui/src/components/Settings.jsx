// Settings panel: appearance preferences as native radio groups (keyboard: Tab to group, arrows to choose).
import {usePrefs} from '../hooks/useTheme.js';
import {THEMES, DENSITIES, ACCENTS} from '../theme.js';

function RadioGroup({name, legend, options, value, onChange, swatches}) {
  return (
    <fieldset className={'pref-group' + (swatches ? ' swatches' : '')}>
      <legend>{legend}</legend>
      {options.map(([id, label]) => (
        <label key={id} className={'pref-option' + (value === id ? ' checked' : '')} title={label}>
          <input type="radio" name={name} value={id} checked={value === id} onChange={() => onChange(id)} />
          {swatches ? <span className="swatch" data-swatch={id} aria-hidden="true" /> : null}
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function Settings() {
  const p = usePrefs();
  return (
    <div className="settings">
      <RadioGroup name="pref-theme" legend="Theme" options={THEMES} value={p.theme} onChange={theme => p.set({theme})} />
      {p.theme === 'system' ? <p className="note">Following the operating system: currently {p.resolved}.</p> : null}
      <RadioGroup name="pref-density" legend="Density" options={DENSITIES} value={p.density} onChange={density => p.set({density})} />
      <RadioGroup name="pref-accent" legend="Accent colour" options={ACCENTS} value={p.accent} onChange={accent => p.set({accent})} swatches />
      <p className="note">Saved in this browser (localStorage key cw-prefs-v1) and applied before the page paints.</p>
    </div>
  );
}
