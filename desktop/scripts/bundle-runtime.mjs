/**
 * Assembles desktop/runtime: everything the one-PC mode runs, next to the Electron app (extraResources).
 *
 *   runtime/python      relocatable CPython 3.12 (python-build-standalone, via `uv python install`) with the
 *                       backend and its locked dependencies (uv.lock, `uv export --no-dev`)
 *   runtime/app         alembic.ini, migrations/, ml/artifacts/ (working directory of the backend)
 *   runtime/pgsql       PostgreSQL bin/, lib/, share/
 *   runtime/tesseract   tesseract(.exe) and its libraries; tessdata/ with eng, ell, osd only
 *   runtime/web         the Next.js standalone server (built with AG_API_ORIGIN=http://127.0.0.1:47331)
 *   runtime/runtime.json  paths (relative) and component versions, read by src/util.cjs readRuntime()
 *
 * node scripts/bundle-runtime.mjs --python <python home> --pg <PostgreSQL home> [--tesseract <exe> --tessdata <dir>]
 *   [--link-pg] [--link-tesseract]   use the given PostgreSQL/Tesseract in place (development on Linux, where the
 *                                    distribution's packages are not relocatable); the installer always copies.
 *
 * The web app must be built first: (cd apps/web && AG_API_ORIGIN=http://127.0.0.1:47331 npm run build).
 */
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const root = path.resolve(desktop, '..');
const out = path.join(desktop, 'runtime');
const isWin = process.platform === 'win32';

const { values: opt } = parseArgs({
  options: {
    python: { type: 'string' },
    pg: { type: 'string' },
    tesseract: { type: 'string' },
    tessdata: { type: 'string' },
    // the PostgreSQL major version the bundle must have: a data folder made by one major version does not open
    // with another, so an update must never change it unnoticed (an upgrade needs pg_upgrade or dump/restore)
    'pg-major': { type: 'string' },
    'link-pg': { type: 'boolean', default: false },
    'link-tesseract': { type: 'boolean', default: false },
  },
});
const fail = (m) => {
  console.error(m);
  process.exit(1);
};
if (!opt.python || !opt.pg) fail('usage: bundle-runtime.mjs --python <dir> --pg <dir> [--tesseract <exe> --tessdata <dir>]');

const sh = (file, args, options = {}) => execFileSync(file, args, { stdio: ['ignore', 'pipe', 'inherit'], encoding: 'utf8', ...options }).trim();
const copy = (from, to, filter) => fs.cpSync(from, to, { recursive: true, dereference: true, filter });

fs.rmSync(out, { recursive: true, force: true });
fs.mkdirSync(out, { recursive: true });
const manifest = { versions: {} };

// ---- Python + backend -------------------------------------------------------------------------------
console.log('Python…');
const pyDir = path.join(out, 'python');
// not needed at run time: tests, GUI toolkits, headers, static and import libraries
const skipPy = (src) => {
  const rel = path.relative(opt.python, src);
  return !/(^|[\\/])(__pycache__|test|tests|idlelib|tkinter|turtledemo|ensurepip|include|libs|tcl|config-3\.\d+[^\\/]*)([\\/]|$)|\.a$|tcl\d|tk\d/i.test(rel);
};
copy(opt.python, pyDir, skipPy);
const python = isWin ? path.join(pyDir, 'python.exe') : path.join(pyDir, 'bin', 'python3');
if (!fs.existsSync(python)) fail(`no Python interpreter at ${python}`);
// a bundled interpreter must not pick up packages installed elsewhere on the PC
fs.rmSync(path.join(pyDir, isWin ? 'Lib' : 'lib', ...(isWin ? [] : [`python3.12`]), 'EXTERNALLY-MANAGED'), { force: true });
const requirements = path.join(desktop, 'requirements.txt');
fs.writeFileSync(requirements, sh('uv', ['export', '--frozen', '--no-dev', '--no-emit-project', '--no-hashes', '--format', 'requirements-txt'], { cwd: root }));
sh('uv', ['pip', 'install', '--python', python, '--no-deps', '--compile-bytecode', '-r', requirements]);
sh('uv', ['pip', 'install', '--python', python, '--no-deps', '--compile-bytecode', root]);
fs.rmSync(requirements);
manifest.python = path.relative(out, python);
manifest.versions.python = sh(python, ['-c', 'import platform; print(platform.python_version())']);
manifest.versions.academicguard = sh(python, ['-c', 'import importlib.metadata as m; print(m.version("academicguard"))']);
// sanity: the backend imports with the bundled interpreter alone
sh(python, ['-I', '-c', 'import ag_api.main, ag_worker.main, ag_core.cli, kombu.transport.sqlalchemy'],
  { env: { ...process.env, AG_ENVIRONMENT: 'test', AG_SECRET_KEY: '' } });

// ---- Backend working directory ---------------------------------------------------------------------
const appDir = path.join(out, 'app');
fs.mkdirSync(appDir, { recursive: true });
fs.copyFileSync(path.join(root, 'alembic.ini'), path.join(appDir, 'alembic.ini'));
copy(path.join(root, 'migrations'), path.join(appDir, 'migrations'), (s) => !s.includes('__pycache__'));
// Bytecode for every module (standard library, packages, migrations), written once here: the app runs with
// PYTHONDONTWRITEBYTECODE, so without it each process would compile the standard library again at every start.
// "unchecked-hash" .pyc files stay valid whatever timestamps the installer gives the files (the bundle never changes).
sh(python, ['-I', '-m', 'compileall', '-q', '-f', '-j', '0', '--invalidation-mode', 'unchecked-hash', pyDir, path.join(appDir, 'migrations')]);
copy(path.join(root, 'ml', 'artifacts'), path.join(appDir, 'ml', 'artifacts'));
manifest.app = 'app';

