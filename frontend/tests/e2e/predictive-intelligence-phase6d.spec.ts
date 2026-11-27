import { test, expect } from '@playwright/test';

test.describe('MediVora AI Phase 6D — Production MLOps, Telemetry, Calibration & Rollout UI E2E', () => {
  test('Inference Telemetry, Version Comparison, Calibration/PSI Charts & Request Cancellation', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Predictive Intelligence Console
    await page.goto('/predictive-intelligence');
    await expect(
      page.locator('text=Clinical Predictive Intelligence & Model Governance Console').first()
    ).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=SYNTHETIC_WORKFLOW_VALIDATION_ONLY').first()).toBeVisible();
    await expect(page.locator('text=Non-Autonomous Advisory Only').first()).toBeVisible();

    // 3. Run governed scoring & verify Champion role + latency + SHAP drivers
    await page.click('button:has-text("Compute Advisory Risk Score")');
    await expect(page.locator('text=Local SHAP Feature Attribution Drivers').first()).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('CHAMPION', { exact: true }).first()).toBeVisible();

    // 4. Verify AbortController cancellation UX on delayed inference request
    await page.route('**/api/v1/predictive-intelligence/predictions/run', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 4000));
      await route.abort();
    });
    await page.click('button:has-text("Compute Advisory Risk Score")');
    const cancelBtn = page.locator('button:has-text("Cancel")');
    await expect(cancelBtn).toBeVisible({ timeout: 5000 });
    await cancelBtn.click();
    await expect(page.getByTestId('inference-timeout-cancel-banner')).toBeVisible({ timeout: 5000 });
    await expect(page.getByTestId('inference-timeout-cancel-banner')).toContainText(
      'No prediction score was fabricated.'
    );
    await page.unroute('**/api/v1/predictive-intelligence/predictions/run');

    // 5. Verify Model Performance & SHAP tab: Phase 6D Telemetry & Model Version Comparison
    await page.click('button:has-text("Model Performance & SHAP")');
    await expect(
      page.locator('text=Mandatory Evidence Disclaimer: SYNTHETIC_WORKFLOW_VALIDATION_ONLY').first()
    ).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('inference-telemetry-panel')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('inference-telemetry-panel')).toContainText('Latency p50 / p95');
    await expect(page.getByTestId('inference-telemetry-panel')).toContainText('Model Cache Hit Rate');
    await expect(page.getByTestId('inference-telemetry-panel')).toContainText('Champion / Shadow Runs');
    await expect(page.getByTestId('model-version-comparison-panel')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('model-version-comparison-panel')).toContainText(
      'SYNTHETIC_WORKFLOW_VALIDATION_ONLY'
    );

    // 6. Verify Governance, Evidence & Drift tab: Calibration/PSI charts & Lifecycle Controls
    await page.click('button:has-text("Governance, Evidence & Drift")');
    await expect(
      page.locator('text=Governed Model Registry & Dual-Approval Cryptographic Receipts').first()
    ).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('calibration-drift-charts')).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('calibration-drift-charts')).toContainText('Expected Calibration Error (ECE)');
    await expect(page.getByTestId('calibration-drift-charts')).toContainText('Live Brier Score');
    await expect(page.getByTestId('calibration-drift-charts')).toContainText('Snapshot Decryption Errors');
    await expect(page.getByTestId('calibration-drift-charts')).toContainText('Calibration Reliability Curve');
    await expect(page.locator('button:has-text("Stage Shadow")').first()).toBeVisible();
    await expect(page.locator('button:has-text("Promote Champion")').first()).toBeVisible();
    await expect(page.locator('button:has-text("Retire / Rollback")').first()).toBeVisible();
  });
});
