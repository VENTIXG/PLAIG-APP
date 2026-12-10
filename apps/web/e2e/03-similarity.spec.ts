import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { file, login, wizardUpload } from "./helpers";

test.describe.configure({ mode: "serial" });
let docUrl = "";

async function openSimilarity(page: Page) {
  await page.goto(docUrl + "#similarity");
  await expect(page.getByRole("tab", { name: "Similarity", exact: true })).toHaveAttribute("aria-selected", "true");
}

const figure = (page: Page, label: string) => page.locator("dt", { hasText: new RegExp(`^${label}$`) }).locator("xpath=following-sibling::dd[1]");

test("upload with similarity and integrity; the report shows real figures and the source", async ({ page }) => {
  await login(page, "teacher");
  const id = await wizardUpload(page, file("overlap"), [/^Similarity/, /^File integrity inspection/]);
  docUrl = `/documents/${id}`;
  await openSimilarity(page);
  await expect(page.getByText("Completed").first()).toBeVisible({ timeout: 90_000 });
  await expect(figure(page, "Similarity with exclusions")).toHaveText(/%/);
  await expect(figure(page, "Similarity without exclusions")).toHaveText(/%/);
  await expect(page.getByRole("button", { name: /E2E source article/ })).toBeVisible();
  await expect(page.getByText("Match groups").first()).toBeVisible();
});

test("highlights in the document open the side-by-side comparison", async ({ page }) => {
  await login(page, "teacher");
  await openSimilarity(page);
  const mark = page.locator("mark[data-ids]").first();
  await expect(mark).toBeVisible();
  await mark.click();
  const dlg = page.getByRole("dialog", { name: "Comparison" });
  await expect(dlg).toBeVisible();
  await expect(dlg.getByText("In this document")).toBeVisible();
  await expect(dlg.getByText("In the source")).toBeVisible();
  await expect(dlg.getByText("A matching source is not necessarily the original")).toBeVisible();
  await dlg.getByRole("button", { name: "Close" }).first().click();
  await expect(dlg).toHaveCount(0);
});

test("excluding the source recalculates on the server; history and reset work", async ({ page }) => {
  await login(page, "teacher");
  await openSimilarity(page);
  const before = await figure(page, "Similarity with exclusions").textContent();
  expect(before).not.toBe("0%");
  const srcRow = page.getByRole("row").filter({ has: page.getByRole("button", { name: /E2E source article/ }) });
  await srcRow.getByRole("button", { name: "Exclude source" }).click();
  await expect(page.getByText("Revision 2")).toBeVisible();
  // the excluded source leaves the filtered report but stays listed so it can be included again
  await expect(page.getByRole("button", { name: "Include source", exact: true })).toBeVisible();
  await expect(figure(page, "Similarity with exclusions")).not.toHaveText(before!);
  await expect(page.getByText(/Original: .* → Current:/)).toBeVisible();
  await expect(page.getByText("Source excluded").first()).toBeVisible();

  // a filter change from the exclusions form is another server revision
  await page.getByLabel("Ignore matches shorter than (words)").fill("12");
  await page.getByRole("button", { name: "Recalculate" }).click();
  await expect(page.getByText("Revision 3")).toBeVisible();

  await page.getByRole("button", { name: "Reset to the original report" }).click();
  await expect(page.getByText("Revision 4")).toBeVisible();
  await expect(figure(page, "Similarity with exclusions")).toHaveText(before!);
});

test("excluding a single match from the comparison dialog", async ({ page }) => {
  await login(page, "teacher");
  await openSimilarity(page);
  await page.getByRole("row").filter({ has: page.getByRole("button", { name: /E2E source article/ }) }).getByRole("button", { name: "Compare" }).click();
  const dlg = page.getByRole("dialog", { name: "Comparison" });
  await dlg.getByRole("button", { name: "Exclude match" }).click();
  await expect(dlg.getByRole("button", { name: "Include match" })).toBeVisible();
  await expect(page.getByText("Match excluded").first()).toBeVisible();
});

test("integrity tab reflects the real inspection", async ({ page }) => {
  await login(page, "teacher");
  await page.goto(docUrl + "#integrity");
  await expect(page.getByRole("tabpanel")).toContainText(/observations|No |Completed/);
});

test("export JSON and PDF of the report", async ({ page }) => {
  await login(page, "teacher");
  await page.goto(docUrl);
  for (const [label, ext] of [["JSON", "json"], ["PDF report", "pdf"], ["CSV", "csv"]] as const) {
    await page.getByRole("button", { name: "Export" }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel(new RegExp(`^${label}`)).check();
    const dl = page.waitForEvent("download");
    await dlg.getByRole("button", { name: "Download" }).click();
    const d = await dl;
    expect(d.suggestedFilename()).toMatch(new RegExp(`\\.${ext}$`));
    const p = await d.path();
    const buf = readFileSync(p!);
    if (ext === "json") {
      const j = JSON.parse(buf.toString("utf-8"));
      expect(JSON.stringify(j)).toContain("filtered_similarity");
    } else if (ext === "pdf") {
      expect(buf.subarray(0, 5).toString()).toBe("%PDF-");
    } else {
      expect(buf.toString("utf-8").length).toBeGreaterThan(20);
    }
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
});
