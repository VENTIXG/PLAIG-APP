import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("classroom, assignment and pseudonymous students", async ({ page }) => {
  await login(page, "teacher");
  await page.goto("/classrooms");
  await page.getByRole("button", { name: "New classroom" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Name").fill("E2E Ιστορία Β΄ Λυκείου");
  await dlg.getByLabel("Code").fill("E2E-HIST");
  await dlg.getByRole("button", { name: /Create|Save/ }).click();
  await expect(dlg).toHaveCount(0);
  await page.getByRole("link", { name: "E2E Ιστορία Β΄ Λυκείου" }).click();

  await page.getByRole("button", { name: "New assignment" }).click();
  const a = page.getByRole("dialog");
  await a.getByLabel("Title").fill("E2E essay on maritime trade");
  await a.getByRole("button", { name: /Create|Save/ }).click();
  await expect(a).toHaveCount(0);
  await expect(page.getByRole("button", { name: /E2E essay on maritime trade/ })).toBeVisible();

  await page.getByRole("tab", { name: "Students" }).click();
  await page.getByLabel("Number of new pseudonymous students").fill("3");
  await page.getByRole("button", { name: "Add students" }).last().click();
  await expect(page.getByRole("table", { name: "Students" }).getByRole("row")).toHaveCount(4);

  // the classroom is offered in the wizard scope
  await page.goto("/analyses/new");
  await page.getByRole("radio", { name: "Paste text" }).click();
  await page.getByLabel("Text").fill("Short pasted text for the classroom scope check. ".repeat(20));
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("Classroom").selectOption({ label: "E2E Ιστορία Β΄ Λυκείου" });
  await page.getByLabel("Assignment").selectOption({ label: "E2E essay on maritime trade" });
  await expect(page.getByLabel("Student (pseudonymous)").locator("option")).toHaveCount(4);
});
