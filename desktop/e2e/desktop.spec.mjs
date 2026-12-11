/**
 * The desktop app end to end, in one-PC mode, on a fresh profile (nothing here is mocked: the real PostgreSQL,
 * backend, job queue, worker, OCR and web server of the bundle run).
 *
 *   AG_DESKTOP_EXE      the installed AcademicGuard.exe (CI on Windows); unset = run desktop/app with Electron
 *   AG_DESKTOP_RUNTIME  runtime folder when running desktop/app (default desktop/runtime)
 *   AG_E2E_PYTHON       Python of the repository (tests/fixtures builds the scanned PDF); default .venv
 *   AG_E2E_REPORT       optional JSON file for the results of each step
 *   AG_E2E_PROFILE      optional profile folder (must be empty); default a new temporary folder
 *
 * The test writes its profile under a temporary folder; it never touches %APPDATA%\AcademicGuard.
 */
import { _electron as electron, expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const root = path.resolve(desktop, '..');
const isWin = process.platform === 'win32';
// AG_E2E_PROFILE: a fixed (empty or new) folder, so CI can keep its logs; default a new temporary folder
const profile = process.env.AG_E2E_PROFILE || fs.mkdtempSync(path.join(os.tmpdir(), 'ag-desktop-e2e-'));
if (process.env.AG_E2E_PROFILE) {
  if (fs.existsSync(profile) && fs.readdirSync(profile).length) throw new Error(`AG_E2E_PROFILE is not empty: ${profile}`);
  fs.mkdirSync(profile, { recursive: true });
}
const report = {};
const WEB = 'http://127.0.0.1:47330';
const admin = { institution: 'Γυμνάσιο Δοκιμών', name: 'Μαρία Παπαδοπούλου', email: 'admin@school.example', password: `E2e-${Date.now()}-Πρόβα!` };

function launch() {
  const env = { ...process.env, AG_DESKTOP_USER_DATA: profile, AG_NO_RELAUNCH: '1', AG_NO_UPDATES: '1' };
  delete env.ELECTRON_RUN_AS_NODE;
  if (process.env.AG_DESKTOP_EXE) return electron.launch({ executablePath: process.env.AG_DESKTOP_EXE, env, timeout: 120_000 });
  env.AG_DESKTOP_RUNTIME = process.env.AG_DESKTOP_RUNTIME || path.join(desktop, 'runtime');
  const args = [path.join(desktop, 'app')];
  if (!isWin && process.getuid?.() !== 0) args.unshift('--no-sandbox');
  return electron.launch({ args, env, timeout: 120_000 });
}

/** The first window whose URL matches, waiting for it to appear. */
async function windowMatching(app, re, timeout = 600_000) {
  const until = Date.now() + timeout;
  while (Date.now() < until) {
    for (const w of app.windows()) if (re.test(w.url())) return w;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`no window matching ${re}; windows: ${app.windows().map((w) => w.url()).join(', ')}`);
}

function scannedPdf() {
  const py = process.env.AG_E2E_PYTHON || path.join(root, '.venv', isWin ? 'Scripts/python.exe' : 'bin/python');
  const file = path.join(profile, 'scanned.pdf');
  execFileSync(py, ['-c', [
    'import sys; from pathlib import Path',
    "sys.path.insert(0, 'tests')",
    'from fixtures.builders import build_image_only_pdf',
    "build_image_only_pdf(Path(sys.argv[1]), ['Καλημέρα σε όλους τους φοιτητές του σχολείου', 'Η ακαδημαϊκή ακεραιότητα είναι σημαντική για όλους', 'Academic integrity matters in every school', 'Students write their own essays and cite sources'])",
  ].join('\n'), file], { cwd: root });
  return file;
}

/** Sign in on the web app's page (Greek: the desktop app opens it in Greek the first time). */
async function signIn(page) {
  await expect(page.getByLabel('Διεύθυνση email')).toBeVisible();
  await page.getByLabel('Διεύθυνση email').fill(admin.email);
  await page.getByLabel('Κωδικός πρόσβασης', { exact: true }).fill(admin.password);
  await page.getByRole('button', { name: 'Σύνδεση', exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

/** API calls made by the page itself (its cookies, its origin), as the web app makes them. */
function inPage(page) {
  const call = (path, init) =>
    page.evaluate(async ({ path: p, init: i }) => {
      const csrf = document.cookie.split('; ').find((c) => c.startsWith('ag_csrf='))?.slice(8);
      const headers = { ...(i?.headers ?? {}), ...(csrf ? { 'x-csrf-token': decodeURIComponent(csrf) } : {}) };
      let body;
      if (i?.upload) {
        const bytes = Uint8Array.from(atob(i.upload.base64), (ch) => ch.charCodeAt(0));
        body = new FormData();
        body.append('file', new Blob([bytes], { type: 'application/pdf' }), i.upload.name);
        body.append('title', i.upload.title);
      }
      const res = await fetch(p, { method: i?.method ?? 'GET', headers, body, credentials: 'same-origin' });
      const text = await res.text();
      if (!res.ok) throw new Error(`${i?.method ?? 'GET'} ${p}: HTTP ${res.status} ${text.slice(0, 300)}`);
      return JSON.parse(text);
    }, { path, init });
  return {
    get: (path) => call(path),
    upload: (path, base64, name, title) => call(path, { method: 'POST', upload: { base64, name, title } }),
  };
}

test.afterAll(() => {
  if (process.env.AG_E2E_REPORT) fs.writeFileSync(process.env.AG_E2E_REPORT, JSON.stringify(report, null, 2));
});

test.describe.serial('AcademicGuard desktop, one-PC mode', () => {
  test('first start: the setup screen offers the institution server or this PC only', async () => {
    const app = await launch();
    const setup = await app.firstWindow();
    await expect(setup).toHaveURL(/setup\.html/);
    await expect(setup.getByRole('heading', { name: 'Πώς θα χρησιμοποιήσετε την εφαρμογή;' })).toBeVisible();
    // a site that is not AcademicGuard is refused (nothing listens on this port)
    await setup.locator('#url').fill('http://127.0.0.1:9');
    await setup.getByRole('button', { name: 'Έλεγχος' }).click();
    await expect(setup.locator('#remote-msg')).toHaveClass(/bad/);
    const closed = app.waitForEvent('close');
    await setup.getByRole('button', { name: 'Χρήση μόνο σε αυτόν τον υπολογιστή' }).click();
    await closed; // the app restarts itself in normal use (AG_NO_RELAUNCH=1 here)
    expect(JSON.parse(fs.readFileSync(path.join(profile, 'config.json'), 'utf8'))).toEqual({ mode: 'local', adminCreated: false });
    report.setup = 'local mode chosen';
  });

  test('the local server starts, the first administrator is created with a chosen password, sign-in works', async () => {
    const app = await launch();
    const t0 = Date.now();
    const form = await windowMatching(app, /first-admin\.html/);
    report.firstStartSeconds = Math.round((Date.now() - t0) / 1000);
    await form.locator('#institution').fill(admin.institution);
    await form.locator('#name').fill(admin.name);
    await form.locator('#email').fill(admin.email);
    await form.locator('#password').fill(admin.password);
    await form.locator('#password2').fill(`${admin.password}x`);
    await form.getByRole('button', { name: 'Δημιουργία και άνοιγμα' }).click();
    await expect(form.locator('#msg')).toHaveText('Οι δύο κωδικοί δεν είναι ίδιοι.');
    await form.locator('#password2').fill(admin.password);
    await form.getByRole('button', { name: 'Δημιουργία και άνοιγμα' }).click();

    const page = await windowMatching(app, /^http:\/\/127\.0\.0\.1:47330\//, 120_000);
    await page.waitForURL(/\/login/);
    await signIn(page);
    report.signIn = 'ok (sign-in page in Greek)';

    // the API through the web origin, with the session the sign-in set (Secure cookie on http://127.0.0.1)
    // Electron's own cookie store (Playwright's context API does not cover Electron sessions)
    const cookies = await app.evaluate(({ session: s }, url) => s.defaultSession.cookies.get({ url }), WEB);
    report.cookies = cookies.map((c) => ({ name: c.name, secure: c.secure, httpOnly: c.httpOnly, sameSite: c.sameSite }));
    const session = cookies.find((c) => c.name === 'ag_session');
    expect(session?.secure).toBe(true);
    expect(session?.httpOnly).toBe(true);
    const api = inPage(page);
    const health = await api.get('/api/v1/system/health');
    expect(health).toEqual({ status: 'ok', components: { database: 'ok', broker: 'ok', storage: 'ok' } });
    report.health = health;
    const caps = await api.get('/api/v1/system/capabilities');
    report.capabilities = caps.map((c) => `${c.category}: ${c.code}`);
    expect(report.capabilities).toContain('ocr: OCR_AVAILABLE');

    // a scanned page (no text layer, Greek and English): sandboxed extraction + OCR in the bundled worker
    const pdf = scannedPdf();
    const doc = await api.upload('/api/v1/documents/upload', fs.readFileSync(pdf).toString('base64'), 'sarosi.pdf', 'Σαρωμένη εργασία');
    expect(doc.id, JSON.stringify(doc)).toBeTruthy();
    let job;
    for (let i = 0; i < 300; i++) {
      job = await api.get(`/api/v1/documents/${doc.id}/status`);
      if (['COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED'].includes(job.status)) break;
      await new Promise((r) => setTimeout(r, 1000));
    }
    if (job.status !== 'COMPLETED') {
      // the extraction warnings (codes and reasons, never document text) say why, e.g. OCR_FAILED
      const failed = await api.get(`/api/v1/documents/${doc.id}`).catch((e) => String(e));
      expect(job.status, JSON.stringify({ job, document: failed })).toBe('COMPLETED');
    }
    const text = (await api.get(`/api/v1/documents/${doc.id}/text`)).text;
    const detail = await api.get(`/api/v1/documents/${doc.id}`);
    report.ocr = {
      jobStatus: job.status,
      greekFound: text.includes('Καλημέρα'),
      englishFound: text.includes('integrity'),
      warnings: (detail.version?.warnings ?? []).map((w) => w.code),
      wordCount: detail.version?.word_count,
    };
    expect(report.ocr.greekFound).toBe(true);
    expect(report.ocr.englishFound).toBe(true);
    report.documentId = doc.id;

    // backup from the File menu (the confirmation dialog is answered by the test)
    await app.evaluate(async ({ dialog, Menu }) => {
      dialog.showMessageBox = async () => ({ response: 0 });
      Menu.getApplicationMenu().items[0].submenu.items[0].click();
    });
    const backups = path.join(profile, 'data', 'backups');
    await expect.poll(() => (fs.existsSync(backups) ? fs.readdirSync(backups).filter((f) => /^academicguard-manual-.*\.dump$/.test(f)).length : 0), { timeout: 120_000 }).toBe(1);
    report.backup = fs.readdirSync(backups);

    await app.close();
    // a clean exit stops PostgreSQL and every service
    expect(fs.existsSync(path.join(profile, 'data', 'pgdata', 'postmaster.pid'))).toBe(false);
    report.cleanExit = true;
  });

  test('a second start opens the app directly and keeps the data', async () => {
    const app = await launch();
    const t0 = Date.now();
    const page = await windowMatching(app, /^http:\/\/127\.0\.0\.1:47330\//, 300_000);
    report.secondStartSeconds = Math.round((Date.now() - t0) / 1000);
    expect(app.windows().some((w) => /first-admin/.test(w.url()))).toBe(false);
    await page.waitForURL(/\/login|\/$/);
    if (/\/login/.test(page.url())) await signIn(page);
    const kept = await inPage(page).get(`/api/v1/documents/${report.documentId}`);
    expect(kept.id).toBe(report.documentId);
    report.dataKept = true;
    // the secrets file is not plain JSON where the operating system can encrypt it
    const secrets = fs.readFileSync(path.join(profile, 'secrets.bin'));
    report.secretsEncrypted = secrets[0] !== 0x7b;
    // Windows always has DPAPI; on Linux it depends on a keyring (a CI display server has none)
    if (isWin) expect(report.secretsEncrypted).toBe(true);
    expect(secrets.toString('utf8')).not.toContain(admin.password);
    await app.close();
    expect(fs.existsSync(path.join(profile, 'data', 'pgdata', 'postmaster.pid'))).toBe(false);
  });
});
