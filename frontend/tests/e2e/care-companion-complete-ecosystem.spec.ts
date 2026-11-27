import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';
import { execSync } from 'child_process';

test.describe('MediVora AI Phase 4 Task 5 — Master Connected Care Companion Ecosystem E2E Suite', () => {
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

    // Ensure E2E database has required test accounts and active records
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

  test('Test 1: Master Journey — Doctor Governance Console & Oversight (Clinician Role)', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Care Companion Governance Console
    await page.goto('/care-companion');
    await expect(page).toHaveURL(/.*care-companion/);
    await expect(page.locator('text=Care Companion Governance Console').first()).toBeVisible({ timeout: 15000 });

    // 3. Verify Operational Metrics
    await expect(page.locator('text=Pending Approval').first()).toBeVisible();
    await expect(page.locator('text=Translation Review').first()).toBeVisible();
    await expect(page.locator('text=Active Instructions').first()).toBeVisible();
    await expect(page.locator('text=Care Escalations').first()).toBeVisible();

    // 4. Verify Governance Sections
    await expect(page.locator('text=Instructions Awaiting Clinical Approval').first()).toBeVisible();
    await expect(page.locator('text=Translation Governance Review Queue').first()).toBeVisible();
    await expect(page.locator('text=Active Emergency Oversight Protocol').first()).toBeVisible();

    // 5. Capture screenshot
    const shotPath = 'test-results/screenshots/screen-master-1-doctor-governance.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-master-1-doctor-governance.png');
  });

  test('Test 2: Master Journey — Patient Care Portal, Instructions & Teach-Back (Patient Role)', async ({ page }) => {
    // 1. Patient logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Patient Care Portal
    await page.goto('/portal');
    await expect(page).toHaveURL(/.*portal/);
    await expect(page.locator('text=Active Care Portal').first()).toBeVisible({ timeout: 15000 });

    // 3. Verify Patient Identity and Active Care Plan
    await expect(page.locator('h1').first()).toContainText('Rajesh Mehta');
    await expect(page.locator('text=Emergency Guidance').first()).toBeVisible();

    // 4. Navigate to Instructions Tab and verify Plain-Language Directives
    const instrTab = page.locator('button:has-text("Care Directives"), button:has-text("Instructions")').first();
    if (await instrTab.isVisible()) {
      await instrTab.click();
      await page.waitForTimeout(500);
    }
    await expect(page.locator('text=Cardiovascular recovery').first()).toBeVisible({ timeout: 10000 });

    // 5. Navigate to Medications & Verify Dose Checklist
    await page.click('button:has-text("Medications & Doses")');
    await expect(page.locator('text=Medication Reminders & Adherence').first()).toBeVisible({ timeout: 10000 });

    // 6. Capture screenshot
    const shotPath = 'test-results/screenshots/screen-master-2-patient-portal.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-master-2-patient-portal.png');
  });

  test('Test 3: Master Journey — Caregiver Portal, Switcher & Proxy Dose Assistance (Caregiver Role)', async ({ page }) => {
    // 1. Caregiver logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'caregiver.priya@medivora.ai');
    await page.fill('input[type="password"]', 'Caregiver@123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(1000);

    // 2. Navigate to Caregiver Portal
    await page.goto('/caregiver');
    await expect(page).toHaveURL(/.*caregiver/);
    await expect(page.locator('text=Caregiver & Family Workspace').first()).toBeVisible({ timeout: 15000 });

    // 3. Verify Multi-Dependent Switcher
    await expect(page.locator('text=Rajesh Mehta').first()).toBeVisible();
    await expect(page.locator('text=Ananya Sen').first()).toBeVisible();

    // 4. Verify Legal Authority Governance Banner
    await expect(page.locator('text=Caregiver Legal Governance').first()).toBeVisible();

    // 5. Select Rajesh Mehta and click Medication Assistance tab
    await page.click('button:has-text("Rajesh Mehta")');
    await page.waitForTimeout(500);

    await page.click('button:has-text("Medication Assistance")');
    await expect(page.locator('text=Medication Assistance Administration').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Non-impersonation: Logged under your identity').first()).toBeVisible();

    // 6. Capture screenshot
    const shotPath = 'test-results/screenshots/screen-master-3-caregiver-workspace.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-master-3-caregiver-workspace.png');
  });

  test('Test 4: Master Journey — Sentinel Operations Command Centre & Clinical Outreach (Triage Role)', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Sentinel Operations Command Centre
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Hospital Operations Command Centre').first()).toBeVisible({ timeout: 15000 });

    // 3. Switch to Tab 6: Care Escalations & Outbox DLQ
    const careTab = page.locator('button:has-text("Care Escalations & Outbox DLQ")').first();
    await expect(careTab).toBeVisible({ timeout: 10000 });
    await careTab.click();

    // 4. Verify Unified Operational Surveillance Metrics
    await expect(page.locator('text=Unified Operations Surveillance').first()).toBeVisible();
    await expect(page.locator('text=Clinical Escalations Queue').first()).toBeVisible();
    await expect(page.locator('text=Notification Outbox Dead-Letter Queue (DLQ)').first()).toBeVisible();

    // 5. Capture screenshot
    const shotPath = 'test-results/screenshots/screen-master-4-sentinel-command.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-master-4-sentinel-command.png');
  });

  test('Test 5: Master Journey — Security Boundaries, Role Scoping & Access Denial', async ({ page, request }) => {
    // 1. Patient logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Sidebar navigation to Sentinel is not visible for patient
    await expect(page.locator('nav a[href="/sentinel/operations"]')).toHaveCount(0);

    // 3. Direct URL navigation to /sentinel/operations displays Access Restricted banner
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Access Restricted').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Hospital Department Capacity Matrix')).toHaveCount(0);

    // 4. Direct API call to Sentinel Escalations with patient token returns 403 Forbidden
    const patLoginRes = await request.post('http://localhost:8000/api/v1/auth/login', {
      data: { email: 'patient.raj@medivora.ai', password: 'Patient@123' },
    });
    expect(patLoginRes.status()).toBe(200);
    const patToken = (await patLoginRes.json()).access_token;

    const escalationsRes = await request.get('http://localhost:8000/api/v1/care-companion/escalations', {
      headers: { Authorization: `Bearer ${patToken}` },
    });
    expect(escalationsRes.status()).toBe(403);

    const dlqRes = await request.get('http://localhost:8000/api/v1/care-companion/notifications/dlq', {
      headers: { Authorization: `Bearer ${patToken}` },
    });
    expect(dlqRes.status()).toBe(403);

    // 5. Capture screenshot of verified security boundary
    const shotPath = 'test-results/screenshots/screen-master-5-access-denied.png';
    await page.screenshot({ path: shotPath, fullPage: true });
    saveArtifact(shotPath, 'screen-master-5-access-denied.png');
  });

});
