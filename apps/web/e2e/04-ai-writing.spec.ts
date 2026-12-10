import { expect, test } from "@playwright/test";
import { file, login, wizardUpload } from "./helpers";

// The only "validated" model in the E2E database is the TEST FIXTURE from tests/fixtures/ai_models.py:
// it reacts only to an artificial marker token and is NOT a detector. It exists so that the
// plumbing (results, suppression, model metadata) can be exercised end to end.
test.describe.configure({ mode: "serial" });
let markerDoc = "";

test("low-range AI result is suppressed for the teacher (reporting threshold 50%)", async ({ page }) => {
  await login(page, "teacher");
  const id = await wizardUpload(page, file("marker"), [/^AI writing analysis/]);
  markerDoc = `/documents/${id}`;
  await page.goto(markerDoc + "#ai");
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText("Below the reporting threshold").first()).toBeVisible({ timeout: 90_000 });
  await expect(panel.getByText("Flagged share of analysed words")).toHaveCount(0);
});

test("the institution admin sees the figures of the same result", async ({ page }) => {
  await login(page, "admin");
  await page.goto(markerDoc + "#ai");
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText("Flagged share of analysed words")).toBeVisible({ timeout: 60_000 });
  await expect(panel.getByText("Qualifying words")).toBeVisible();
  await expect(panel.getByText("Analysed words", { exact: true })).toBeVisible();
  await expect(panel.getByText("TEST-FIXTURE-aidetect").first()).toBeVisible();
});

test("model tab and model card show the registry entry used", async ({ page }) => {
  await login(page, "teacher");
  await page.goto(markerDoc + "#model");
  await expect(page.getByRole("tabpanel").getByText("TEST-FIXTURE-aidetect").first()).toBeVisible();
  await page.goto("/models");
  await expect(page.getByText("TEST-FIXTURE-aidetect").first()).toBeVisible();
});

test("Greek text: no validated model for the language — no percentage, never 0%", async ({ page }) => {
  await login(page, "teacher");
  const id = await wizardUpload(page, file("greek"), [/^AI writing analysis/]);
  await page.goto(`/documents/${id}#ai`);
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText("No percentage is shown. An unavailable analysis is not a result of 0%.")).toBeVisible({ timeout: 90_000 });
  await expect(panel.getByText(/^0(\.0)?\s?%$/)).toHaveCount(0);
});
