import { expect, test } from "@playwright/test";
import { file, login, wizardUpload } from "./helpers";

test("another institution's teacher cannot open a document (404), the owner deletes it", async ({ browser }) => {
  const a = await (await browser.newContext()).newPage();
  await login(a, "teacher");
  const id = await wizardUpload(a, file("access"), [/^File integrity inspection/]);

  const b = await (await browser.newContext()).newPage();
  await login(b, "teacherB");
  await b.goto(`/documents/${id}`);
  await expect(b.getByText("This item does not exist or you do not have access to it.")).toBeVisible();
  const status = await b.evaluate(async (docId) => (await fetch(`/api/v1/documents/${docId}`)).status, id);
  expect(status).toBe(404);

  await a.goto("/documents");
  await a.getByRole("button", { name: /^Delete: e2e-access-check/ }).first().click();
  await a.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(a.getByText("Document deleted")).toBeVisible();
  await a.goto(`/documents/${id}`);
  await expect(a.getByText("This item does not exist or you do not have access to it.")).toBeVisible();
});
