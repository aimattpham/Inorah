import { expect, test } from "@playwright/test";

test("Inorah boots with zero uncaught page errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(err.message));

  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.locator("body")).toBeVisible();
  const bodyText = await page.locator("body").innerText();
  expect(bodyText.length).toBeGreaterThan(20);

  expect(errors).toEqual([]);
});
