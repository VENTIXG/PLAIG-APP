import { expect, test, type Page } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { statSync } from "node:fs";
import { file, login, wizardUpload } from "./helpers";

// Production-readiness audit for v0.9.0 (docs/BUGS_AND_FIXES.md), against the real stack:
//   B1  uploads larger than 10 MB failed through the web origin (Next.js proxy body limit)
//   B3  there was no way to recover a forgotten password

test("a PDF larger than 10 MB uploads through the web origin and is analysed", async ({ page }) => {
  const big = file("big");
  expect(statSync(big).size).toBeGreaterThan(10 * 1024 * 1024);
  await login(page, "teacher");
  await page.goto("/analyses/new");
  // the wizard states the installation's real limit (GET /system/limits)
  await expect(page.getByText(/Largest file: \d/)).toBeVisible();
  // integrity inspection needs no repository, so this spec does not depend on the order of the others
  const id = await wizardUpload(page, big, [/^File integrity inspection/]);
  // the stored file is complete: both pages and all 600 words were extracted
  await expect(page.getByText("Processed", { exact: true }).first()).toBeVisible();
  await expect(page.locator("dt", { hasText: /^Pages$/ }).locator("xpath=following-sibling::dd[1]")).toHaveText("2");
  await expect(page.locator("dt", { hasText: /^Words$/ }).locator("xpath=following-sibling::dd[1]")).toHaveText("600");
  await page.goto(`/documents/${id}#integrity`);
  await expect(page.getByRole("tabpanel")).toContainText(/observations|No |Completed/, { timeout: 90_000 });
});

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("an administrator issues a single-use reset link; the new password works and other sessions end", async ({ page, browser }) => {
  const email = `reset.${Date.now()}@e2e.test`;
  const name = "E2E Reset Target";
  const initial = "Initial-" + randomBytes(12).toString("base64url");
  const fresh = "Νέος κωδικός " + randomBytes(9).toString("base64url");

  // the administrator adds an account
  await login(page, "admin");
  await page.goto("/admin/users");
  await page.getByRole("button", { name: "Add user" }).click();
  const add = page.getByRole("dialog", { name: "Add user" });
  await add.getByLabel("Email").fill(email);
  await add.getByLabel("Display name").fill(name);
  await add.getByLabel("Initial password").fill(initial);
  await add.getByRole("button", { name: "Create" }).click();
  await expect(add).toHaveCount(0);
  const row = page.getByRole("row").filter({ hasText: email });
  await expect(row).toBeVisible();

  // the user is signed in on another device with the initial password
  const device = await browser.newContext();
  const devicePage = await device.newPage();
  await signIn(devicePage, email, initial);
  await expect(devicePage).not.toHaveURL(/\/login/);

  // the administrator creates the link; it is shown once, with the token in the URL fragment
  await row.getByRole("button", { name: "Reset password" }).click();
  await page.getByRole("dialog", { name: `Create a password-reset link for ${name}?` }).getByRole("button", { name: "Create link" }).click();
  const shown = page.getByRole("dialog", { name: "Password-reset link" });
  const link = await shown.getByLabel("Link").inputValue();
  expect(link).toMatch(/\/reset-password#token=[A-Za-z0-9_-]{16,128}$/);
  await shown.getByRole("button", { name: "Close" }).first().click();

  // the user opens the link in a fresh browser
  const other = await browser.newContext();
  const user = await other.newPage();
  await user.goto(link);
  await expect(user.getByRole("heading", { name: "Set a new password" })).toBeVisible();
  await expect(user).toHaveURL(/\/reset-password$/); // the token leaves the address bar and the history
  await user.getByLabel("New password", { exact: true }).fill(fresh);
  await user.getByLabel("Repeat the new password").fill(fresh + "x");
  await expect(user.getByText("The two passwords are different.")).toBeVisible();
  await expect(user.getByRole("button", { name: "Set password" })).toBeDisabled();
  await user.getByLabel("Repeat the new password").fill(fresh);
  await user.getByRole("button", { name: "Set password" }).click();
  await expect(user.getByRole("status").filter({ hasText: "Your password has been changed" })).toBeVisible();

  // the old password no longer works; the new one does
  await signIn(user, email, initial);
  await expect(user.getByText("Email or password is incorrect.")).toBeVisible();
  await signIn(user, email, fresh);
  await expect(user).not.toHaveURL(/\/login/);

  // the session that existed before the reset has ended
  await devicePage.goto("/");
  await expect(devicePage).toHaveURL(/\/login/);

  // the link works once
  const again = await (await browser.newContext()).newPage();
  await again.goto(link);
  await again.getByLabel("New password", { exact: true }).fill(fresh + " again");
  await again.getByLabel("Repeat the new password").fill(fresh + " again");
  await again.getByRole("button", { name: "Set password" }).click();
  await expect(again.getByRole("alert").filter({ hasText: "This link is no longer valid" })).toBeVisible();

  await device.close();
  await other.close();
  await again.context().close();
});

test("the reset page without a token explains what is missing", async ({ page }) => {
  await page.goto("/reset-password");
  await expect(page.getByText("This page needs the complete link")).toBeVisible();
  await expect(page.getByRole("button", { name: "Set password" })).toHaveCount(0);
});

test("the sign-in page tells users how to recover a password", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByText("Forgot your password? Ask an administrator")).toBeVisible();
});
