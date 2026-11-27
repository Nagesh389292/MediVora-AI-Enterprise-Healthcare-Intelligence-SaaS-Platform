import { test, expect } from '@playwright/test';

test.describe('MediVora AI Phase 5 — Predictive Intelligence, Care Gaps & Governance E2E', () => {
  test('Multi-Module Predictive Intelligence Console, Sentinel Tab 7 & Inline Patient Chart Card', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Verify upgraded Doclinic/Rhythm dashboard + interactive 3D stage + segmented progress
    await expect(page.locator('text=Body Systems & 3D Telemetry Twin').first()).toBeVisible({ timeout: 15000 });
    await page.click('button:has-text("Wings 3D")');
    await expect(page.locator('text=3D Isometric Wing Occupancy Twin').first()).toBeVisible();
    await expect(page.locator('text=Monthly Progress').first()).toBeVisible();

    // Navigate to Workforce & Capacity Planning Studio
    await page.goto('/capacity-planning');
    await expect(page.getByTestId('workforce-capacity-studio')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=Rolling 3-Quarter Supply vs Demand Runway').first()).toBeVisible();
    await expect(page.locator('text=Role & Practice Supply-Demand Matrix').first()).toBeVisible();
    await expect(page.locator('text=Forecast Accuracy vs Actuals Tracking').first()).toBeVisible();

    // Persist a workforce scenario snapshot and verify loadable list
    await page.fill('input[placeholder*="Scenario name"]', 'Phase 6A Live E2E Scenario');
    await page.click('button:has-text("Save Scenario Snapshot")');
    await expect(page.locator('text=Scenario persisted to PostgreSQL with audit trail.').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Phase 6A Live E2E Scenario').first()).toBeVisible();

    // 2. Open Phase 5 Predictive Intelligence console
    await page.goto('/predictive-intelligence');
    await expect(
      page.locator('text=Clinical Predictive Intelligence & Model Governance Console').first()
    ).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=SYNTHETIC_WORKFLOW_VALIDATION_ONLY').first()).toBeVisible();

    // 3. Run live advisory score on an eligible discharged encounter
    await page.click('button:has-text("Compute Advisory Risk Score")');
    await expect(page.locator('text=Local SHAP Feature Attribution Drivers').first()).toBeVisible({ timeout: 15000 });

    // 4. Verify Model Performance & SHAP tab (including LACE/HOSPITAL benchmarks + synthetic notice)
    await page.click('button:has-text("Model Performance & SHAP")');
    await expect(
      page.locator('text=Mandatory Evidence Disclaimer: SYNTHETIC_WORKFLOW_VALIDATION_ONLY').first()
    ).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Candidate Model Family Comparison (AUROC)').first()).toBeVisible();

    // 5. Verify Clinical Review Queue tab & Governance tab
    await page.click('button:has-text("Clinical Review Queue")');
    await expect(page.locator('text=Human-in-the-Loop Clinical Review Queue').first()).toBeVisible();

    await page.click('button:has-text("Governance, Evidence & Drift")');
    await expect(
      page.locator('text=Governed Model Registry & Dual-Approval Cryptographic Receipts').first()
    ).toBeVisible();
    await expect(page.locator('text=Immutable Feature Catalog (feat-v1.0.0').first()).toBeVisible();

    // 6. Verify Sentinel Command Centre Tab 7 ("Predictive Risk & Care Gaps")
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Hospital Operations Command Centre').first()).toBeVisible({ timeout: 15000 });
    await page.click('button:has-text("Predictive Risk & Care Gaps")');
    await expect(page.getByTestId('sentinel-tab-7-panel')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=Nurse Navigator Proactive Care-Gap Queue').first()).toBeVisible();
    await expect(page.locator('text=Departmental Bed Occupancy Forecast (24h / 48h / 7d)').first()).toBeVisible();
    await expect(page.locator('text=ELOS vs ALOS Discharge Bottleneck Predictor').first()).toBeVisible();

    // 7. Verify inline Risk & SHAP Card on a Patient Detail chart
    await page.goto('/patients');
    await expect(page.locator('table tbody tr').first()).toBeVisible({ timeout: 15000 });
    await page.locator('table tbody tr').first().locator('button').first().click();
    await expect(page.getByTestId('patient-chart-risk-card')).toBeVisible({ timeout: 15000 });

    // 8. Verify Proactive Care-Gap Continuity Surveillance card on Patient Journey page
    await page.goto('/my-journey');
    await expect(page.getByTestId('patient-journey-care-gaps')).toBeVisible({ timeout: 15000 });
  });
});
