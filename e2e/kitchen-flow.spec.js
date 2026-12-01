const { test, expect } = require("@playwright/test");
const fs = require("fs");
const path = require("path");

const shots = path.join(__dirname, "..", "docs", "screenshots");

test("create a kitchen, move a wall, export, and sign", async ({ page }) => {
  fs.mkdirSync(shots, { recursive: true });
  await page.goto("/login");
  await page.getByTestId("login-email").fill("joel@joels.example");
  await page.getByTestId("login-password").fill("demo1234");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("board")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Joel's Honduran Renovations" })).toBeVisible();
  await page.screenshot({ path: path.join(shots, "dashboard.png") });

  await page.getByTestId("new-project").click();
  await page.getByTestId("trade-kitchen").click();
  await page.getByTestId("wizard-name").fill("E2E kitchen wall");
  await page.getByTestId("wizard-client").fill("E2E Client");
  await page.getByTestId("wizard-address").fill("10 Example St, Columbus, OH 43201 (example)");
  await page.getByTestId("wizard-create").click();
  await expect(page.getByTestId("editor")).toBeVisible();
  await expect(page.getByTestId("quote-total")).toBeVisible();
  const before = await page.getByTestId("quote-total").innerText();

  const width = page.getByTestId("room-width-K");
  await width.fill("14");
  await width.press("Tab");
  await expect(page.getByTestId("quote-total")).not.toHaveText(before, { timeout: 20000 });
  await expect(page.getByTestId("viewer")).toHaveAttribute("data-ready", "1", { timeout: 30000 });
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(shots, "editor-3d.png") });

  await page.getByTestId("export-menu").click();
  const downloadPromise = page.waitForEvent("download");
  await page.getByTestId("export-drawings").click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("drawings");
  const quotePromise = page.waitForEvent("download");
  await page.getByTestId("export-client").click();
  const quoteFile = await quotePromise;
  expect(quoteFile.suggestedFilename()).toContain("client-quote");

  await page.getByTestId("share-open").click();
  const link = page.locator("a[href*='/q/']");
  await expect(link).toBeVisible();
  const href = await link.getAttribute("href");
  await page.goto(href);
  await expect(page.getByTestId("client-quote")).toBeVisible();
  await expect(page.getByText("INTERNAL")).toHaveCount(0);
  await expect(page.getByText("markup", { exact: false })).toHaveCount(0);
  await page.screenshot({ path: path.join(shots, "client-quote.png"), fullPage: true });
  await page.getByTestId("sign-name").fill("E2E Client");
  await page.getByTestId("sign-signature").fill("E2E Client");
  await page.getByTestId("sign-submit").click();
  await expect(page.getByTestId("signed-banner")).toContainText("E2E Client");
});
