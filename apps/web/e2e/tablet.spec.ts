import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { login } from "./helpers";

// Tablet viewport (Phase 5 frontend audit): navigation, report list and no horizontal overflow.
test("tablet: navigation and pages fit the screen", async ({ page }) => {
  await login(page, "teacher");
  for (const p of ["/", "/reports", "/analyses/new", "/repositories", "/settings"]) {
    await page.goto(p);
    await expect(page.locator("main h1").first()).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `horizontal overflow on ${p}`).toBeLessThanOrEqual(1);
  }
  if (process.env.E2E_AUDIT) {
    const out = process.env.E2E_AUDIT_DIR ?? path.resolve("..", "..", "docs", "ui-audit");
    mkdirSync(out, { recursive: true });
    await page.goto("/");
    await expect(page.getByText("Loading…")).toHaveCount(0, { timeout: 20_000 });
    await page.screenshot({ path: path.join(out, "20-tablet-overview.png") });
    await page.goto("/reports");
    await expect(page.getByText("Loading…")).toHaveCount(0, { timeout: 20_000 });
    await page.screenshot({ path: path.join(out, "21-tablet-history.png") });
  }
});
