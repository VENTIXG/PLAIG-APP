import { chromium, expect, test, type Page } from "@playwright/test";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { login, SHOTS } from "./helpers";

const VERSION: string = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8")).version;

// Installable app (PWA) against the real production build: manifest and icons, installability as Chromium
// judges it, what the service worker stores, and the offline behaviour. Nothing is intercepted or mocked.
test.describe.configure({ mode: "serial" });

async function controlled(page: Page) {
  // the worker is registered after load and takes control when it activates (clients.claim)
  await page.waitForFunction(() => navigator.serviceWorker?.controller != null, null, { timeout: 30_000 });
}

test("the manifest and icons describe an installable app", async ({ page, request }) => {
  const res = await request.get("/manifest.webmanifest");
  expect(res.ok()).toBe(true);
  const manifest = await res.json();
  expect(manifest).toMatchObject({ id: "/", name: "AcademicGuard", short_name: "AcademicGuard", start_url: "/", scope: "/", display: "standalone" });
  expect(manifest.icons.map((i: { purpose: string; sizes: string }) => `${i.purpose} ${i.sizes}`).sort()).toEqual(
    ["any 192x192", "any 512x512", "maskable 192x192", "maskable 512x512"],
  );

  await page.goto("/login");
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute("href", "/manifest.webmanifest");
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveCount(1);
  await expect(page.locator('meta[name="apple-mobile-web-app-title"]')).toHaveAttribute("content", "AcademicGuard");
  for (const icon of [...manifest.icons, { src: await page.locator('link[rel="apple-touch-icon"]').getAttribute("href"), sizes: "180x180" }]) {
    const size = await page.evaluate(async (src: string) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      return `${img.naturalWidth}x${img.naturalHeight}`;
    }, icon.src);
    expect(size, icon.src).toBe(icon.sizes);
  }
});

test("Chromium finds no installability problem (full browser, normal profile)", async ({ baseURL }) => {
  // The default headless shell answers this check with an empty list even for a page without a manifest, and
  // incognito-like contexts always report "in-incognito"; so this test uses full Chromium with a normal profile,
  // and checks a page without a manifest as a control.
  const dir = mkdtempSync(path.join(tmpdir(), "ag-pwa-"));
  const context = await chromium.launchPersistentContext(dir, { channel: "chromium", baseURL });
  try {
    const page = context.pages()[0] ?? (await context.newPage());
    const cdp = await context.newCDPSession(page);
    await page.goto("/login");
    await controlled(page);
    expect((await cdp.send("Page.getInstallabilityErrors")).installabilityErrors).toEqual([]);
    const { url, errors } = await cdp.send("Page.getAppManifest");
    expect(url).toMatch(/\/manifest\.webmanifest$/);
    expect(errors).toEqual([]);
    await page.goto("/offline.html"); // control: links no manifest
    const control = await cdp.send("Page.getInstallabilityErrors");
    expect(control.installabilityErrors.map((e) => e.errorId)).toEqual(["no-manifest"]);
  } finally {
    await context.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the service worker stores build files only: no pages, no API responses", async ({ page }) => {
  await login(page, "teacher");
  await controlled(page);
  for (const path of ["/", "/documents", "/settings"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  }
  const stored = await page.evaluate(async () => {
    const out: string[] = [];
    for (const name of await caches.keys()) for (const req of await (await caches.open(name)).keys()) out.push(new URL(req.url).pathname);
    return out;
  });
  expect(stored).toContain("/offline.html");
  expect(stored.some((p) => p.startsWith("/_next/static/"))).toBe(true);
  expect(stored.filter((p) => !p.startsWith("/_next/static/") && !p.startsWith("/icons/") && p !== "/offline.html")).toEqual([]);
});

test("the update check sees the same build; Settings shows the versions in use", async ({ page, request }) => {
  const res = await request.get("/version.json");
  expect(res.headers()["cache-control"]).toContain("no-store");
  const { build } = await res.json();
  expect(build).toMatch(/^[0-9a-f]{16}$/); // an opaque tag: the public endpoint does not reveal the version
  await login(page, "teacher");
  await page.goto("/settings");
  const panel = page.getByRole("region", { name: "App on this device" });
  await expect(panel).toBeVisible();
  await expect(panel.locator("dt", { hasText: /^Interface$/ }).locator("xpath=following-sibling::dd[1]")).toHaveText(VERSION);
  await expect(panel.locator("dt", { hasText: /^Server$/ }).locator("xpath=following-sibling::dd[1]")).toHaveText(VERSION);
  await panel.scrollIntoViewIfNeeded();
  await panel.screenshot({ path: path.join(SHOTS, "pwa-settings-panel.png") });
  await expect(page.getByText("A new version of AcademicGuard is available")).toHaveCount(0);
});

test("offline: the app says so, and a page that cannot load shows the offline page", async ({ page, context }) => {
  await login(page, "teacher");
  await controlled(page);
  await page.goto("/documents");
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await context.setOffline(true);
  await expect(page.getByText("You are offline.")).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "pwa-offline-strip.png") });
  await page.goto("/settings").catch(() => undefined);
  await expect(page.getByRole("heading", { name: "AcademicGuard cannot be reached" })).toBeVisible();
  await expect(page.getByText("Nothing from your documents or reports is stored on this device.")).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "pwa-offline-page.png") });
  await page.setViewportSize({ width: 390, height: 760 });
  await page.screenshot({ path: path.join(SHOTS, "pwa-offline-page-narrow.png") });
  await page.setViewportSize({ width: 1440, height: 900 });
  await context.setOffline(false);
  // the offline page reloads by itself when the connection returns
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("You are offline.")).toHaveCount(0);
});

test("offline on the sign-in page", async ({ page, context }) => {
  await page.goto("/login");
  await context.setOffline(true);
  await expect(page.getByText("You are offline. Signing in needs the connection")).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByText("You are offline. Signing in needs the connection")).toHaveCount(0);
});
