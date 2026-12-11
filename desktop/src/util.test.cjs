const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const u = require('./util.cjs');
const { cliError, LocalStack } = require('./stack.cjs');

test('server addresses are normalised to an origin and refuse credentials and other schemes', () => {
  assert.equal(u.normalizeServerUrl(' ag.example.edu '), 'https://ag.example.edu');
  assert.equal(u.normalizeServerUrl('https://ag.example.edu:8443/login?x=1'), 'https://ag.example.edu:8443');
  assert.equal(u.normalizeServerUrl('http://192.168.1.20:3000'), 'http://192.168.1.20:3000');
  assert.throws(() => u.normalizeServerUrl(''), /διεύθυνση/);
  assert.throws(() => u.normalizeServerUrl('ftp://ag.example.edu'), /https/);
  assert.throws(() => u.normalizeServerUrl('javascript://alert(1)'), /https/);
  assert.throws(() => u.normalizeServerUrl('https://user:pw@ag.example.edu'), /κωδικό/);
});

test('plain HTTP only on this PC or a private network', () => {
  for (const ok of ['https://ag.example.edu', 'http://localhost:3000', 'http://127.0.0.1', 'http://10.1.2.3', 'http://192.168.0.5', 'http://172.20.0.1']) {
    assert.equal(u.isLocalOrPrivateHttp(ok), true, ok);
  }
  for (const bad of ['http://ag.example.edu', 'http://172.32.0.1', 'http://8.8.8.8']) assert.equal(u.isLocalOrPrivateHttp(bad), false, bad);
});

test('an AcademicGuard server is recognised by the shape of its public health check', () => {
  assert.equal(u.looksLikeAcademicGuardHealth({ status: 'ok', components: { database: 'ok', broker: 'ok', storage: 'ok' } }), true);
  assert.equal(u.looksLikeAcademicGuardHealth({ status: 'ok' }), false);
  assert.equal(u.looksLikeAcademicGuardHealth(null), false);
  assert.equal(u.looksLikeAcademicGuardHealth('<html>'), false);
});

test('generated secrets are long, random and URL-safe', () => {
  const a = u.randomSecret(48);
  assert.match(a, /^[A-Za-z0-9_-]{64}$/);
  assert.notEqual(a, u.randomSecret(48));
});

test('the backend environment: database job queue, no PC settings leaking in, password escaped', () => {
  process.env.AG_DATABASE_URL = 'postgresql://elsewhere/db';
  process.env.PYTHONPATH = '/somewhere';
  const rt = { python: path.join('/rt', 'python', 'bin', 'python3'), app: '/rt/app', tesseract: '/rt/tesseract/tesseract', tessdata: '/rt/tesseract/tessdata' };
  const env = u.backendEnv({ rt, dataDir: '/data', secretKey: 'k'.repeat(64), dbPassword: 'p@ss/w:rd', pgPort: 5555 });
  assert.equal(env.AG_DATABASE_URL, 'postgresql+psycopg://academicguard:p%40ss%2Fw%3Ard@127.0.0.1:5555/academicguard');
  assert.equal(env.AG_BROKER_URL, `sqla+${env.AG_DATABASE_URL}`);
  assert.equal(env.AG_ENVIRONMENT, 'production');
  assert.equal(env.AG_COOKIE_SECURE, 'true');
  assert.equal(env.AG_API_RATE_LIMIT_WRITE_PER_MINUTE, '0');
  assert.equal(env.AG_OCR_COMMAND, rt.tesseract);
  assert.equal(env.TESSDATA_PREFIX, rt.tessdata);
  assert.equal(env.AG_STORAGE_ROOT, path.join('/data', 'storage'));
  assert.equal(env.PYTHONPATH, undefined);
  assert.equal(Object.keys(env).filter((k) => k.startsWith('AG_')).includes('AG_SECRET_KEY'), true);
  delete process.env.AG_DATABASE_URL;
  delete process.env.PYTHONPATH;
});

test('old backups are pruned per kind, newest kept', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-backups-'));
  const names = ['20260101-000000', '20260102-000000', '20260103-000000'].map((s) => `academicguard-manual-${s}.dump`);
  for (const n of [...names, 'academicguard-before-update-20250101-000000.dump']) fs.writeFileSync(path.join(dir, n), '');
  assert.deepEqual(u.pruneBackups(dir, 'academicguard-manual-', 2), [names[0]]);
  assert.deepEqual(fs.readdirSync(dir).sort(), ['academicguard-before-update-20250101-000000.dump', names[1], names[2]]);
  fs.rmSync(dir, { recursive: true });
});

test('ports and stamps', async () => {
  const port = await u.freePort();
  assert.ok(port > 0 && port < 65536);
  assert.equal(await u.portIsFree(port), true);
  assert.match(u.stamp(new Date(2026, 11, 11, 9, 5, 7)), /^20261211-090507$/);
});

test('a missing runtime is reported in Greek, not as a crash', () => {
  assert.throws(() => u.readRuntime(path.join(os.tmpdir(), 'no-such-runtime')), /Εγκαταστήστε ξανά/);
});

test('CLI errors pass on the message and code only', () => {
  const err = cliError({ stderr: 'Traceback...\nerror: WEAK_PASSWORD: Password must be at least 12 characters {}\n' });
  assert.equal(err.code, 'WEAK_PASSWORD');
  assert.equal(err.message, 'WEAK_PASSWORD: Password must be at least 12 characters {}');
});

test('a data folder of another PostgreSQL major version is refused and left untouched', () => {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-pgver-'));
  try {
    fs.mkdirSync(path.join(dataDir, 'pgdata'));
    fs.writeFileSync(path.join(dataDir, 'pgdata', 'PG_VERSION'), '17\n');
    const stack = (pgMajor) => new LocalStack({ rt: { pgMajor }, dataDir, logDir: dataDir, secrets: {}, nodeExe: 'node', log: () => {} });
    assert.doesNotThrow(() => stack('17').checkDatabaseVersion());
    assert.doesNotThrow(() => stack(null).checkDatabaseVersion()); // a bundle without the field (development)
    assert.throws(() => stack('18').checkDatabaseVersion(), /PostgreSQL 17.*PostgreSQL 18.*δεν άλλαξαν/s);
    assert.equal(fs.readFileSync(path.join(dataDir, 'pgdata', 'PG_VERSION'), 'utf8'), '17\n');
  } finally {
    fs.rmSync(dataDir, { recursive: true, force: true });
  }
});
