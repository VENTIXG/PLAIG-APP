import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("mobile: menu navigation and the history list are usable", async ({ page }) => {
  await login(page, "teacher");
  // every header control fits on a phone screen
  await expect(page.getByRole("button", { name: "Sign out" })).toBeInViewport({ ratio: 1 });
  await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("group", { name: "Theme" }).last()).toBeVisible();
  await page.getByRole("link", { name: "Analysis history" }).click();
  await expect(page.getByRole("heading", { name: "Analysis history" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
