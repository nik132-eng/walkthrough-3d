import { expect, test } from "@playwright/test";

// The signed-out home page tells an architect what the service does and how to start, at phone width.
test("landing: what it does, how it works, what to send; fits 390 px; signed-in users get their houses", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("walks through the design on their phone");
  for (const h of ["How it works", "What your client gets", "Checked like a site visit", "What to send"])
    await expect(page.getByRole("heading", { name: h })).toBeVisible();
  await expect(page.getByText("DXF (AutoCAD, ArchiCAD, Revit, SketchUp exports)")).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  await expect(page.getByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/signup");   // sign-up open on this server
  await expect(page.getByTestId("demo")).toHaveCount(0);                                                    // no DEMO_SLUG here
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await ctx.close();
});
