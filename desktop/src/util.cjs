/**
 * Small pure helpers of the desktop app (unit-tested in util.test.cjs; no Electron here).
 */
const crypto = require('node:crypto');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');

/** Fixed local ports. The web build has the API origin compiled into its /api proxy (next.config.ts), and a
 * fixed web origin keeps the session cookie and the browser storage of the app stable between starts. */
const WEB_PORT = 47330;
const API_PORT = 47331;

/** "ag.example.edu" -> "https://ag.example.edu" (no path, no trailing slash). Throws a Greek message. */
function normalizeServerUrl(input) {
  let s = String(input ?? '').trim();
  if (!s) throw new Error('Γράψτε τη διεύθυνση του server του ιδρύματος.');
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = `https://${s}`;
  let u;
  try {
    u = new URL(s);
  } catch {
    throw new Error('Η διεύθυνση δεν είναι έγκυρη.');
  }
  if (u.protocol !== 'https:' && u.protocol !== 'http:') throw new Error('Η διεύθυνση πρέπει να ξεκινά με https://');
  if (u.username || u.password) throw new Error('Η διεύθυνση δεν πρέπει να περιέχει όνομα χρήστη ή κωδικό.');
  return `${u.protocol}//${u.host}`;
}

/** A plain-HTTP server is accepted only on this PC or a private network (the session cookie is Secure). */
function isLocalOrPrivateHttp(url) {
  const u = new URL(url);
  if (u.protocol === 'https:') return true;
  const h = u.hostname.replace(/^\[|\]$/g, '');
  return h === 'localhost' || h === '::1' || /^127\./.test(h) || /^10\./.test(h) || /^192\.168\./.test(h) ||
    /^172\.(1[6-9]|2\d|3[01])\./.test(h);
}

/** The public health check of AcademicGuard: {"status": "ok"|"degraded", "components": {database, broker, storage}}. */
function looksLikeAcademicGuardHealth(body) {
  return Boolean(body) && typeof body === 'object' && typeof body.status === 'string' &&
    Boolean(body.components) && typeof body.components === 'object' &&
    ['database', 'broker', 'storage'].every((k) => typeof body.components[k] === 'string');
}

/** A random secret, URL-safe (AG_SECRET_KEY needs at least 32 characters in production). */
function randomSecret(bytes = 48) {
  return crypto.randomBytes(bytes).toString('base64url');
}

/** A free TCP port on 127.0.0.1, chosen by the operating system. */
function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

/** True when nothing listens on 127.0.0.1:port. */
function portIsFree(port) {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.once('error', () => resolve(false));
    srv.listen(port, '127.0.0.1', () => srv.close(() => resolve(true)));
  });
}

/** Keep log files bounded: a file above maxBytes is moved to <name>.1 (one generation) at start. */
function rotateLog(file, maxBytes = 10 * 1024 * 1024) {
  try {
    if (fs.statSync(file).size > maxBytes) fs.renameSync(file, `${file}.1`);
  } catch {
    /* no file yet */
  }
}

/** Timestamp for file names: 20261211-153000 (local time). */
function stamp(d = new Date()) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

/** Remove all but the newest `keep` files of a backup kind (names sort by time). */
function pruneBackups(dir, prefix, keep) {
  let files;
  try {
    files = fs.readdirSync(dir).filter((f) => f.startsWith(prefix) && f.endsWith('.dump')).sort();
  } catch {
    return [];
  }
  const removed = files.slice(0, Math.max(0, files.length - keep));
  for (const f of removed) fs.rmSync(path.join(dir, f), { force: true });
  return removed;
}

/**
 * The runtime manifest (runtime/runtime.json, written by scripts/bundle-runtime.mjs): where the bundled Python,
 * PostgreSQL, Tesseract and web server are. Relative paths are relative to the runtime folder.
 */
