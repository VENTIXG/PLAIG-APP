/**
 * One-PC mode: the whole AcademicGuard server on this computer, without Docker or Redis.
 *
 *   PostgreSQL  data\pgdata, 127.0.0.1 only, a free port each start, random password made at first start
 *   migrate     python -m ag_core migrate, then recover-jobs (jobs cut off by the last exit are re-queued)
 *   API         uvicorn on 127.0.0.1:47331
 *   worker      celery --pool solo (Windows), job queue in PostgreSQL; extraction runs in its own sandbox
 *   beat        celery beat (periodic recovery, retention, storage purge)
 *   web         the Next.js server, run by this app's own Node (ELECTRON_RUN_AS_NODE), on 127.0.0.1:47330
 *
 * Nothing listens on another network interface. Logs: %APPDATA%\AcademicGuard\logs\<service>.log (the backend
 * logs no document text).
 */
const { spawn, execFile } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { API_PORT, WEB_PORT, backendEnv, freePort, pgExe, portIsFree, pruneBackups, rotateLog, stamp } = require('./util.cjs');

const isWin = process.platform === 'win32';

function run(file, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = execFile(file, args, { windowsHide: true, maxBuffer: 16 * 1024 * 1024, ...options }, (err, stdout, stderr) => {
      if (err) {
        err.stdout = String(stdout ?? '');
        err.stderr = String(stderr ?? '');
        reject(err);
      } else resolve({ stdout: String(stdout), stderr: String(stderr) });
    });
    if (options.input !== undefined) {
      child.stdin.end(options.input);
    }
  });
}

/**
 * Run a program that starts a background server (pg_ctl start) and wait only for the program itself to exit.
 * On Windows the server inherits pg_ctl's output handles: with pipes (execFile) Node would wait for them to close,
 * that is until the server stops or the timeout ends (the start took 180 s). The output goes to a file instead.
 */