// ---- PostgreSQL ------------------------------------------------------------------------------------------
console.log('PostgreSQL…');
const pgBinSrc = path.join(opt.pg, 'bin');
if (opt['link-pg']) {
  manifest.pgBin = path.resolve(pgBinSrc);
} else {
  const pgDir = path.join(out, 'pgsql');
  const unwanted = /[\\/](doc|include|symbols|pgAdmin 4|StackBuilder|installer|scripts)([\\/]|$)|\.pdb$/i;
  for (const sub of ['bin', 'lib', 'share']) copy(path.join(opt.pg, sub), path.join(pgDir, sub), (s) => !unwanted.test(path.relative(opt.pg, s)));
  manifest.pgBin = path.join('pgsql', 'bin');
}
const pgBin = path.resolve(out, manifest.pgBin);
for (const tool of ['initdb', 'pg_ctl', 'postgres', 'psql', 'createdb', 'pg_dump', 'pg_restore']) {
  if (!fs.existsSync(path.join(pgBin, isWin ? `${tool}.exe` : tool))) fail(`PostgreSQL program missing: ${tool}`);
}
manifest.versions.postgresql = sh(path.join(pgBin, isWin ? 'postgres.exe' : 'postgres'), ['--version']);
const pgMajor = /\(PostgreSQL\)\s+(\d+)/.exec(manifest.versions.postgresql)?.[1];
if (!pgMajor) fail(`Cannot read the PostgreSQL version: ${manifest.versions.postgresql}`);
if (opt['pg-major'] && opt['pg-major'] !== pgMajor) fail(`PostgreSQL ${pgMajor} found, ${opt['pg-major']} required (--pg-major)`);
manifest.pgMajor = pgMajor;

// ---- Tesseract (OCR) -----------------------------------------------------------------------------------
if (opt.tesseract) {
  console.log('Tesseract…');
  if (opt['link-tesseract']) {
    manifest.tesseract = path.resolve(opt.tesseract);
    if (opt.tessdata) manifest.tessdata = path.resolve(opt.tessdata);
  } else {
    const tDir = path.join(out, 'tesseract');
    const src = path.dirname(opt.tesseract);
    // the program and its libraries only (no training tools, documentation or language data of the installer)
    const exeName = path.basename(opt.tesseract).toLowerCase();
    copy(src, tDir, (s) => {
      if (path.relative(src, s) === '') return true;
      if (fs.statSync(s).isDirectory()) return false;
      const name = path.basename(s).toLowerCase();
      return name === exeName || name.endsWith('.dll') || /^lib.*\.so(\.|$)/.test(name);
    });
    const tessdata = path.join(tDir, 'tessdata');
    fs.mkdirSync(tessdata, { recursive: true });
    for (const lang of ['eng', 'ell', 'osd']) {
      const f = path.join(opt.tessdata, `${lang}.traineddata`);
      if (!fs.existsSync(f)) fail(`Tesseract language data missing: ${f}`);
      fs.copyFileSync(f, path.join(tessdata, `${lang}.traineddata`));
    }
    manifest.tesseract = path.join('tesseract', path.basename(opt.tesseract));
    manifest.tessdata = path.join('tesseract', 'tessdata');
  }
  const env = { ...process.env, ...(manifest.tessdata ? { TESSDATA_PREFIX: path.resolve(out, manifest.tessdata) } : {}) };
  const tess = path.resolve(out, manifest.tesseract);
  manifest.versions.tesseract = sh(tess, ['--version'], { env }).split('\n')[0];
  const langs = sh(tess, ['--list-langs'], { env });
  for (const lang of ['eng', 'ell']) if (!new RegExp(`^${lang}$`, 'm').test(langs)) fail(`Tesseract does not list ${lang}`);
} else {
  console.warn('No Tesseract given: OCR will report OCR_UNAVAILABLE in this build.');
}

// ---- Web -----------------------------------------------------------------------------------------------------
console.log('Web…');
const web = path.join(root, 'apps', 'web');
const standalone = path.join(web, '.next', 'standalone');
if (!fs.existsSync(path.join(standalone, 'server.js'))) fail('apps/web/.next/standalone/server.js missing: build the web app first');
const routes = fs.readFileSync(path.join(web, '.next', 'routes-manifest.json'), 'utf8');
if (!routes.includes('127.0.0.1:47331')) fail('the web app was not built with AG_API_ORIGIN=http://127.0.0.1:47331');
const webOut = path.join(out, 'web');
copy(standalone, webOut);
copy(path.join(web, '.next', 'static'), path.join(webOut, '.next', 'static'));
copy(path.join(web, 'public'), path.join(webOut, 'public'));
manifest.web = 'web';
manifest.versions.web = JSON.parse(fs.readFileSync(path.join(web, 'package.json'), 'utf8')).version;

fs.writeFileSync(path.join(out, 'runtime.json'), JSON.stringify(manifest, null, 2));
console.log(JSON.stringify(manifest, null, 2));
