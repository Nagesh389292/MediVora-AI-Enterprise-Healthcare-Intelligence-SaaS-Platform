import { test, expect } from '@playwright/test';

test.describe('MediVora AI Phase 6E — FHIR R4 & Healthcare Interoperability Control Plane E2E', () => {
  test('Admin registers endpoint and Doctor exercises CapabilityStatement, Bundle Import/Export, HL7 Ingest/Duplicate/DLQ Replay & Terminology', async ({
    page,
  }) => {
    // 1. Admin logs in to register simulated integration endpoint (ADMIN-restricted mutation)
    await page.goto('/login');
    await page.fill('input[type="email"]', 'admin@medivora.ai');
    await page.fill('input[type="password"]', 'Admin@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    const navLink = page.locator('a[href="/interoperability"]');
    await expect(navLink).toBeVisible({ timeout: 10000 });
    await navLink.click();
    await expect(page).toHaveURL(/.*interoperability/);

    await expect(page.getByTestId('interoperability-console')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=SYNTHETIC_WORKFLOW_VALIDATION_ONLY').first()).toBeVisible();
    await expect(
      page.locator('text=Local Simulated Exchange Only — No External Hospital / Live ABDM Connection').first()
    ).toBeVisible();

    await page.click('button:has-text("Connections Manager")');
    await expect(page.getByTestId('interop-connections-tab')).toBeVisible();
    const uniqueName = `Local FHIR Sandbox ${Date.now()}`;
    await page.fill('input[placeholder*="Local Synthea FHIR Sandbox"]', uniqueName);
    await page.click('button:has-text("Register Local Endpoint")');
    await expect(page.locator(`text=${uniqueName}`).first()).toBeVisible({ timeout: 10000 });

    // 2. Doctor logs in for clinical FHIR exploration, HL7 workflows & terminology lookup
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);
    await page.goto('/interoperability');
    await expect(page.getByTestId('interoperability-console')).toBeVisible({ timeout: 15000 });

    // 4. FHIR R4 Explorer & Bundle Import/Export
    await page.click('button:has-text("FHIR R4 Explorer & Bundle")');
    await expect(page.getByTestId('interop-fhir-tab')).toBeVisible();
    await expect(page.locator('text=FHIR R4 CapabilityStatement (/api/v1/fhir/metadata)').first()).toBeVisible();
    await page.click('button:has-text("Inspect CapabilityStatement JSON")');
    await expect(page.locator('text=CapabilityStatement').first()).toBeVisible();

    await page.click('button:has-text("Search R4")');
    await expect(page.getByTestId('fhir-bundle-json-preview')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('button:has-text("Export Bundle JSON")')).toBeVisible();

    await page.click('button:has-text("POST /fhir/Bundle")');
    await expect(
      page.getByTestId('fhir-bundle-import-result').or(page.getByTestId('fhir-operation-outcome'))
    ).toBeVisible({ timeout: 10000 });

    // 5. HL7 v2 / ADT Ingest, Duplicate Detection & Malformed DLQ Replay
    await page.click('button:has-text("HL7 v2 / ADT & DLQ Replay")');
    await expect(page.getByTestId('interop-hl7-tab')).toBeVisible();

    await page.click('button:has-text("Load ADT^A01")');
    await page.click('button:has-text("Ingest HL7 v2 Message")');
    await expect(page.getByTestId('hl7-ack-inspector')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('hl7-ack-inspector')).toContainText('ACK: AA');

    // Re-submit exact same MSH-10 payload -> DUPLICATE_SKIPPED
    await page.click('button:has-text("Ingest HL7 v2 Message")');
    await expect(page.getByTestId('hl7-ack-inspector')).toContainText('DUPLICATE_SKIPPED', { timeout: 10000 });

    // Submit malformed HL7 -> FAILED/DEAD_LETTER -> Audited Replay
    await page.click('button:has-text("Load MALFORMED")');
    await page.click('button:has-text("Ingest HL7 v2 Message")');
    await expect(page.getByTestId('hl7-ack-inspector')).toContainText(/ACK: A[ER]/, { timeout: 10000 });
    const replayBtn = page.locator('button:has-text("Audited Replay")').first();
    await expect(replayBtn).toBeVisible({ timeout: 10000 });
    await replayBtn.click();

    // 6. Terminology Crosswalk & ABDM Readiness
    await page.click('button:has-text("Terminology & ABDM Readiness")');
    await expect(page.getByTestId('interop-terminology-tab')).toBeVisible();
    await expect(page.getByTestId('abdm-assessment-card')).toContainText('NOT_ABHA_LIVE_CONNECTED');
    await page.click('button:has-text("Lookup Terminology Crosswalk")');
  });

  test('Patient role is denied access to Interoperability Console and APIs', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Sidebar link must be hidden for PATIENT
    await expect(page.locator('a[href="/interoperability"]')).toHaveCount(0);

    // Direct route navigation shows Access Restricted
    await page.goto('/interoperability');
    await expect(page.getByTestId('interoperability-access-denied')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('interoperability-access-denied')).toContainText('Access Restricted');

    // Server API enforces 403 RBAC
    const token = await page.evaluate(() => localStorage.getItem('medivora_token'));
    expect(token).toBeTruthy();
    const apiBase = process.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1';
    const resp = await page.request.get(`${apiBase}/interoperability/summary`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(resp.status()).toBe(403);
  });
});
