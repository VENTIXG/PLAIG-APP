import { expect, test } from "@playwright/test";
import { login, logout, seed } from "./helpers";

test("a wrong password is refused and no session is created", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill(seed.accounts.teacher.email);
  await page.getByLabel("Password", { exact: true }).fill("not-the-right-password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/documents");
  await expect(page).toHaveURL(/\/login\?next=/);
});

test("teacher signs in, sees only permitted navigation, and signs out", async ({ page }) => {
  await login(page, "teacher");
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  const nav = page.getByRole("navigation").first();
  await expect(nav.getByRole("link", { name: "New analysis" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Users" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Institutions" })).toHaveCount(0);
  await logout(page);
  await expect(page.getByText("You have signed out.")).toBeVisible();
  // the server-side session is gone: protected pages redirect to sign-in
  await page.goto("/documents");
  await expect(page).toHaveURL(/\/login\?next=/);
});

test("institution admin sees administration navigation", async ({ page }) => {
  await login(page, "admin");
  const nav = page.getByRole("navigation").first();
  await expect(nav.getByRole("link", { name: "Users" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Audit events" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Institutions" })).toHaveCount(0);
});

test("a teacher opening an administration page gets no data", async ({ page }) => {
  await login(page, "teacher");
  await page.goto("/admin/institutions");
  await expect(page.getByText(/does not allow|not found|do not have access/i).first()).toBeVisible();
  await expect(page.getByText("E2E University B")).toHaveCount(0);
});

test("a session ended on the server (member suspended) returns the user to sign-in", async ({ browser }) => {
  const victimCtx = await browser.newContext();
  const victim = await victimCtx.newPage();
  await login(victim, "deletable");
  await victim.goto("/documents");
  await expect(victim.getByRole("heading", { name: "Analysis history" })).toBeVisible();

  const adminCtx = await browser.newContext();
  const admin = await adminCtx.newPage();
  await login(admin, "admin");
  await admin.goto("/admin/users");
  const row = admin.getByRole("row").filter({ hasText: seed.accounts.deletable.email });
  await row.getByRole("button", { name: "Suspend" }).click();
  await admin.getByRole("dialog").getByRole("button", { name: "Suspend" }).click();
  await expect(row.getByText("Suspended")).toBeVisible();

  // the victim's next request is rejected by the server; the app sends them to sign-in
  await victim.getByRole("navigation").first().getByRole("link", { name: "Overview" }).click();
  await expect(victim).toHaveURL(/\/login\?expired=1/);
  await expect(victim.getByText("Your session expired. Sign in again to continue.")).toBeVisible();

  // reactivate for later runs
  await row.getByRole("button", { name: "Reactivate" }).click();
  await expect(row.getByText("Active")).toBeVisible();
  await victimCtx.close();
  await adminCtx.close();
});
