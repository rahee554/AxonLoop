// Entry point. The hub serves this bundle from /hub/new (CSP: script-src 'self', so nothing inline).
import {createRoot} from 'react-dom/client';
import {App} from './components/Shell.jsx';
import {Boundary} from './components/Boundary.jsx';

createRoot(document.getElementById('root')).render(<Boundary><App /></Boundary>);
