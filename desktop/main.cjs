/**
 * AcademicGuard: Windows desktop app.
 *
 * Two ways to work, chosen on the start screen (and changeable from the "Σύνδεση" menu):
 *  - remote: open the institution's AcademicGuard server (e.g. https://academicguard.example.edu).
 *  - local:  run the whole server on this PC (src/stack.cjs), with its data in %APPDATA%\AcademicGuard\data
 *            (kept when the app is updated or uninstalled).
 *
 * The app updates itself from GitHub Releases (electron-updater). In local mode the database is backed up
 * (pg_dump) before an update is installed.
 */
const { app, BrowserWindow, Menu, dialog, ipcMain, net, safeStorage, session, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const { LocalStack } = require('./src/stack.cjs');
const { isLocalOrPrivateHttp, looksLikeAcademicGuardHealth, normalizeServerUrl, randomSecret, readRuntime } = require('./src/util.cjs');

const PRODUCT = 'AcademicGuard';
const UPDATE_EVERY_MS = 4 * 3600 * 1000;

// AG_DESKTOP_USER_DATA: a separate profile for tests (never set in normal use)
if (process.env.AG_DESKTOP_USER_DATA) app.setPath('userData', process.env.AG_DESKTOP_USER_DATA);
const userData = app.getPath('userData');
const dataDir = path.join(userData, 'data');
const logDir = path.join(userData, 'logs');
const configFile = path.join(userData, 'config.json');
const secretsFile = path.join(userData, 'secrets.bin');
const pages = path.join(__dirname, 'pages');

// Log file for support: %APPDATA%\AcademicGuard\logs\main.log (no passwords, no document text)
fs.mkdirSync(logDir, { recursive: true });
const logFile = path.join(logDir, 'main.log');
for (const level of ['log', 'error', 'warn']) {
  const original = console[level].bind(console);
  console[level] = (...args) => {
    original(...args);
    try {
      fs.appendFileSync(logFile, `${new Date().toISOString()} [${level}] ${args.map((a) => (a instanceof Error ? a.stack : String(a))).join(' ')}\n`);
    } catch {
      /* logging must never crash the app */
    }
  };
}

let mainWindow = null;
let setupWindow = null;
let stack = null;
let config = null;
let shuttingDown = false;
let shutdownDone = false;

// ---- Settings and secrets ------------------------------------------------------------------------

function readConfig() {
  try {
    const c = JSON.parse(fs.readFileSync(configFile, 'utf8'));
    if (c.mode === 'local') return { mode: 'local', adminCreated: c.adminCreated === true };
    if (c.mode === 'remote' && typeof c.serverUrl === 'string' && /^https?:\/\//.test(c.serverUrl)) return { mode: 'remote', serverUrl: c.serverUrl };
  } catch {
    /* no settings yet */
  }
  return null;
}

function writeConfig(c) {
  fs.mkdirSync(userData, { recursive: true });
  fs.writeFileSync(configFile, JSON.stringify(c, null, 2));
}

/**
 * The server secret and the database password of one-PC mode, made at first start. Encrypted with the Windows
 * user's key (DPAPI, through Electron safeStorage) when available; otherwise a file readable only by this user.
 */
function loadSecrets() {
  if (fs.existsSync(secretsFile)) {
    const raw = fs.readFileSync(secretsFile);
    const text = raw[0] === 0x7b /* { */ ? raw.toString('utf8') : safeStorage.decryptString(raw);
    return JSON.parse(text);
  }
  const secrets = { secretKey: randomSecret(48), dbPassword: randomSecret(24) };
  const json = JSON.stringify(secrets);
  fs.mkdirSync(userData, { recursive: true });
  if (safeStorage.isEncryptionAvailable()) fs.writeFileSync(secretsFile, safeStorage.encryptString(json));
  else {
    console.warn('Operating-system encryption unavailable: secrets stored in a file readable only by this user');
    fs.writeFileSync(secretsFile, json, { mode: 0o600 });
  }
  return secrets;
}

// ---- Remote server check ---------------------------------------------------------------------------

/** Ask the server for its public health check: proves it is an AcademicGuard server and that it works. */
async function probeServer(url) {
  if (!isLocalOrPrivateHttp(url)) return { ok: false, error: 'Η σύνδεση πρέπει να είναι ασφαλής (https://).' };
  try {
    const res = await net.fetch(`${url}/api/v1/system/health`, { signal: AbortSignal.timeout(10_000), redirect: 'error' });
    const body = await res.json().catch(() => null);
    if (!looksLikeAcademicGuardHealth(body)) return { ok: false, error: 'Η διεύθυνση δεν είναι server AcademicGuard.' };
    if (res.status !== 200) return { ok: false, error: 'Ο server AcademicGuard απάντησε, αλλά δεν λειτουργεί πλήρως αυτή τη στιγμή. Δοκιμάστε αργότερα ή ενημερώστε τον διαχειριστή.' };
    return { ok: true };
  } catch (e) {
    const msg = String(e?.message ?? e);
    if (/CERT|certificate|SSL/i.test(msg)) return { ok: false, error: 'Το πιστοποιητικό HTTPS του server δεν είναι έγκυρο.' };
    if (/NAME_NOT_RESOLVED/i.test(msg)) return { ok: false, error: 'Η διεύθυνση δεν βρέθηκε (DNS). Ελέγξτε ότι γράφτηκε σωστά.' };
    if (/timeout|TIMED_OUT|abort/i.test(msg)) return { ok: false, error: 'Ο server δεν απαντά (χρονικό όριο).' };
    return { ok: false, error: `Δεν έγινε σύνδεση: ${msg}` };
  }
}

// ---- Windows ---------------------------------------------------------------------------------------

function buildMenu() {
  const local = config?.mode === 'local';
  const template = [
    {
      label: 'Αρχείο',
      submenu: [
        ...(local
          ? [
              { label: 'Αντίγραφο ασφαλείας τώρα', enabled: Boolean(stack?.pgPort), click: () => void manualBackup() },
              { label: 'Άνοιγμα φακέλου δεδομένων', click: () => shell.openPath(dataDir) },
              { type: 'separator' },
            ]
          : []),
        { label: 'Άνοιγμα φακέλου καταγραφής', click: () => shell.openPath(logDir) },
        { type: 'separator' },
        { label: 'Έξοδος', role: 'quit' },
      ],
    },
    {
      label: 'Επεξεργασία',
      submenu: [
        { label: 'Αναίρεση', role: 'undo' },
        { label: 'Επανάληψη', role: 'redo' },
        { type: 'separator' },
        { label: 'Αποκοπή', role: 'cut' },
        { label: 'Αντιγραφή', role: 'copy' },
        { label: 'Επικόλληση', role: 'paste' },
        { label: 'Επιλογή όλων', role: 'selectAll' },
      ],
    },
    {
      label: 'Προβολή',
      submenu: [
        { label: 'Ανανέωση', role: 'reload' },
        { type: 'separator' },
        { label: 'Κανονικό μέγεθος', role: 'resetZoom' },
        { label: 'Μεγέθυνση', role: 'zoomIn' },
        { label: 'Σμίκρυνση', role: 'zoomOut' },
        { type: 'separator' },
        { label: 'Πλήρης οθόνη', role: 'togglefullscreen' },
      ],
    },
    {
      label: 'Σύνδεση',
      submenu: [
        { label: config?.mode === 'remote' ? `Server: ${config.serverUrl}` : 'Μόνο αυτός ο υπολογιστής', enabled: false },
        { label: 'Αλλαγή server ή τοπικής χρήσης…', click: () => openSetup() },
      ],
    },
    {
      label: 'Βοήθεια',
      submenu: [
        { label: 'Έλεγχος για ενημερώσεις', click: () => void checkForUpdates(true) },
        { type: 'separator' },
        {
          label: `Σχετικά με το ${PRODUCT}`,
          click: () =>
            dialog.showMessageBox(mainWindow ?? undefined, {
              title: PRODUCT,
              message: `${PRODUCT} ${app.getVersion()}`,
              detail: config?.mode === 'remote' ? `Σύνδεση στον server:\n${config.serverUrl}` : `Φάκελος δεδομένων:\n${dataDir}`,
            }),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

const sameOrigin = (a, b) => {
  try {
    return new URL(a).origin === new URL(b).origin;
  } catch {
    return false;
  }
};

/** A window for one of the app's own pages (setup, start, first administrator, offline). */
function pageWindow(options, mode) {
  return new BrowserWindow({
    icon: path.join(__dirname, 'icon.png'),
    backgroundColor: '#f3f4f6',
    ...options,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      sandbox: true,
      spellcheck: false,
      additionalArguments: [`--ag-mode=${mode}`, `--ag-version=${app.getVersion()}`],
    },
  });
}

/** The main window. AcademicGuard's own pages get no bridge to this app (no preload). */
function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    show: false,
    title: PRODUCT,
    icon: path.join(__dirname, 'icon.png'),
    backgroundColor: '#f3f4f6',
    webPreferences: { contextIsolation: true, sandbox: true, spellcheck: false },
  });
  mainWindow.once('ready-to-show', () => {
    mainWindow.maximize();
    mainWindow.show();
  });
  mainWindow.on('closed', () => (mainWindow = null));
  return mainWindow;
}

/** Keep the main window on its server: other links open in the normal browser. */
function confine(win, origin) {
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (!sameOrigin(url, origin) && /^https?:/i.test(url)) void shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, target) => {
    if (sameOrigin(target, origin) || target.startsWith('file:')) return;
    event.preventDefault();
    if (/^https?:/i.test(target)) void shell.openExternal(target);
  });
}

function openSetup() {
  if (setupWindow) {
    setupWindow.focus();
    return;
  }
  setupWindow = pageWindow({ width: 920, height: 700, title: `${PRODUCT}: σύνδεση`, parent: mainWindow ?? undefined, modal: Boolean(mainWindow) }, 'setup');
  setupWindow.setMenuBarVisibility(false);
  setupWindow.on('closed', () => {
    setupWindow = null;
    if (!config && !mainWindow && !startWindow) app.quit();
  });
  void setupWindow.loadFile(path.join(pages, 'setup.html'), {
    query: { mode: config?.mode ?? '', server: config?.serverUrl ?? '', localData: fs.existsSync(path.join(dataDir, 'pgdata')) ? '1' : '' },
  });
}

// ---- Bridge (preload.cjs) --------------------------------------------------------------------------

/** IPC only from the app's own pages (files inside the app). */
function trusted(event) {
  const url = event.senderFrame?.url ?? '';
  if (!url.startsWith('file:')) return false;
  try {
    return path.resolve(decodeURIComponent(new URL(url).pathname.replace(/^\/([A-Za-z]:)/, '$1'))).startsWith(pages);
  } catch {
    return false;
  }
}

function handle(channel, fn) {
  ipcMain.handle(channel, (event, ...args) => {
    if (!trusted(event)) throw new Error('Not allowed');
    return fn(...args);
  });
}

handle('ag:test-server', async (input) => {
  let url;
  try {
    url = normalizeServerUrl(input);
  } catch (e) {
    return { ok: false, error: e.message };
  }
  return { ...(await probeServer(url)), url };
});

handle('ag:use-server', async (input) => {
  let url;
  try {
    url = normalizeServerUrl(input);
  } catch (e) {
    return { ok: false, error: e.message };
  }
  const probe = await probeServer(url);
  if (!probe.ok) return probe;
  writeConfig({ mode: 'remote', serverUrl: url });
  setTimeout(() => restartApp(), 50);
  return { ok: true };
});

handle('ag:use-local', async () => {
  const previous = readConfig();
  writeConfig({ mode: 'local', adminCreated: previous?.mode === 'local' ? previous.adminCreated : false });
  setTimeout(() => restartApp(), 50);
  return { ok: true };
});

handle('ag:create-admin', async (form) => {
  if (config?.mode !== 'local' || !stack) return { ok: false, error: 'Μη διαθέσιμο.' };
  const f = form && typeof form === 'object' ? form : {};
  const institution = String(f.institution ?? '').trim();
  const name = String(f.name ?? '').trim();
  const email = String(f.email ?? '').trim();
  const password = String(f.password ?? '');
  if (!institution || !name || !email || !password) return { ok: false, error: 'Συμπληρώστε όλα τα πεδία.' };
  try {
    await stack.createFirstAdmin({ institution, name, email, password });
  } catch (err) {
    console.warn(`First administrator not created: ${err.code ?? 'error'}`);
    return { ok: false, error: err.message };
  }
  config = { ...config, adminCreated: true };
  writeConfig(config);
  console.log('First administrator created');
  setTimeout(() => void showWebApp(), 50);
  return { ok: true };
});

handle('ag:change-server', async () => openSetup());
handle('ag:open-logs', async () => shell.openPath(logDir));
handle('ag:quit', async () => app.quit());

// ---- Automatic updates -------------------------------------------------------------------------------

let updater = null;
let updateState = { state: 'idle' };

function initUpdater() {
  // Development copies and test builds have nothing to update from.
  if (!app.isPackaged && !process.env.AG_UPDATE_URL) {
    updateState = { state: 'disabled', message: 'Αντίγραφο ανάπτυξης: χωρίς αυτόματες ενημερώσεις.' };
    return;
  }
  if (process.env.AG_NO_UPDATES === '1') {
    updateState = { state: 'disabled', message: 'Οι αυτόματες ενημερώσεις είναι απενεργοποιημένες.' };
    return;
  }
  ({ autoUpdater: updater } = require('electron-updater'));
  updater.logger = { info: (m) => console.log('[update]', m), warn: (m) => console.warn('[update]', m), error: (m) => console.error('[update]', m), debug: () => {} };
  updater.autoDownload = true;
  // installed on quit only after a backup: see before-quit
  updater.autoInstallOnAppQuit = false;
  updater.disableDifferentialDownload = true;
  updater.disableWebInstaller = true;
  if (process.env.AG_UPDATE_URL) updater.setFeedURL({ provider: 'generic', url: process.env.AG_UPDATE_URL });
  updater.on('checking-for-update', () => (updateState = { state: 'checking' }));
  updater.on('update-not-available', () => (updateState = { state: 'up-to-date' }));
  updater.on('update-available', (info) => (updateState = { state: 'downloading', version: info.version }));
  updater.on('update-downloaded', (info) => {
    updateState = { state: 'downloaded', version: info.version };
    void dialog
      .showMessageBox(mainWindow ?? undefined, {
        type: 'info',
        title: PRODUCT,
        message: `Η νέα έκδοση ${info.version} είναι έτοιμη.`,
        detail:
          (config?.mode === 'local' ? 'Πριν από την εγκατάσταση γίνεται αντίγραφο ασφαλείας της βάσης δεδομένων. ' : '') +
          'Θα εγκατασταθεί με επανεκκίνηση της εφαρμογής. Αν επιλέξετε «Αργότερα», θα εγκατασταθεί όταν κλείσετε την εφαρμογή.',
        buttons: ['Επανεκκίνηση τώρα', 'Αργότερα'],
        defaultId: 0,
        cancelId: 1,
      })
      .then((r) => r.response === 0 && installUpdateNow());
  });
  updater.on('error', (e) => (updateState = { state: 'error', message: String(e?.message ?? e).split('\n')[0].slice(0, 200) }));
  setTimeout(() => void checkForUpdates(false), 30_000);
  setInterval(() => void checkForUpdates(false), UPDATE_EVERY_MS).unref();
}

async function checkForUpdates(interactive) {
  if (!updater) {
    if (interactive) await dialog.showMessageBox(mainWindow ?? undefined, { message: updateState.message ?? 'Οι αυτόματες ενημερώσεις δεν είναι διαθέσιμες.' });
    return;
  }
  if (updateState.state === 'downloading' || updateState.state === 'downloaded') {
    if (interactive) await dialog.showMessageBox(mainWindow ?? undefined, { message: `Η έκδοση ${updateState.version} κατεβαίνει ή είναι έτοιμη για εγκατάσταση.` });
    return;
  }
  try {
    await updater.checkForUpdates();
  } catch (e) {
    updateState = { state: 'error', message: String(e?.message ?? e).split('\n')[0].slice(0, 200) };
  }
  if (!interactive) return;
  if (updateState.state === 'up-to-date') await dialog.showMessageBox(mainWindow ?? undefined, { message: `Έχετε την πιο πρόσφατη έκδοση (${app.getVersion()}).` });
  else if (updateState.state === 'error') await dialog.showMessageBox(mainWindow ?? undefined, { type: 'warning', message: 'Ο έλεγχος για ενημερώσεις δεν έγινε.', detail: updateState.message });
}

async function installUpdateNow() {
  if (!updater || updateState.state !== 'downloaded') return;
  console.log(`Installing update ${updateState.version}`);
  await shutdown('before-update');
  shutdownDone = true;
  updater.quitAndInstall(true, true);
}

// ---- Start and stop -------------------------------------------------------------------------------------

async function manualBackup() {
  try {
    const file = await stack.backup('manual');
    const r = await dialog.showMessageBox(mainWindow ?? undefined, {
      message: 'Το αντίγραφο ασφαλείας της βάσης δεδομένων δημιουργήθηκε.',
      detail: `${file}\n\nΤα αρχεία των εργασιών βρίσκονται στον φάκελο ${path.join(dataDir, 'storage')}: αντιγράψτε και αυτόν για πλήρες αντίγραφο.`,
      buttons: ['Εντάξει', 'Άνοιγμα φακέλου'],
    });
    if (r.response === 1) void shell.showItemInFolder(file);
  } catch (err) {
    console.error('Backup failed', err);
    dialog.showErrorBox(PRODUCT, `Το αντίγραφο ασφαλείας δεν δημιουργήθηκε.\n\n${err.message}`);
  }
}

/** Local mode: a database backup before an update, then everything stops. */
async function shutdown(reason) {
  if (!stack) return;
  if (reason === 'before-update' && stack.pgPort) {
    try {
      await stack.backup('before-update', 5);
    } catch (err) {
      console.error('Backup before update failed', err);
    }
  }
  try {
    await stack.stop();
  } catch (err) {
    console.error('Stop failed', err);
  }
  stack = null;
}

function restartApp() {
  if (process.env.AG_NO_RELAUNCH !== '1') app.relaunch();
  app.quit();
}

let startWindow = null;

/** The web app in the main window (a window without the bridge); the start window closes when it shows. */
async function showWebApp() {
  createMainWindow();
  confine(mainWindow, stack.webUrl);
  const w = startWindow;
  startWindow = null;
  mainWindow.once('show', () => w?.destroy());
  // first use: the public pages (sign-in) in Greek; the language switch of the web app changes it ("ag-lang")
  mainWindow.webContents.once('did-finish-load', () => {
    void mainWindow?.webContents
      .executeJavaScript("(() => { try { if (!localStorage.getItem('ag-lang')) { localStorage.setItem('ag-lang', 'el'); location.reload(); } } catch {} })()")
      .catch(() => {});
  });
  await mainWindow.loadURL(`${stack.webUrl}/`);
}

async function startLocal() {
  const rt = readRuntime(process.env.AG_DESKTOP_RUNTIME || path.join(process.resourcesPath, 'runtime'));
  console.log(`Runtime: ${JSON.stringify(rt.versions)}`);
  startWindow = pageWindow({ width: 1400, height: 900, minWidth: 900, minHeight: 600, show: false, title: PRODUCT }, 'start');
  startWindow.once('ready-to-show', () => {
    startWindow.maximize();
    startWindow.show();
  });
  startWindow.on('closed', () => {
    if (startWindow && !mainWindow) app.quit();
    startWindow = null;
  });
  await startWindow.loadFile(path.join(pages, 'start.html'));
  const step = (key) => startWindow?.webContents.send('ag:start-step', key);
  stack = new LocalStack({ rt, dataDir, logDir, secrets: loadSecrets(), nodeExe: process.execPath, log: (m) => console.log(m) });
  try {
    await stack.start(step);
  } catch (err) {
    console.error('Local server did not start', err);
    startWindow?.webContents.send('ag:start-failed', { message: err.message, logDir });
    return;
  }
  buildMenu();
  if (!config.adminCreated) await startWindow.loadFile(path.join(pages, 'first-admin.html'));
  else await showWebApp();
}

async function boot() {
  // nothing on the AcademicGuard pages may use the camera, microphone, location, notifications...
  session.defaultSession.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  config = readConfig();
  if (!config && process.env.AG_DESKTOP_MODE === 'local') config = { mode: 'local', adminCreated: false };
  buildMenu();
  initUpdater();
  if (!config) return openSetup();
  try {
    if (config.mode === 'remote') {
      console.log(`Opening server ${config.serverUrl}`);
      createMainWindow();
      confine(mainWindow, config.serverUrl);
      // no connection: a page of the app (no bridge) that goes back to the server by itself
      mainWindow.webContents.on('did-fail-load', (_e, code, description, failedUrl, isMainFrame) => {
        if (!isMainFrame || code === -3 || !sameOrigin(failedUrl, config.serverUrl)) return;
        console.warn(`Load failed (${code} ${description})`);
        void mainWindow?.loadFile(path.join(pages, 'offline.html'), { query: { url: config.serverUrl, error: description } });
      });
      await mainWindow.loadURL(`${config.serverUrl}/`).catch(() => {});
    } else {
      await startLocal();
    }
  } catch (err) {
    console.error('Startup failed', err);
    dialog.showErrorBox(PRODUCT, `Η εφαρμογή δεν μπόρεσε να ξεκινήσει.\n\n${err && err.message ? err.message : err}\n\nΑρχεία καταγραφής: ${logDir}`);
    await shutdown('error');
    app.exit(1);
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.setAppUserModelId('gr.academicguard.desktop');
  app.on('second-instance', () => {
    const w = mainWindow ?? startWindow ?? setupWindow;
    if (w) {
      if (w.isMinimized()) w.restore();
      w.focus();
    }
  });
  app.whenReady().then(boot);
  app.on('window-all-closed', () => app.quit());

  // On exit: stop the local server cleanly (PostgreSQL included); an update downloaded earlier is installed
  // only after a backup of the database.
  app.on('before-quit', (event) => {
    if (shutdownDone) return;
    event.preventDefault();
    if (shuttingDown) return;
    shuttingDown = true;
    const pendingUpdate = updater && updateState.state === 'downloaded';
    void shutdown(pendingUpdate ? 'before-update' : 'quit').finally(() => {
      shutdownDone = true;
      if (pendingUpdate) updater.quitAndInstall(true, false);
      else app.quit();
    });
  });
}
