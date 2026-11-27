import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';
import { execSync } from 'child_process';

test.describe('MediVora AI Phase 4 - Caregiver & Family Access Ecosystem E2E Suite (Task 3)', () => {
  const artifactDir = 'C:/Users/NAGESH REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/screenshots';

  test.beforeAll(async () => {
    // Ensure screenshot directories exist
    const localDir = path.resolve('test-results/screenshots');
    if (!fs.existsSync(localDir)) {
      fs.mkdirSync(localDir, { recursive: true });
    }
    if (!fs.existsSync(artifactDir)) {
      fs.mkdirSync(artifactDir, { recursive: true });
    }

    // Seed deterministic caregiver test data into medivora_e2e_db
    try {
      execSync('python "C:/Users/NAGESH REDDY/.gemini/antigravity/brain/8a5403b5-4b7b-4dfa-8e79-fe592fd6038e/scratch/seed_caregiver_e2e.py"', { stdio: 'inherit' });
    } catch (e) {
      console.warn(`Seed execution notice: ${e}`);
    }
  });

  const saveArtifact = (sourcePath: string, destFileName: string) => {
    try {
      const destPath = path.join(artifactDir, destFileName);
      fs.copyFileSync(sourcePath, destPath);
    } catch (e) {
      console.warn(`Could not copy to artifact dir: ${e}`);
    }
  };

  test('Test 1: Caregiver Login & Multi-Dependent Switcher', async ({ page }) => {
    // 1. Caregiver logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    // 2. Navigate to Caregiver Portal
    await page.goto('/caregiver');
    await expect(page).toHaveURL(/.*caregiver/);

    // 3. Verify Caregiver Identity & Legal Governance Banner
    await expect(page.locator('text=Caregiver & Family Workspace').first()).toBeVisible();
    await expect(page.locator('text=Caregiver Legal Governance').first()).toBeVisible();

    // 4. Verify Multi-Dependent Switcher shows Rajesh Mehta and Ananya Sen
    await expect(page.locator('text=Assisting Dependent').first()).toBeVisible();
    await expect(page.locator('text=Rajesh Mehta').first()).toBeVisible();
    await expect(page.locator('text=Ananya Sen').first()).toBeVisible();

    // 5. Verify Emergency Protocol Card
    await expect(page.locator('text=Caregiver Emergency Protocol').first()).toBeVisible();
    await expect(page.locator('text=Emergency:').first()).toBeVisible();

    // 6. Capture Caregiver Dashboard Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-dashboard.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-dashboard.png');
  });

  test('Test 2: Relative Switching & Care Instructions View', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/caregiver');

    // Click on Rajesh Mehta in switcher
    await page.click('button:has-text("Rajesh Mehta")');
    await page.waitForTimeout(500);

    // Click Care Instructions Tab
    await page.click('button:has-text("Care Instructions")');
    await expect(page.locator('text=Discharge Care Plan').first()).toBeVisible();
    await expect(page.locator('text=Follow-up Instructions:').first()).toBeVisible();

    // Capture Caregiver Instructions Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-instructions.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-instructions.png');
  });

  test('Test 3: Medication Assistance & Dose Logging with Attribution', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/caregiver');

    // Select Rajesh Mehta (FULL_CARE_DELEGATE)
    await page.click('button:has-text("Rajesh Mehta")');
    await page.waitForTimeout(500);

    // Click Medication Assistance Tab
    await page.click('button:has-text("Medication Assistance")');
    await expect(page.locator('text=Medication Assistance Administration').first()).toBeVisible();
    await expect(page.locator('text=Non-impersonation: Logged under your identity').first()).toBeVisible();

    // Click Log Dose button
    const logBtn = page.locator('button:has-text("Log Dose")').first();
    await expect(logBtn).toBeVisible();
    await logBtn.click();

    // Verify modal attribution badge
    await expect(page.locator('text=Attribution:').first()).toBeVisible();
    await expect(page.locator('strong:has-text("CAREGIVER_REPORTED")').first()).toBeVisible();

    // Fill notes and record
    await page.fill('textarea', 'Administered morning blood pressure medication with breakfast');
    await page.click('button:has-text("Record Assistance")');

    // Verify confirmation banner
    await expect(page.locator('text=Medication assistance recorded as TAKEN with explicit CAREGIVER_REPORTED attribution.').first()).toBeVisible();

    // Capture Caregiver Medications Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-medications.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-medications.png');
  });

  test('Test 4: Scoped Permission Guard for APPOINTMENTS_ONLY Dependent', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/caregiver');

    // Switch to Ananya Sen (granted APPOINTMENTS_ONLY)
    await page.click('button:has-text("Ananya Sen")');
    await page.waitForTimeout(500);

    // Click Medication Assistance Tab
    await page.click('button:has-text("Medication Assistance")');

    // Verify Scoped Access Notice
    await expect(page.locator('text=Medication Tracking Gated').first()).toBeVisible();
    await expect(page.locator('text=APPOINTMENTS_ONLY').first()).toBeVisible();

    // Verify Visits tab is permitted
    await page.click('button:has-text("Visits")');
    await page.waitForTimeout(500);

    // Capture Scoped Guard Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-scoped-guard.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-scoped-guard.png');
  });

  test('Test 5: Patient Portal Caregiver Delegation Tab & Invitation', async ({ page }) => {
    // Patient Rajesh Mehta logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/portal');

    // Click Caregivers & Delegation Tab
    await page.click('button:has-text("Caregivers & Delegation")');
    await expect(page.locator('text=Family & Caregiver Access Delegation').first()).toBeVisible();
    await expect(page.locator('text=Consent Active').first()).toBeVisible();

    // Verify Priya Mehta in authorized table
    await expect(page.locator('text=Priya Mehta').first()).toBeVisible();
    await expect(page.locator('text=FULL CARE DELEGATE').first()).toBeVisible();

    // Capture Patient Caregiver Delegation Screenshot
    const shotPath = 'test-results/screenshots/screen-patient-caregivers-tab.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-patient-caregivers-tab.png');
  });

  test('Test 6: Immediate Fail-Closed Revocation Lockout', async ({ page }) => {
    // 1. Patient logs in and suspends global caregiver consent
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/portal');
    await page.click('button:has-text("Caregivers & Delegation")');

    // Click Suspend Global Access button
    await page.click('button:has-text("Suspend Global Access")');
    await expect(page.locator('text=Global caregiver access suspended').first()).toBeVisible();

    // 2. Caregiver logs in to check Rajesh Mehta
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/caregiver');
    await page.click('button:has-text("Rajesh Mehta")');
    await page.waitForTimeout(500);

    // Verify Fail-Closed Banner
    await expect(page.locator('text=Access Restricted: Delegation Inactive or Consent Revoked (Fail-Closed)').first()).toBeVisible();

    // Capture Fail-Closed Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-fail-closed.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-fail-closed.png');

    // Clean up: Reactivate consent for test idempotency
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);
    await page.goto('/portal');
    await page.click('button:has-text("Caregivers & Delegation")');
    await page.click('button:has-text("Reactivate Global Access")');
    await expect(page.locator('text=Global caregiver access enabled').first()).toBeVisible();
  });

  test('Test 7: Caregiver Mobile Responsive View (375px Viewport)', async ({ page }) => {
    // Set mobile viewport
    await page.setViewportSize({ width: 375, height: 812 });

    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    await page.goto('/caregiver');
    await expect(page.locator('text=Caregiver & Family Workspace').first()).toBeVisible();
    await page.click('button:has-text("Rajesh Mehta")');
    await expect(page.locator('text=Caregiver Emergency Protocol').first()).toBeVisible();

    // Capture Mobile Screenshot
    const shotPath = 'test-results/screenshots/screen-caregiver-mobile.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-caregiver-mobile.png');
  });
});
