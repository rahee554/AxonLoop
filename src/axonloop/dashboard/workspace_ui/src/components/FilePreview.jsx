// VS Code-style side panel for a file opened from the Directory panel: read-only, line-numbered, closes with x or Escape.
import {useStore} from '../store.js';
import * as A from '../actions.js';
import {Icon} from './Icons.jsx';

export function FilePreview() {
  const fp = useStore(st => st.filePreview);
  if (!fp) return null;
  const close = () => A.update({filePreview: null});
  const lines = String(fp.content ?? '').split('\n');
  return (
    <aside className="file-drawer" role="complementary" aria-label={'Preview of ' + fp.name} tabIndex={-1}
      onKeyDown={e => { if (e.key === 'Escape') close(); }} ref={el => el && el.focus({preventScroll: true})}>
      <div className="file-drawer-head">
        <Icon name="file" className="muted" />
        <span className="name" title={fp.name}>{fp.name}</span>
        <span className="micro">{lines.length} line{lines.length === 1 ? '' : 's'} · read-only</span>
        <button type="button" className="icon" aria-label="Close file preview" title="Close (Esc)" onClick={close}>×</button>
      </div>
      <div className="file-drawer-body" tabIndex={0}>
        <table className="code-lines"><tbody>
          {lines.map((line, i) => <tr key={i}><td className="ln">{i + 1}</td><td className="code">{line || ' '}</td></tr>)}
        </tbody></table>
      </div>
    </aside>
  );
}
