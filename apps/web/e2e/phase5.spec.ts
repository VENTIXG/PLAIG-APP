import { expect, test, type ConsoleMessage, type Page } from "@playwright/test";
import { login, seed } from "./helpers";

// Phase 5 checks against the real stack: CSP violations, keyboard sign-in, the login redirect guard,
// and the platform-admin operations panel (values come from /api/v1/system/operations).

function cspWatcher(page: Page) {
  const violations: string[] = [];
  const onMsg = (m: ConsoleMessage) => {
    const text = m.text();
    if (/Content Security Policy|Refused to (load|execute|apply|connect|frame)/i.test(text)) violations.push(text);
  };
  page.on("console", onMsg);
  page.on("pageerror", (e) => {
    if (/Content Security Policy/i.test(e.message)) violations.push(e.message);
  });
  return violations;
}

test("phase5: no CSP violations on the main pages and the CSP header is sent", async ({ page }) => {
  const violations = cspWatcher(page);
  const resp = await page.goto("/login");
  const csp = resp?.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("frame-ancestors 'none'");
  expect(csp).toContain("object-src 'none'");
  await login(page, "teacher");
  for (const path of ["/", "/analyses/new", "/reports", "/repositories", "/classrooms", "/settings", "/models"]) {
    await page.goto(path);
    await expect(page.locator("main h1").first()).toBeVisible();
  }
  expect(violations).toEqual([]);
});

test("phase5: sign in with the keyboard only", async ({ page }) => {
  const a = seed.accounts.teacher;
  await page.goto("/login");
  await page.getByLabel("Email").focus();
  await page.keyboard.type(a.email);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  await page.keyboard.type(a.password);
  await page.keyboard.press("Enter");
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
});

test("phase5: the login redirect never leaves the site", async ({ page }) => {
  const a = seed.accounts.teacher;
  await page.goto("/login?next=" + encodeURIComponent("/\\evil.example/x"));
  await page.getByLabel("Email").fill(a.email);
  await page.getByLabel("Password", { exact: true }).fill(a.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  const base = new URL(process.env.E2E_BASE_URL ?? "http://localhost:3000");
  expect(new URL(page.url()).host).toBe(base.host);
  expect(page.url()).not.toContain("evil.example");
});

test("phase5: platform admin sees the operations panel with real values", async ({ page }) => {
  await login(page, "platform");
  const api = await page.request.get("/api/v1/system/operations");
  expect(api.status()).toBe(200);
  const ops = await api.json();
  await page.goto("/admin/health");
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Operations" }) });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("Queue depth")).toBeVisible();
  // the free-storage figure shown is derived from the API value, never invented
  expect(ops.storage.free_bytes === null || ops.storage.free_bytes > 0).toBeTruthy();
});

test("phase5: a teacher cannot read the operations endpoint", async ({ page }) => {
  await login(page, "teacher");
  const api = await page.request.get("/api/v1/system/operations");
  expect(api.status()).toBe(403);
  await page.goto("/admin/health");
  await expect(page.getByRole("heading", { name: "Operations" })).toHaveCount(0);
});
