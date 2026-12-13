// Builds the new workspace (/hub/new) into static/: app.js (bundle), index.html and style.css.
// esbuild and react are resolved from the workspace dependencies folder (AXONLOOP_UI_DEPS overrides it), so nothing is
// installed into this repository. Run: node src/axonloop/dashboard/new_ui/build.mjs
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';

const here = path.dirname(fileURLToPath(import.meta.url));
const deps = process.env.AXONLOOP_UI_DEPS || 'G:/Web Development/Apps Projects/claude-workspace';
const requireDeps = createRequire(path.join(deps, 'package.json'));
const {build} = requireDeps('esbuild');
const out = path.join(here, 'static');

await fs.rm(out, {recursive: true, force: true});
await fs.mkdir(out, {recursive: true});
const result = await build({
  entryPoints: [path.join(here, 'src/main.jsx')], outfile: path.join(out, 'app.js'), bundle: true, format: 'iife',
  platform: 'browser', target: ['es2020'], jsx: 'automatic', minify: true, sourcemap: false, legalComments: 'none',
  metafile: true, define: {'process.env.NODE_ENV': '"production"'}, logLevel: 'warning', nodePaths: [path.join(deps, 'node_modules')]
});
// The stylesheet is the prototype's base look followed by the live additions.
const base = await fs.readFile(path.join(here, 'src/prototype.css'), 'utf8');
const extra = await fs.readFile(path.join(here, 'src/app.css'), 'utf8');
await fs.writeFile(path.join(out, 'style.css'), base + '\n' + extra);
await fs.copyFile(path.join(here, 'src/index.html'), path.join(out, 'index.html'));
console.log('bundled', Object.keys(result.metafile.inputs).length, 'modules into', out);