function runToFile(file, args, { env, outFile, timeoutMs }) {
  return new Promise((resolve, reject) => {
    const fd = fs.openSync(outFile, 'w');
    let child;
    try {
      child = spawn(file, args, { env, windowsHide: true, stdio: ['ignore', fd, fd] });
    } finally {
      fs.closeSync(fd);
    }
    const timer = setTimeout(() => child.kill(), timeoutMs);
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    child.on('exit', (code, signal) => {
      clearTimeout(timer);
      if (code === 0) return resolve();
      const err = new Error(`${path.basename(file)} exited with ${code ?? signal}`);
      try {
        err.stderr = fs.readFileSync(outFile, 'utf8').slice(-2000);
      } catch {
        err.stderr = '';
      }
      reject(err);
    });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Kill a process and its children (uvicorn and celery start none in this mode, but be thorough). */
function killTree(pid) {
  if (!pid) return Promise.resolve();
  if (isWin) {
    return new Promise((resolve) => execFile('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true }, () => resolve()));
  }
  try {
    process.kill(pid, 'SIGTERM');
  } catch {
    /* already gone */
  }
  return Promise.resolve();
}

class LocalStack {
  /**
   * @param {object} o
   * @param {object} o.rt         runtime manifest (util.readRuntime)
   * @param {string} o.dataDir    %APPDATA%\AcademicGuard\data
   * @param {string} o.logDir     %APPDATA%\AcademicGuard\logs
   * @param {{secretKey: string, dbPassword: string}} o.secrets
   * @param {string} o.nodeExe    the Electron binary (runs the web server as Node)
   * @param {(msg: string) => void} o.log
   */
  constructor({ rt, dataDir, logDir, secrets, nodeExe, log }) {
    Object.assign(this, { rt, dataDir, logDir, secrets, nodeExe, log });
    this.pgData = path.join(dataDir, 'pgdata');
    this.runDir = path.join(dataDir, 'run');
    this.backupDir = path.join(dataDir, 'backups');
    this.children = new Map();
    this.stopping = false;
    this.pgPort = null;
    this.webUrl = `http://127.0.0.1:${WEB_PORT}`;
    this.apiUrl = `http://127.0.0.1:${API_PORT}`;
  }

  env() {
    return backendEnv({ rt: this.rt, dataDir: this.dataDir, pgPort: this.pgPort, ...this.secrets });
  }

  pgEnv() {
    const env = { ...process.env, PGPASSWORD: this.secrets.dbPassword, PGHOST: '127.0.0.1', PGUSER: 'academicguard' };
    if (this.pgPort) env.PGPORT = String(this.pgPort);
    delete env.PGDATABASE;
    delete env.PGSERVICE;
    return env;
  }

  /** Run the administration CLI of the bundled backend (python -m ag_core ...). */
  cli(args, { input } = {}) {
    return run(this.rt.python, ['-m', 'ag_core', ...args], { cwd: this.rt.app, env: this.env(), input, timeout: 10 * 60 * 1000 });
  }

  // ---- PostgreSQL ------------------------------------------------------------------------------

  hasDatabase() {
    return fs.existsSync(path.join(this.pgData, 'PG_VERSION'));
  }

  /** A data folder opens only with the PostgreSQL major version that created it: refuse, never touch the data. */
  checkDatabaseVersion() {
    if (!this.rt.pgMajor) return;
    const made = fs.readFileSync(path.join(this.pgData, 'PG_VERSION'), 'utf8').trim();
    if (made !== String(this.rt.pgMajor)) {
      throw new Error(`Τα δεδομένα δημιουργήθηκαν με PostgreSQL ${made}, ενώ αυτή η έκδοση της εφαρμογής έχει PostgreSQL ` +
        `${this.rt.pgMajor}. Τα δεδομένα δεν άλλαξαν. Εγκαταστήστε ξανά την προηγούμενη έκδοση της εφαρμογής ` +
        `ή επαναφέρετε ένα αντίγραφο ασφαλείας (docs/WINDOWS_APP.md).`);
    }
  }

  async initDatabase() {
    this.log('Creating the database (first start)');
    fs.mkdirSync(this.dataDir, { recursive: true });
    const pwfile = path.join(this.runDir, `pw-${process.pid}.txt`);
    fs.mkdirSync(this.runDir, { recursive: true });
    fs.writeFileSync(pwfile, this.secrets.dbPassword, { mode: 0o600 });
    try {
      await run(pgExe(this.rt.pgBin, 'initdb'), ['-D', this.pgData, '-U', 'academicguard', `--pwfile=${pwfile}`, '-A', 'scram-sha-256',
        '-E', 'UTF8', '--no-locale'], { env: this.pgEnv(), timeout: 5 * 60 * 1000 });
    } finally {
      fs.rmSync(pwfile, { force: true });
    }
    // only this computer, and no Unix socket (the port changes each start; it is passed on the command line)
    fs.appendFileSync(path.join(this.pgData, 'postgresql.conf'), [
      '',
      '# AcademicGuard desktop (one-PC mode)',
      "listen_addresses = '127.0.0.1'",
      "unix_socket_directories = ''",
      'max_connections = 40',
      "log_destination = 'stderr'",
      "timezone = 'UTC'",
      '',
    ].join('\n'));
  }

  async pgCtl(args, timeoutMs = 120_000) {
    return run(pgExe(this.rt.pgBin, 'pg_ctl'), ['-D', this.pgData, ...args], { env: this.pgEnv(), timeout: timeoutMs });
  }

  async startDatabase() {
    // a server left running by a crash of the app holds the data folder: stop it first
    try {
      await this.pgCtl(['status']);
      this.log('PostgreSQL from an earlier run is still running: stopping it');
      await this.pgCtl(['stop', '-m', 'fast', '-w']);
    } catch {
      /* not running (pg_ctl status exits 3) */
    }
    this.pgPort = await freePort();
    const logFile = path.join(this.logDir, 'postgres.log');
    rotateLog(logFile);
    await runToFile(pgExe(this.rt.pgBin, 'pg_ctl'), ['-D', this.pgData, 'start', '-w', '-t', '120', '-l', logFile, '-o', `-p ${this.pgPort}`],
      { env: this.pgEnv(), outFile: path.join(this.logDir, 'pg_ctl.log'), timeoutMs: 180_000 });
    this.log(`PostgreSQL running on 127.0.0.1:${this.pgPort}`);
    // the application database (created once; initdb makes only "postgres")
    const { stdout } = await run(pgExe(this.rt.pgBin, 'psql'), ['-d', 'postgres', '-tAc', "SELECT 1 FROM pg_database WHERE datname = 'academicguard'"],
      { env: this.pgEnv(), timeout: 60_000 });
    if (stdout.trim() !== '1') await run(pgExe(this.rt.pgBin, 'createdb'), ['academicguard'], { env: this.pgEnv(), timeout: 60_000 });
  }

  async stopDatabase() {
    if (!this.hasDatabase()) return;
    try {
      await this.pgCtl(['stop', '-m', 'fast', '-w', '-t', '60'], 90_000);
      this.log('PostgreSQL stopped');
    } catch (err) {
      this.log(`PostgreSQL stop: ${String(err.stderr || err.message).trim()}`);
    }
  }

  // ---- Services --------------------------------------------------------------------------------

  /** Start a long-running service; it is restarted (up to 5 times) if it exits on its own. */
  startService(name, file, args, { cwd, env }) {
    const logFile = path.join(this.logDir, `${name}.log`);
    rotateLog(logFile);
    let restarts = 0;
    const launch = () => {
      const out = fs.openSync(logFile, 'a');
      const child = spawn(file, args, { cwd, env, windowsHide: true, stdio: ['ignore', out, out] });
      fs.closeSync(out);
      this.children.set(name, child);
      fs.writeFileSync(path.join(this.runDir, `${name}.pid`), String(child.pid));
      child.on('exit', (code, signal) => {
        if (this.children.get(name) === child) this.children.delete(name);
        if (this.stopping) return;
        this.log(`${name} exited (${code ?? signal})`);
        if (restarts < 5) {
          restarts += 1;
          setTimeout(() => !this.stopping && launch(), 2000 * restarts);
        } else {
          this.log(`${name} keeps failing: not restarted again (see ${logFile})`);
        }
      });
      child.on('error', (err) => this.log(`${name} could not start: ${err.message}`));
    };
    launch();
  }

  /** Processes of an earlier run that did not exit (the app was killed): stop them before using their ports. */
  async stopLeftovers() {
    if (!fs.existsSync(this.runDir)) return;
    for (const f of fs.readdirSync(this.runDir).filter((x) => x.endsWith('.pid'))) {
      const pid = Number(fs.readFileSync(path.join(this.runDir, f), 'utf8'));
      fs.rmSync(path.join(this.runDir, f), { force: true });
      if (!pid || !(await this.isOurProcess(pid))) continue;
      this.log(`Stopping ${f.replace('.pid', '')} left over from an earlier run (pid ${pid})`);
      await killTree(pid);
    }
  }

  /** Only a process that runs one of this app's programs (a reused process id belongs to someone else). */
  async isOurProcess(pid) {
    const mine = [this.rt.python, this.nodeExe].map((p) => path.basename(p).toLowerCase());
    try {
      if (isWin) {
        const { stdout } = await run('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH']);
        const image = (stdout.split(',')[0] || '').replace(/"/g, '').trim().toLowerCase();
        return mine.includes(image);
      }
      const exe = fs.readlinkSync(`/proc/${pid}/exe`);
      return mine.includes(path.basename(exe).toLowerCase()) || /python/.test(path.basename(exe));
    } catch {
      return false;
    }
  }

  async waitFor(url, what, timeoutMs, okStatuses = [200]) {
    const until = Date.now() + timeoutMs;
    let last = '';
    while (Date.now() < until) {
      if (this.stopping) throw new Error('stopped');
      try {
        const res = await fetch(url, { signal: AbortSignal.timeout(5000), redirect: 'manual' });
        if (okStatuses.includes(res.status)) return;
        last = `HTTP ${res.status}`;
      } catch (err) {
        last = err.cause?.code || err.message;
      }
      await sleep(750);
    }
    throw new Error(`${what} did not start in time (${last}).`);
  }

  /**
   * Start everything. `step(key)` reports progress to the start screen:
   * database, migrate, services, ready.
   */
  async start(step = () => {}) {
    for (const dir of [this.dataDir, this.logDir, this.runDir, this.backupDir, path.join(this.dataDir, 'storage')]) fs.mkdirSync(dir, { recursive: true });
    await this.stopLeftovers();
    for (const port of [WEB_PORT, API_PORT]) {
      if (!(await portIsFree(port))) {
        throw new Error(`Η θύρα ${port} του υπολογιστή χρησιμοποιείται από άλλο πρόγραμμα. Κλείστε το και ξεκινήστε ξανά την εφαρμογή.`);
      }
    }
    const t0 = Date.now();
    const took = (what) => this.log(`${what} (${((Date.now() - t0) / 1000).toFixed(1)} s after start)`);
    step('database');
    if (!this.hasDatabase()) await this.initDatabase();
    else this.checkDatabaseVersion();
    await this.startDatabase();
    took('Database ready');

    step('migrate');
    await this.cli(['migrate']);
    took('Migrations done');
    await this.cli(['recover-jobs']);
    took('Interrupted jobs checked');

    step('services');
    const env = this.env();
    const py = this.rt.python;
    this.startService('api', py, ['-m', 'uvicorn', 'ag_api.main:create_app', '--factory', '--host', '127.0.0.1', '--port', String(API_PORT),
      '--no-server-header'], { cwd: this.rt.app, env });
    this.startService('worker', py, ['-m', 'celery', '-A', 'ag_worker.main', 'worker', '--pool', 'solo', '--concurrency', '1',
      '--queues', 'academicguard', '--loglevel', 'INFO', '--without-gossip', '--without-mingle', '--without-heartbeat',
      '--hostname', 'desktop@%h'], { cwd: this.rt.app, env });
    this.startService('beat', py, ['-m', 'celery', '-A', 'ag_worker.main', 'beat', '--loglevel', 'INFO',
      '--schedule', path.join(this.runDir, 'celerybeat-schedule')], { cwd: this.rt.app, env });
    const webEnv = {
      ...['SYSTEMROOT', 'TEMP', 'TMP', 'PATH', 'HOME', 'USERPROFILE'].reduce((acc, k) => (process.env[k] ? { ...acc, [k]: process.env[k] } : acc), {}),
      ELECTRON_RUN_AS_NODE: '1',
      NODE_ENV: 'production',
      NEXT_TELEMETRY_DISABLED: '1',
      PORT: String(WEB_PORT),
      HOSTNAME: '127.0.0.1',
    };
    this.startService('web', this.nodeExe, [path.join(this.rt.web, 'server.js')], { cwd: this.rt.web, env: webEnv });

    await this.waitFor(`${this.apiUrl}/api/v1/system/health`, 'The API', 180_000);
    took('API ready');
    await this.waitFor(`${this.webUrl}/login`, 'The web interface', 120_000);
    took('Web interface ready');
    step('ready');
    this.log(`Ready on ${this.webUrl}`);
  }

  /** First start: the institution and its administrator, with the password the user chose (never a default). */
  async createFirstAdmin({ institution, name, email, password }) {
    try {
      await this.cli(['create-institution', '--name', institution, '--slug', 'local']);
    } catch (err) {
      if (!/INSTITUTION_EXISTS/.test(err.stderr)) throw cliError(err);
    }
    try {
      await this.cli(['create-admin', '--email', email, '--name', name, '--institution', 'local', '--password-stdin'], { input: `${password}\n` });
    } catch (err) {
      throw cliError(err);
    }
  }

  /** pg_dump of the database into data\backups (custom format; restore with pg_restore). Files stay in data\storage. */
  async backup(kind = 'manual', keep = 10) {
    if (!this.pgPort) throw new Error('Η βάση δεδομένων δεν λειτουργεί.');
    fs.mkdirSync(this.backupDir, { recursive: true });
    const file = path.join(this.backupDir, `academicguard-${kind}-${stamp()}.dump`);
    await run(pgExe(this.rt.pgBin, 'pg_dump'), ['-d', 'academicguard', '-Fc', '-f', file], { env: this.pgEnv(), timeout: 30 * 60 * 1000 });
    pruneBackups(this.backupDir, `academicguard-${kind}-`, keep);
    this.log(`Backup written: ${path.basename(file)}`);
    return file;
  }

  async stop() {
    this.stopping = true;
    const kids = [...this.children.entries()];
    this.children.clear();
    await Promise.all(kids.map(([, child]) => killTree(child.pid)));
    // give Windows a moment to release the files of the killed processes
    await sleep(isWin ? 1000 : 300);
    for (const [name] of kids) fs.rmSync(path.join(this.runDir, `${name}.pid`), { force: true });
    await this.stopDatabase();
  }
}

/** The CLI prints "error: CODE: message {details}" on stderr: pass on the message only (it holds no password). */
function cliError(err) {
  const line = String(err.stderr || '').split('\n').find((l) => l.startsWith('error:')) || String(err.stderr || err.message).trim().split('\n').pop();
  const e = new Error(line.replace(/^error:\s*/, ''));
  e.code = (line.match(/^error:\s*([A-Z_]+):/) || [])[1];
  return e;
}

module.exports = { LocalStack, cliError };
