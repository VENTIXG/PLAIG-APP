import { expect, test } from "@playwright/test";
import { login, seed } from "./helpers";

test("Greek interface and dark mode persist across sessions; paste flow in Greek", async ({ page, context }) => {
  await login(page, "teacher");
  await page.getByRole("group", { name: "Language" }).getByRole("button").filter({ hasText: /ΕΛ|Ελληνικά/ }).click();
  await expect(page.getByRole("heading", { name: "Επισκόπηση", level: 1 })).toBeVisible();
  await page.getByRole("group", { name: "Θέμα" }).getByRole("button", { name: "Σκοτεινό" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  // stored on the server: a fresh browser context gets the same preferences after sign-in
  await context.clearCookies();
  const page2 = await (await page.context().browser()!.newContext()).newPage();
  await page2.goto("/login");
  await page2.getByLabel(/Email/).fill(seed.accounts.teacher.email);
  await page2.getByLabel(/Κωδικός|Password/).fill(seed.accounts.teacher.password);
  await page2.getByRole("button", { name: /Σύνδεση|Sign in/ }).click();
  await expect(page2.getByRole("heading", { name: "Επισκόπηση", level: 1 })).toBeVisible();
  await expect(page2.locator("html")).toHaveAttribute("data-theme", "dark");

  // paste in Greek UI
  await page2.goto("/analyses/new");
  await page2.getByRole("radio", { name: "Επικόλληση κειμένου" }).click();
  await page2.getByLabel("Κείμενο").fill(seed.files.paste);
  await page2.getByRole("button", { name: "Επόμενο" }).click();
  await page2.getByRole("button", { name: "Επόμενο" }).click();
  await page2.getByRole("button", { name: "Επόμενο" }).click();
  await page2.getByRole("button", { name: "Επόμενο" }).click();
  await page2.getByRole("button", { name: "Έναρξη ανάλυσης" }).click();
  await expect(page2.getByRole("link", { name: "Άνοιγμα αναφοράς" })).toBeVisible({ timeout: 90_000 });

  // back to English and light for the other tests
  await page2.getByRole("group", { name: "Θέμα" }).getByRole("button", { name: "Φωτεινό" }).click();
  await page2.getByRole("group", { name: "Γλώσσα" }).getByRole("button").filter({ hasText: /EN|English/ }).click();
  await expect(page2.locator("html")).toHaveAttribute("data-theme", "light");
});
