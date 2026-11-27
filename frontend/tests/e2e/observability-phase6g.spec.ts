import { test, expect } from '@playwright/test';

test.describe('MediVora AI Phase 6G — Admin Operational Telemetry, Dashboards & RBAC E2E', () => {
  test('Admin views Operational Telemetry KPIs, Grafana Quick-Links & passes ARIA/Keyboard checks', async ({ page }) => {
    // 1. Admin logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'admin@medivora.ai');
    await page.fill('input[type="password"]', 'Admin@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate via Sidebar to System Operations
    const adminNavLink = page.locator('a[href="/admin/operations"]');
    await expect(adminNavLink).toBeVisible({ timeout: 10000 });
    await adminNavLink.click();
    await expect(page).toHaveURL(/.*\/admin\/operations/);

    // 3. Verify Operational Telemetry & System Health KPIs render cleanly
    await expect(page.getByTestId('admin-operations-console')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('h1')).toContainText('Operational Telemetry & System Health');

    await expect(page.getByTestId('kpi-api-health')).toBeVisible();
    await expect(page.getByTestId('kpi-api-health')).toContainText(/READY|HEALTHY/i);
    await expect(page.getByTestId('kpi-db-pool')).toBeVisible();
    await expect(page.getByTestId('kpi-db-pool')).toContainText(/connected/i);
    await expect(page.getByTestId('kpi-active-workers')).toBeVisible();
    await expect(page.getByTestId('kpi-dlq-backlog')).toBeVisible();

    // 4. Verify Grafana Dashboards Quick-Links
    const grafanaSection = page.getByTestId('grafana-dashboards-section');
    await expect(grafanaSection).toBeVisible();
    await expect(grafanaSection.locator('a[href*="/d/medivora-system-overview"]')).toBeVisible();
    await expect(grafanaSection.locator('a[href*="/d/medivora-interoperability"]')).toBeVisible();
    await expect(grafanaSection.locator('a[href*="/d/medivora-mlops-governance"]')).toBeVisible();

    // 5. Verify ARIA landmarks, control labels & keyboard focus navigation
    const a11yCheck = await page.evaluate(() => {
      const mainCount = document.querySelectorAll('main, [role="main"]').length;
      const navCount = document.querySelectorAll('nav, [role="navigation"]').length;
      const grafanaInput = document.getElementById('grafana-base-url') as HTMLInputElement | null;
      const hasInputLabel = Boolean(grafanaInput && grafanaInput.labels && grafanaInput.labels.length > 0);
      const unlabeledButtons = Array.from(document.querySelectorAll('button'))
        .filter((b) => {
          const s = window.getComputedStyle(b);
          return s.display !== 'none' && s.visibility !== 'hidden' && b.getBoundingClientRect().width > 0;
        })
        .filter(
          (b) =>
            !(b.innerText || b.textContent || '').trim() &&
            !(b.getAttribute('aria-label') || '').trim() &&
            !(b.getAttribute('title') || '').trim()
        ).length;
      return { mainCount, navCount, hasInputLabel, unlabeledButtons };
    });

    expect(a11yCheck.mainCount).toBeGreaterThanOrEqual(1);
    expect(a11yCheck.navCount).toBeGreaterThanOrEqual(1);
    expect(a11yCheck.hasInputLabel).toBe(true);
    expect(a11yCheck.unlabeledButtons).toBe(0);

    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    const activeTag = await page.evaluate(() => document.activeElement?.tagName || 'BODY');
    expect(['A', 'BUTTON', 'INPUT', 'SELECT']).toContain(activeTag);
  });

  test('Doctor and Patient roles are strictly denied access to Admin System Operations', async ({ page }) => {
    // 1. Doctor denied
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await expect(page.locator('a[href="/admin/operations"]')).toHaveCount(0);
    await page.goto('/admin/operations');
    await expect(page.getByTestId('admin-operations-access-denied')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('admin-operations-access-denied')).toContainText('403 — Administrator Access Required');

    // Clear session and log in as Patient
    await page.evaluate(() => {
      localStorage.removeItem('medivora_token');
      localStorage.removeItem('medivora_user');
    });
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await expect(page.locator('a[href="/admin/operations"]')).toHaveCount(0);
    await page.goto('/admin');
    await expect(page.getByTestId('admin-operations-access-denied')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('admin-operations-access-denied')).toContainText('403 — Administrator Access Required');
  });
});
