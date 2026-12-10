import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { file, login, wizardUpload } from "./helpers";

// UI audit screenshots (docs/UI_AUDIT.md). Runs only with E2E_AUDIT=1, against the same real stack.
const OUT = process.env.E2E_AUDIT_DIR ?? path.resolve("..", "..", "docs", "ui-audit");
test.skip(!process.env.E2E_AUDIT, "set E2E_AUDIT=1 to capture the UI audit screenshots");
test.describe.configure({ mode: "serial" });

async function shot(page: Page, name: string, fullPage = false) {
  mkdirSync(OUT, { recursive: true });
  await page.waitForTimeout(400); // let transitions settle
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage });
}

async function setPrefs(page: Page, lang: "en" | "el", theme: "light" | "dark") {
  // the same endpoints the settings page uses: PATCH /me (language) and PUT /me/preferences (theme)
  await page.evaluate(
    async ([l, th]) => {
      const csrf = document.cookie.split("; ").find((c) => c.startsWith("ag_csrf="))?.split("=")[1] ?? "";
      const headers = { "content-type": "application/json", "X-CSRF-Token": decodeURIComponent(csrf) };
      await fetch("/api/v1/me", { method: "PATCH", headers, body: JSON.stringify({ preferred_language: l }) });
      await fetch("/api/v1/me/preferences", { method: "PUT", headers, body: JSON.stringify({ theme: th }) });
    },
    [lang, theme] as const,
  );
}

let large = "";
let longDoc = "";

test("audit: overview, wizard and large report (light, English)", async ({ page }) => {
  await login(page, "teacher");
  await setPrefs(page, "en", "light");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await shot(page, "01-overview-light");

  await page.goto("/analyses/new");
  await expect(async () => {
    await page.locator("input[type=file]").setInputFiles(file("large"));
    await expect(page.getByText("e2e-large-thesis.txt").first()).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
  await page.getByRole("button", { name: "Next" }).click();
  await shot(page, "02-wizard-analyses-step");

  large = await wizardUpload(page, file("large"), [/^Similarity/, /^File integrity inspection/]);
  await page.goto(`/documents/${large}#similarity`);
  await expect(page.locator("dt", { hasText: /^Similarity with exclusions$/ })).toBeVisible({ timeout: 120_000 });
  await expect(page.locator("mark[data-ids]").first()).toBeVisible();
  await shot(page, "03-report-similarity-large");
  await page.locator("mark[data-ids]").first().click();
  await expect(page.getByRole("dialog", { name: "Comparison" })).toBeVisible();
  await shot(page, "04-compare-dialog");
});

test("audit: long Greek file name and long Greek text", async ({ page }) => {
  await login(page, "teacher");
  longDoc = await wizardUpload(page, file("longname"), [/^File integrity inspection/]);
  await page.goto(`/documents/${longDoc}`);
  await shot(page, "05-report-long-greek-filename");
  await page.goto("/documents");
  await shot(page, "06-history-long-filename");
});

test("audit: Greek interface in dark mode", async ({ page }) => {
  await login(page, "teacher");
  await setPrefs(page, "el", "dark");
  await page.goto(`/documents/${longDoc}`);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await shot(page, "07-report-greek-dark");
  await page.goto(`/documents/${large}#similarity`);
  await expect(page.locator("mark[data-ids]").first()).toBeVisible({ timeout: 60_000 });
  await shot(page, "08-similarity-greek-dark");
  await page.goto("/models");
  await shot(page, "09-models-greek-dark");
  await setPrefs(page, "en", "light");
});

test("audit: AI tab states and model card", async ({ page }) => {
  await login(page, "teacher");
  // the Greek essay was analysed by 04-ai-writing.spec.ts; open it from the history
  await page.goto("/documents");
  await page.getByRole("link", { name: "e2e-greek-essay.txt" }).first().click();
  await expect(page).toHaveURL(/\/documents\/[0-9a-f-]{36}/);
  await page.goto(page.url().split("#")[0] + "#ai");
  await expect(page.getByText("No percentage is shown.", { exact: false })).toBeVisible({ timeout: 90_000 });
  await shot(page, "10-ai-unavailable-greek");
  await page.goto("/models");
  await page.getByRole("link", { name: /TEST-FIXTURE-aidetect/ }).first().click();
  await shot(page, "11-model-card-test-fixture", true);
});

test("audit: mobile report and navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "teacher");
  await page.goto(`/documents/${large}#similarity`);
  await expect(page.locator("dt", { hasText: /^Similarity with exclusions$/ })).toBeVisible({ timeout: 60_000 });
  await shot(page, "12-mobile-report");
  await page.getByRole("button", { name: "Menu" }).click();
  await shot(page, "13-mobile-menu");
});
