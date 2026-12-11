import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { login, type Who } from "./helpers";

// Automated accessibility checks (axe-core, WCAG 2.0/2.1/2.2 A and AA rules) on the main pages, in the light
// and the dark theme, against the real stack. Automated rules find only part of the possible problems; see
// docs/ACCESSIBILITY.md for the manual checks.
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function check(page: Page, label: string) {
  await page.waitForLoadState("networkidle");
  const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const summary = result.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
  expect(summary, `${label}: axe violations`).toEqual([]);
}

async function setTheme(page: Page, theme: "light" | "dark") {
  // the same endpoint the settings page uses
  await page.evaluate(async (th) => {
    const csrf = document.cookie.split("; ").find((c) => c.startsWith("ag_csrf="))?.split("=")[1] ?? "";
    await fetch("/api/v1/me/preferences", {
      method: "PUT",
      headers: { "content-type": "application/json", "X-CSRF-Token": decodeURIComponent(csrf) },
      body: JSON.stringify({ theme: th }),
    });
  }, theme);
}

test("public pages: sign-in and password reset", async ({ page }) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await check(page, `login (${scheme})`);
    await page.goto("/reset-password#token=AAAAAAAAAAAAAAAAAAAAAA");
    await expect(page.getByRole("heading", { name: "Set a new password" })).toBeVisible();
    await check(page, `reset-password (${scheme})`);
  }
});

const PAGES: { who: Who; path: string }[] = [
  { who: "teacher", path: "/" },
  { who: "teacher", path: "/analyses/new" },
  { who: "teacher", path: "/analyses/batch" },
  { who: "teacher", path: "/documents" },
  { who: "teacher", path: "/repositories" },
  { who: "teacher", path: "/reports" },
  { who: "teacher", path: "/settings" },
  { who: "admin", path: "/admin/users" },
  { who: "platform", path: "/admin/health" },
];

for (const theme of ["light", "dark"] as const) {
  test(`signed-in pages (${theme} theme)`, async ({ page }) => {
    let current: Who | null = null;
    for (const p of PAGES) {
      if (current !== p.who) {
        await page.context().clearCookies();
        await login(page, p.who);
        await setTheme(page, theme);
        current = p.who;
      }
      await page.goto(p.path);
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await check(page, `${p.path} as ${p.who} (${theme})`);
    }
    // a report page, when the suite has produced a document
    await page.context().clearCookies();
    await login(page, "teacher");
    await page.goto("/documents");
    const first = page.locator('a[href^="/documents/"]').first();
    if (await first.count()) {
      await first.click();
      await expect(page).toHaveURL(/\/documents\/[0-9a-f-]{36}/);
      await expect(page.getByRole("tab", { name: "Overview", exact: true })).toBeVisible();
      await check(page, `report (${theme})`);
      test.info().annotations.push({ type: "checked", description: `report page (${theme})` });
    } else {
      test.info().annotations.push({ type: "skipped", description: "no document yet: run after the upload specs" });
    }
    await setTheme(page, "light");
  });
}
