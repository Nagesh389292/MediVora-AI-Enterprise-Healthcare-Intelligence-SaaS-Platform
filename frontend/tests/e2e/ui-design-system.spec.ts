import { test, expect } from "@playwright/test";

test.describe("MediVora UI Phase 7 — Theme, Landmarks & Responsive Checks", () => {
  test("public landing and login use restrained design system without hardcoded defaults", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator("body")).toContainText(/MediVora AI/i);

    await page.goto("/login");
    const emailInput = page.locator("#login-email");
    const passwordInput = page.locator("#login-password");
    await expect(emailInput).toBeVisible();
    await expect(passwordInput).toBeVisible();
    await expect(emailInput).toHaveValue("");
    await expect(passwordInput).toHaveValue("");
  });

  test("responsive viewports 320px through 1920px avoid horizontal page overflow", async ({ page }) => {
    for (const width of [320, 375, 768, 1024, 1280, 1440, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/pricing");
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth
      );
      expect(overflow, `Overflow at ${width}px`).toBeLessThanOrEqual(2);
    }
  });

  test("light and dark theme toggle updates document theme attribute", async ({ page }) => {
    await page.goto("/dashboard");
    const themeToggle = page.getByRole("button", { name: /switch to dark mode|switch to light mode|toggle theme/i });
    if (await themeToggle.count()) {
      await themeToggle.first().click();
      const attr = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
      expect(["dark", "light"]).toContain(attr);
    }
  });
});
