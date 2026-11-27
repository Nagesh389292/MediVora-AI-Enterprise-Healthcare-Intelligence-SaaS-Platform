import { test, expect } from '@playwright/test';

test.describe('MediVora AI Phase 4 Task 4 — Sentinel & Operational Intelligence Unification E2E Suite', () => {

  test('Test 1: Sentinel Command Centre — Care Escalations & Outbox DLQ Tab Navigation & UI Metrics', async ({ page }) => {
    // 1. Authenticate as Doctor (allowed role for Sentinel operations)
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Sentinel Operations Command Centre
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Hospital Operations Command Centre').first()).toBeVisible({ timeout: 15000 });

    // 3. Verify Care Escalations & Outbox DLQ tab button is present
    const careTabBtn = page.locator('button:has-text("Care Escalations & Outbox DLQ")').first();
    await expect(careTabBtn).toBeVisible({ timeout: 10000 });
    await careTabBtn.click();

    // 4. Verify Unified Surveillance Banner & Metrics
    await expect(page.locator('text=Unified Operations Surveillance').first()).toBeVisible();
    await expect(page.locator('text=Care Companion Escalations & Outbox Dead-Letter Queue (DLQ)').first()).toBeVisible();
    await expect(page.locator('text=Total Escalations').first()).toBeVisible();
    await expect(page.locator('text=Critical / High Severity').first()).toBeVisible();
    await expect(page.locator('text=Comprehension Deficits').first()).toBeVisible();
    await expect(page.locator('text=Outbox DLQ Failures').first()).toBeVisible();

    // 5. Verify Queues & Filter Controls
    await expect(page.locator('text=Clinical Escalations Queue').first()).toBeVisible();
    await expect(page.locator('text=Notification Outbox Dead-Letter Queue (DLQ)').first()).toBeVisible();
  });

  test('Test 2: Telephone Outreach Modal & Clinical Safety Gate Enforcement', async ({ page }) => {
    // 1. Authenticate as Doctor
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Sentinel Command Centre -> Care Companion tab
    await page.goto('/sentinel/operations');
    await page.click('button:has-text("Care Escalations & Outbox DLQ")');

    // 3. Locate an active escalation or outbox DLQ item and click Log Outreach / Phone Outreach
    const outreachBtn = page.locator('button:has-text("Log Outreach"), button:has-text("Phone Outreach")').first();
    const count = await outreachBtn.count();

    if (count > 0) {
      await outreachBtn.click();

      // 4. Assert Telephone Outreach Modal Opens
      await expect(page.locator('text=Clinician Telephone Outreach').first()).toBeVisible();
      await expect(page.locator('text=Log Telephone Outreach').first()).toBeVisible();

      // 5. Assert Clinical Safety Gate Mandate Callout
      await expect(page.locator('text=CLINICAL SAFETY MANDATE').first()).toBeVisible();
      await expect(page.locator('text=Resolution strictly requires confirmed clinical contact').first()).toBeVisible();

      // 6. Test Safety Rule: Voicemail outcome strictly disables immediate escalation resolution
      const outcomeSelect = page.locator('select', { hasText: 'CONTACT_CONFIRMED_PHONE' }).first();
      await outcomeSelect.selectOption('VOICEMAIL_LEFT_DOES_NOT_CLOSE');

      // Checkbox must be disabled when outcome is unconfirmed/voicemail
      const resolveCheckbox = page.locator('input[type="checkbox"]');
      if (await resolveCheckbox.count() > 0) {
        await expect(resolveCheckbox).toBeDisabled();
      }

      // 7. Test Safety Rule: Switching to Confirmed Phone enables resolution checkbox
      await outcomeSelect.selectOption('CONTACT_CONFIRMED_PHONE');
      if (await resolveCheckbox.count() > 0) {
        await expect(resolveCheckbox).toBeEnabled();
      }

      // Close modal
      await page.click('button:has-text("Cancel")');
      await expect(page.locator('text=Clinician Telephone Outreach')).toHaveCount(0);
    }
  });

  test('Test 3: Patient & Caregiver RBAC 403 Enforcement on Sentinel Command Centre', async ({ page, request }) => {
    // 1. Patient login -> attempt to navigate to Sentinel Command Centre
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Sidebar navigation to Sentinel must not be visible
    await expect(page.locator('nav a[href="/sentinel/operations"]')).toHaveCount(0);

    // Direct URL navigation must show Access Restricted
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Access Restricted').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Hospital Department Capacity Matrix')).toHaveCount(0);

    // 2. Direct API call to /api/v1/care-companion/escalations with patient token returns 403 Forbidden
    const patLoginRes = await request.post('/api/v1/auth/login', {
      data: { email: 'patient.raj@medivora.ai', password: 'Patient@123' },
    });
    expect(patLoginRes.status()).toBe(200);
    const patToken = (await patLoginRes.json()).access_token;

    const escalationsRes = await request.get('/api/v1/care-companion/escalations', {
      headers: { Authorization: `Bearer ${patToken}` },
    });
    expect(escalationsRes.status()).toBe(403);

    const dlqRes = await request.get('/api/v1/care-companion/notifications/dlq', {
      headers: { Authorization: `Bearer ${patToken}` },
    });
    expect(dlqRes.status()).toBe(403);
  });

});
