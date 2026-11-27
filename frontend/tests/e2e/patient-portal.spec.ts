import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';

test.describe('MediVora AI Phase 4 - Patient Self-Service Portal E2E Suite (Task 2)', () => {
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
  });

  const saveArtifact = (sourcePath: string, destFileName: string) => {
    try {
      const destPath = path.join(artifactDir, destFileName);
      fs.copyFileSync(sourcePath, destPath);
    } catch (e) {
      console.warn(`Could not copy to artifact dir: ${e}`);
    }
  };

  test('Test 1: Patient Login & Health Dashboard Overview', async ({ page }) => {
    // 1. Patient logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Patient Care Portal
    await page.goto('/portal');
    await expect(page).toHaveURL(/.*portal/);

    // 3. Verify Patient Header & Identity
    await expect(page.locator('text=Active Care Portal').first()).toBeVisible();
    await expect(page.locator('h1').first()).toContainText('Rajesh Mehta');

    // 4. Verify Emergency Guidance Card
    await expect(page.locator('text=Emergency Guidance').first()).toBeVisible();
    await expect(page.locator('text=Mode:').first()).toBeVisible();

    // 5. Verify Metric Cards
    await expect(page.locator('text=Approved Instructions').first()).toBeVisible();
    await expect(page.locator('text=Medication Adherence').first()).toBeVisible();
    await expect(page.locator('text=Upcoming Visits').first()).toBeVisible();

    // 6. Capture Dashboard Screenshot
    const shotPath = 'test-results/screenshots/screen-patient-dashboard.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-patient-dashboard.png');
  });

  test('Test 2: Emergency Guidance Operating Mode & Language Fallback', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');
    await expect(page.locator('text=Emergency Guidance').first()).toBeVisible();

    // Verify operating mode badge
    await expect(page.locator('text=Mode:').first()).toBeVisible();

    // Switch language to Spanish
    const langSelect = page.locator('select').first();
    await langSelect.selectOption('es');
    await expect(page.locator('text=emergencia').first()).toBeVisible();

    // Switch back to English
    await langSelect.selectOption('en');
    await expect(page.locator('text=Emergency Guidance').first()).toBeVisible();
  });

  test('Test 3: Instructions & Teach-Back Confirmation Modal', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');

    // Click Instructions tab
    await page.click('button:has-text("Instructions")');
    await expect(page.locator('text=Discharge & Care Instructions').first()).toBeVisible();

    // If an instruction exists, test Teach-Back confirmation
    const teachBackBtn = page.locator('button:has-text("Teach-Back Confirmation")').first();
    if (await teachBackBtn.isVisible()) {
      await teachBackBtn.click();
      await expect(page.locator('text=Educational Teach-Back Confirmation').first()).toBeVisible();

      // Fill in answers
      const inputs = page.locator('input[type="text"]');
      const count = await inputs.count();
      for (let i = 0; i < count; i++) {
        await inputs.nth(i).fill('Verified patient understanding response');
      }

      // Submit teach-back
      await page.click('button:has-text("Submit Teach-Back")');
      await expect(page.locator('text=Confirmation Recorded').first()).toBeVisible();
      await page.click('button:has-text("Done")');
    }

    // Capture Instructions Screenshot
    const shotPath = 'test-results/screenshots/screen-patient-instructions.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-patient-instructions.png');
  });

  test('Test 4: Medication Reminders & One-Tap Dose Logging', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');

    // Click Medications tab
    await page.click('button:has-text("Medications & Doses")');
    await expect(page.locator('text=Medication Reminders & Adherence').first()).toBeVisible();
    await expect(page.locator('text=Clinical Safeguard Notice').first()).toBeVisible();

    // Check for dose logging button
    const takenBtn = page.locator('button:has-text("Taken")').first();
    if (await takenBtn.isVisible()) {
      await takenBtn.click();
      await expect(page.locator('text=Patient Confirmed').first()).toBeVisible();
    }

    // Capture Medications Screenshot
    const shotPath = 'test-results/screenshots/screen-patient-medications.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-patient-medications.png');
  });

  test('Test 5: Recovery Check-In & Service Recovery Questions', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');

    // Click Recovery tab
    await page.click('button:has-text("Recovery Check-In")');
    await expect(page.locator('text=Post-Discharge Recovery Survey').first()).toBeVisible();

    // Click Questions & Tickets tab
    await page.click('button:has-text("Questions & Tickets")');
    await expect(page.locator('text=Questions & Service Recovery').first()).toBeVisible();
    await expect(page.locator('button:has-text("Ask New Question")').first()).toBeVisible();
  });

  test('Test 6: Mobile Responsive View (375px Viewport)', async ({ page }) => {
    // Set viewport to mobile iPhone SE
    await page.setViewportSize({ width: 375, height: 812 });

    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');
    await expect(page.locator('h1').first()).toContainText('Rajesh Mehta');
    await expect(page.locator('text=Emergency Guidance').first()).toBeVisible();

    // Capture Mobile Screenshot
    const shotPath = 'test-results/screenshots/screen-patient-mobile.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-patient-mobile.png');
  });
});
