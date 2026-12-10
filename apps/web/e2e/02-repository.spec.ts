import { expect, test } from "@playwright/test";
import { file, login } from "./helpers";

test("teacher creates a repository, adds a source and it is indexed by the worker", async ({ page }) => {
  await login(page, "teacher");
  await page.goto("/repositories");
  await page.getByRole("button", { name: "New repository" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Name").fill("E2E reference repository");
  await dlg.getByRole("button", { name: "Create" }).click();
  await expect(dlg).toHaveCount(0);
  await page.getByRole("link", { name: "E2E reference repository" }).click();
  await expect(page.getByRole("heading", { name: "E2E reference repository" })).toBeVisible();

  await page.locator("input[type=file][aria-label=\"Add source file\"]").setInputFiles(file("source"));
  await page.getByLabel("Title").fill("E2E source article");
  await page.getByLabel("Author").fill("E2E Author");
  await page.getByRole("button", { name: "Add source file" }).click();
  const row = page.getByRole("row").filter({ hasText: "E2E source article" });
  await expect(row).toBeVisible();
  await expect(row.getByText("Indexed")).toBeVisible({ timeout: 90_000 });
});

test("indexed sources are searchable", async ({ page }) => {
  await login(page, "teacher");
  await page.goto("/repositories/search");
  await page.getByRole("searchbox", { name: "Search" }).fill("harbour");
  await page.getByRole("button", { name: "Search" }).last().click();
  await expect(page.getByText("E2E source article").first()).toBeVisible();
});
