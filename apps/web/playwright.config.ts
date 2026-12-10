import { defineConfig, devices } from "@playwright/test";

// End-to-end tests against the REAL stack: Next.js (E2E_BASE_URL, default :3000) proxying to the
// FastAPI backend, a Celery worker, PostgreSQL and Redis, seeded by tests/e2e/seed.py.
// No request is intercepted or mocked. See docs/FRONTEND.md §End-to-end tests for the set-up.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  outputDir: "test-results",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "off",
    screenshot: "only-on-failure",
    locale: "en-GB",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, testIgnore: /(mobile|tablet)\.spec/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, testMatch: /mobile\.spec/ },
    // iPad Mini viewport and touch, rendered with Chromium (the only browser installed here)
    { name: "tablet", use: { ...devices["iPad Mini"], browserName: "chromium" }, testMatch: /tablet\.spec/ },
  ],
});
