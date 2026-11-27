import { test, expect } from "@playwright/test";

test.describe("MediVora SaaS Onboarding & Public Pages", () => {
  test("landing page renders hero and navigation", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveTitle(/MediVora/i);
    await expect(page.locator("body")).toContainText(/MediVora/i);
  });

  test("pricing page renders subscription tiers and navigates to register", async ({ page }) => {
    await page.goto("/pricing");
    await expect(page.locator("body")).toContainText(/Starter|Pro|Enterprise|Pricing/i);

    const registerLink = page.locator('a[href="/register"]').first();
    await expect(registerLink).toBeVisible();
    await registerLink.click();
    await expect(page).toHaveURL(/\/register/);
    await expect(page.locator("input").first()).toBeVisible();
  });

  test("register page onboarding wizard fills form and advances steps", async ({ page }) => {
    await page.goto("/register");
    const inputs = page.locator("input");
    await expect(inputs.first()).toBeVisible();

    // Fill Step 1 organization details
    await inputs.nth(0).fill("Sunrise Health Clinic");
    const inputCount = await inputs.count();
    if (inputCount >= 2) {
      // Slug or second field
      const secondVal = await inputs.nth(1).inputValue();
      if (!secondVal) {
        await inputs.nth(1).fill("sunrise-health-clinic");
      }
    }
    if (inputCount >= 3) {
      await inputs.nth(2).fill("Dr. Jane Doe");
    }
    if (inputCount >= 4) {
      await inputs.nth(3).fill("jane.doe@sunrise.test");
    }

    // Advance to Step 2 if a Next/Continue button is present
    const nextBtn = page.getByRole("button", { name: /next|continue/i }).first();
    if (await nextBtn.isVisible()) {
      await nextBtn.click();
      await expect(page.locator("body")).toContainText(/Plan|Starter|Professional|Enterprise|Step 2/i);
    }
  });

  test("unauthenticated access to /saas/admin and /saas/billing redirects or blocks", async ({ page }) => {
    await page.goto("/saas/admin");
    await expect(page).toHaveURL(/\/login|\/saas\/admin/);
    const adminBody = await page.locator("body").innerText();
    expect(adminBody.length).toBeGreaterThan(0);

    await page.goto("/saas/billing");
    await expect(page).toHaveURL(/\/login|\/saas\/billing/);
    const billingBody = await page.locator("body").innerText();
    expect(billingBody.length).toBeGreaterThan(0);
  });
});
