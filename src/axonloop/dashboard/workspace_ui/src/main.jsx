// Entry point. Appearance preferences (theme, density, accent) are applied at module evaluation (before first paint, because dist/index.html loads this
// bundle synchronously in <head>); React mounts once the document body exists.
import {createRoot} from 'react-dom/client';
import {applyPrefs} from './theme.js';
import {App} from './App.jsx';

applyPrefs();
const mount = () => createRoot(document.getElementById('root')).render(<App />);
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once: true}); else mount();
