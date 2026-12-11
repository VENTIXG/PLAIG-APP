/**
 * Prepares desktop/app: the Electron entry files, the app's own pages (with the Commissioner font of the web
 * app and the icon) and the production dependency (electron-updater). electron-builder packages this folder;
 * desktop/runtime (scripts/bundle-runtime.mjs) is added beside it as extraResources.
 */
import { execSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const root = path.resolve(desktop, '..');
const app = path.join(desktop, 'app');

fs.rmSync(app, { recursive: true, force: true });
fs.mkdirSync(app, { recursive: true });
for (const f of ['main.cjs', 'preload.cjs']) fs.copyFileSync(path.join(desktop, f), path.join(app, f));
fs.cpSync(path.join(desktop, 'src'), path.join(app, 'src'), { recursive: true, filter: (s) => !s.endsWith('.test.cjs') });
fs.cpSync(path.join(desktop, 'pages'), path.join(app, 'pages'), { recursive: true });
fs.copyFileSync(path.join(desktop, 'build', 'icon.png'), path.join(app, 'icon.png'));
fs.copyFileSync(path.join(desktop, 'build', 'icon.png'), path.join(app, 'pages', 'icon.png'));

// the web app's font (SIL Open Font License), so the app's own pages look like the web pages
const fontDir = path.join(root, 'apps', 'web', 'node_modules', '@fontsource-variable', 'commissioner', 'files');
fs.mkdirSync(path.join(app, 'pages', 'fonts'), { recursive: true });
for (const f of ['commissioner-greek-wght-normal.woff2', 'commissioner-latin-wght-normal.woff2']) {
  const src = path.join(fontDir, f);
  if (fs.existsSync(src)) fs.copyFileSync(src, path.join(app, 'pages', 'fonts', f));
  else console.warn(`font not found (run npm ci in apps/web): ${f}`);
}

const pkg = JSON.parse(fs.readFileSync(path.join(desktop, 'package.json'), 'utf8'));
fs.writeFileSync(
  path.join(app, 'package.json'),
  JSON.stringify(
    {
      name: 'academicguard',
      productName: 'AcademicGuard',
      version: pkg.version,
      description: 'AcademicGuard AI: academic-integrity platform for Greek and English',
      author: 'AcademicGuard AI',
      license: 'UNLICENSED',
      main: 'main.cjs',
      dependencies: pkg.dependencies,
    },
    null,
    2,
  ),
);
console.log('Installing production dependencies…');
execSync('npm install --omit=dev --no-audit --no-fund --ignore-scripts --no-package-lock', { cwd: app, stdio: 'inherit' });
console.log(`Staged ${path.relative(root, app)}`);
