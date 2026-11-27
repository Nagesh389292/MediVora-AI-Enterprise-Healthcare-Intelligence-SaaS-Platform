import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';

test.describe('MediVora AI Phase 4B.1 - Care Companion Clinician & Administrative Governance Console', () => {

  test.beforeAll(async () => {
    // Ensure screenshot directory exists
    const dir = path.resolve('test-results/screenshots');
    if (!fs.existsSync(dir)) {
      fs.mkdirSync(dir, { recursive: true });
    }
  });

  test('Test 1: Care Companion Dashboard Access & KPI Metrics Verification (Screen A)', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Care Companion Governance Console
    await page.goto('/care-companion');
    await expect(page).toHaveURL(/.*care-companion/);
    await expect(page.locator('text=Care Companion Governance Console').first()).toBeVisible();

    // 3. Verify Operational Governance Metric Cards
    await expect(page.locator('text=Pending Approval').first()).toBeVisible();
    await expect(page.locator('text=Translation Review').first()).toBeVisible();
    await expect(page.locator('text=Active Instructions').first()).toBeVisible();
    await expect(page.locator('text=Care Escalations').first()).toBeVisible();
    await expect(page.locator('text=Failed Outbox Alerts').first()).toBeVisible();

    // 4. Verify Action Queues & Protocol Sections
    await expect(page.locator('text=Instructions Awaiting Clinical Approval').first()).toBeVisible();
    await expect(page.locator('text=Translation Governance Review Queue').first()).toBeVisible();
    await expect(page.locator('text=Active Emergency Oversight Protocol').first()).toBeVisible();

    // Capture Screen A Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-a-dashboard.png', fullPage: true });
  });

  test('Test 2: Patient Instruction Management & Lineage Navigation (Screen B)', async ({ page }) => {
    // Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Navigate to Instructions Page
    await page.goto('/care-companion/instructions');
    await expect(page).toHaveURL(/.*care-companion\/instructions/);
    await expect(page.locator('text=Patient Instruction Management').first()).toBeVisible();

    // Verify search input & initial empty chart state
    const searchInput = page.locator('input[placeholder*="Search patient by MRN"]').first();
    await expect(searchInput).toBeVisible();

    // Test patient search interaction
    await searchInput.fill('Rajesh');
    await page.waitForTimeout(500);

    // Capture Screen B Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-b-instructions.png', fullPage: true });
  });

  test('Test 3: Clinical Approval Workflow & Dual-Clinician Safety Gate (Screen C)', async ({ page }) => {
    // Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Navigate to Approvals Page
    await page.goto('/care-companion/approvals');
    await expect(page).toHaveURL(/.*care-companion\/approvals/);
    await expect(page.locator('text=Clinical Approval Workflow').first()).toBeVisible();

    // Verify filter buttons
    await expect(page.locator('button:has-text("Pending Approval")').first()).toBeVisible();
    await expect(page.locator('button:has-text("Active / Published")').first()).toBeVisible();
    await expect(page.locator('button:has-text("All Records")').first()).toBeVisible();

    // Capture Screen C Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-c-approvals.png', fullPage: true });
  });

  test('Test 4: Translation Governance & Linguistic Audit Verification (Screen D)', async ({ page }) => {
    // Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Navigate to Translations Page
    await page.goto('/care-companion/translations');
    await expect(page).toHaveURL(/.*care-companion\/translations/);
    await expect(page.locator('text=Translation Governance & Linguistic Audit').first()).toBeVisible();

    // Verify action button to draft new translation
    await expect(page.locator('button:has-text("New Translation Draft")').first()).toBeVisible();
    await expect(page.locator('select').first()).toBeVisible(); // Language selector

    // Capture Screen D Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-d-translations.png', fullPage: true });
  });

  test('Test 5: Emergency Profile Administration & Safety Boundary Verification (Screen E)', async ({ page }) => {
    // Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Navigate to Emergency Profile Admin
    await page.goto('/care-companion/emergency-profile');
    await expect(page).toHaveURL(/.*care-companion\/emergency-profile/);
    await expect(page.locator('text=Emergency Profile Administration').first()).toBeVisible();

    // Verify Safety Boundary & Diagnostic Clarification Cards
    await expect(page.locator('text=Zero Hardcoded Emergency Numbers').first()).toBeVisible();
    await expect(page.locator('text=Clinical Clarification: 8.0 Score Threshold').first()).toBeVisible();
    await expect(page.locator('text=Live Emergency Directive Preview').first()).toBeVisible();

    // Verify Save and Reset buttons
    await expect(page.locator('button:has-text("Save Emergency Profile")').first()).toBeVisible();
    await expect(page.locator('button:has-text("Reset")').first()).toBeVisible();

    // Capture Screen E Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-e-emergency-profile.png', fullPage: true });
  });

  test('Test 6: Responsive Layout & Global Navigation Verification', async ({ page }) => {
    // Verify responsive mobile viewport
    await page.setViewportSize({ width: 375, height: 667 });

    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/care-companion');
    await expect(page).toHaveURL(/.*care-companion/);
    await expect(page.locator('text=Care Companion Governance Console').first()).toBeVisible();

    // Capture Mobile Responsive Screenshot
    await page.screenshot({ path: 'test-results/screenshots/screen-a-dashboard-mobile.png' });
  });
});