function readRuntime(runtimeDir) {
  const file = path.join(runtimeDir, 'runtime.json');
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    throw new Error(`Λείπουν τα αρχεία εκτέλεσης της εφαρμογής (${file}). Εγκαταστήστε ξανά την εφαρμογή.`);
  }
  const abs = (p) => (p ? path.resolve(runtimeDir, p) : null);
  const rt = {
    python: abs(raw.python),
    pgBin: abs(raw.pgBin),
    tesseract: abs(raw.tesseract),
    tessdata: abs(raw.tessdata),
    web: abs(raw.web),
    app: abs(raw.app),
    pgMajor: raw.pgMajor ?? null,
    versions: raw.versions ?? {},
  };
  for (const key of ['python', 'pgBin', 'web', 'app']) {
    if (!rt[key] || !fs.existsSync(rt[key])) throw new Error(`Λείπει στοιχείο της εφαρμογής: ${key}. Εγκαταστήστε ξανά την εφαρμογή.`);
  }
  return rt;
}

/** Name of a PostgreSQL program in its bin folder (initdb.exe on Windows). */
function pgExe(pgBin, name) {
  return path.join(pgBin, process.platform === 'win32' ? `${name}.exe` : name);
}

/**
 * Environment of the bundled backend in one-PC mode. Only what the backend needs: the PC's own environment is not
 * passed on, so settings meant for another program (AG_*, DATABASE_URL, PYTHONPATH...) cannot leak in.
 */
function backendEnv({ rt, dataDir, secretKey, dbPassword, pgPort }) {
  const db = `postgresql+psycopg://academicguard:${encodeURIComponent(dbPassword)}@127.0.0.1:${pgPort}/academicguard`;
  const pythonDir = path.dirname(rt.python);
  const keep = ['SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'HOME', 'LANG'];
  const env = {};
  for (const k of keep) if (process.env[k]) env[k] = process.env[k];
  const extra = [pythonDir, path.join(pythonDir, 'Scripts'), rt.tesseract ? path.dirname(rt.tesseract) : null].filter(Boolean);
  env.PATH = [...extra, process.env.PATH ?? ''].join(path.delimiter);
  Object.assign(env, {
    PYTHONUTF8: '1',
    PYTHONNOUSERSITE: '1',
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONUNBUFFERED: '1',
    AG_ENVIRONMENT: 'production',
    AG_SECRET_KEY: secretKey,
    AG_DATABASE_URL: db,
    // the job queue lives in the same database (kombu's SQLAlchemy transport): no Redis on this PC
    AG_BROKER_URL: `sqla+${db}`,
    // nothing listens here: the per-user API rate limits (which use Redis) are off for one local user
    AG_REDIS_URL: 'redis://127.0.0.1:1/0',
    AG_API_RATE_LIMIT_WRITE_PER_MINUTE: '0',
    AG_API_RATE_LIMIT_SEARCH_PER_MINUTE: '0',
    AG_API_RATE_LIMIT_EXPORT_PER_MINUTE: '0',
    AG_JOB_DISPATCH: 'celery',
    AG_STORAGE_ROOT: path.join(dataDir, 'storage'),
    AG_AI_MODEL_DIR: path.join(rt.app, 'ml', 'artifacts'),
    // the app is opened at http://127.0.0.1: Chromium keeps Secure cookies for this origin (a secure context)
    AG_COOKIE_SECURE: 'true',
    AG_LOG_LEVEL: 'INFO',
  });
  // without a bundled Tesseract the backend reports OCR_UNAVAILABLE (or uses one installed on the PC)
  if (rt.tesseract) env.AG_OCR_COMMAND = rt.tesseract;
  if (rt.tessdata) env.TESSDATA_PREFIX = rt.tessdata;
  return env;
}

module.exports = {
  API_PORT,
  WEB_PORT,
  backendEnv,
  freePort,
  isLocalOrPrivateHttp,
  looksLikeAcademicGuardHealth,
  normalizeServerUrl,
  pgExe,
  portIsFree,
  pruneBackups,
  randomSecret,
  readRuntime,
  rotateLog,
  stamp,
};
