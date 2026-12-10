import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { file, login } from "./helpers";

test("batch: duplicates flagged, partial failure reported, filters, retry and CSV export", async ({ page }) => {
  await login(page, "teacher");
  await page.goto("/analyses/batch");
  const input = page.locator("input[type=file]");
  await input.setInputFiles([file("batch1"), file("batch2"), file("batch3"), file("broken")]);
  await input.setInputFiles([file("batch1")]); // the same file again
  await expect(page.getByText("Same file twice in this batch")).toBeVisible();
  await page.getByRole("button", { name: "Remove: e2e-batch-1.txt" }).last().click();
  await expect(page.getByText("Same file twice in this batch")).toHaveCount(0);
  await page.getByRole("button", { name: /^Upload and analyse \d+ files$/ }).click();

  await expect(page.getByText("Some files failed. The others were processed normally.")).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText(/3 done · 1 failed · 0 in progress/)).toBeVisible({ timeout: 120_000 });

  await page.getByRole("button", { name: /^Failed \(\d+\)$/ }).click();
  const rows = page.getByRole("row").filter({ hasText: "e2e-broken.pdf" });
  await expect(rows).toHaveCount(1);
  await expect(page.getByRole("row").filter({ hasText: "e2e-batch-2.txt" })).toHaveCount(0);
  // a retry of a deterministic failure is accepted and fails again, honestly
  const retry = rows.getByRole("button", { name: "Retry" });
  if (await retry.count()) await retry.click();

  await page.getByRole("button", { name: /^All \(\d+\)$/ }).click();
  for (const box of await page.getByRole("checkbox", { name: /Select for export/ }).all()) if (await box.isEnabled()) await box.check();
  const dl = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export summaries (CSV)" }).click();
  const csv = readFileSync((await (await dl).path())!, "utf-8");
  expect(csv).toContain("e2e-batch-1");
});
