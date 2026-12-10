import { expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Synthetic accounts and files written by tests/e2e/seed.py into e2e/.data (git-ignored).
type Seed = {
  accounts: Record<"platform" | "admin" | "teacher" | "teacherB" | "expiry" | "deletable", { email: string; password: string; name: string }>;
  files: Record<string, string>;
};
const here = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.join(here, ".data");
export const seed: Seed = JSON.parse(readFileSync(path.join(dataDir, "seed.json"), "utf-8"));
export const file = (key: string) => path.join(dataDir, "files", seed.files[key]);
export const SHOTS = process.env.E2E_SHOTS_DIR ?? path.join(here, "..", "test-results", "shots");

export type Who = keyof Seed["accounts"];

export async function login(page: Page, who: Who) {
  const a = seed.accounts[who];
  await page.goto("/login");
  await page.getByLabel("Email").fill(a.email);
  await page.getByLabel("Password", { exact: true }).fill(a.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

export async function logout(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).first().click();
  await expect(page).toHaveURL(/\/login/);
}

/** Upload one file through the New analysis wizard and wait until analyses are requested. */
export async function wizardUpload(page: Page, filePath: string, engines: RegExp[] = [/^Similarity/]) {
  await page.goto("/analyses/new");
  // the change handler exists only after hydration: set the file until the wizard shows it
  const name = path.basename(filePath);
  await expect(async () => {
    // passed as a buffer: Playwright does not set some non-ASCII file paths from disk (seen with "ΐ")
    await page.locator("input[type=file]").setInputFiles({ name, mimeType: "application/octet-stream", buffer: readFileSync(filePath) });
    await expect(page.getByText(name, { exact: false }).first()).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
  await page.getByRole("button", { name: "Next" }).click();
  // set exactly the requested analyses (defaults come from the user's preferences)
  for (const box of await page.getByRole("checkbox").all()) if (await box.isEnabled()) await box.uncheck();
  for (const e of engines) await page.getByLabel(e).check();
  await page.getByRole("button", { name: "Next" }).click(); // scope
  await page.getByRole("button", { name: "Next" }).click(); // review
  await page.getByRole("button", { name: "Next" }).click(); // start
  await page.getByRole("button", { name: "Start analysis" }).click();
  const open = page.getByRole("link", { name: "Open report" });
  await expect(open).toBeVisible({ timeout: 90_000 });
  await open.click();
  await expect(page).toHaveURL(/\/documents\/[0-9a-f-]{36}/);
  return page.url().split("/documents/")[1].split(/[?#]/)[0];
}
