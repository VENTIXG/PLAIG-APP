import { defineConfig } from '@playwright/test';

// The desktop app end to end: one test file, run in order, on a fresh profile (see desktop.spec.mjs).
export default defineConfig({
  testDir: '.',
  testMatch: /.*\.spec\.mjs/,
  workers: 1,
  fullyParallel: false,
  timeout: 20 * 60 * 1000,
  expect: { timeout: 30_000 },
  reporter: [['list']],
  outputDir: process.env.AG_E2E_OUTPUT || 'test-results',
});
