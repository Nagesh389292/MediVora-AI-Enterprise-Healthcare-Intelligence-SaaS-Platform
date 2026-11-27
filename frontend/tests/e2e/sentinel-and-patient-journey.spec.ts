import { test, expect } from '@playwright/test';
import { execSync } from 'child_process';

test.describe('MediVora AI — Sentinel Hospital Operations & Patient Journey E2E Suite', () => {
  test.beforeAll(async () => {
    try {
      execSync(
        'python -c "import psycopg2; c=psycopg2.connect(\'postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db\'); cur=c.cursor(); cur.execute(\'UPDATE workflow_tasks SET status=%s, assigned_user_id=NULL WHERE title LIKE %s\', (\'PENDING\', \'%Discharge Medication Reconciliation%\')); c.commit(); c.close()"',
        { stdio: 'ignore' }
      );
    } catch {
      // Optional reset if non-local DB is configured
    }
  });

  test('Test 8: Hospital Operations Command Centre (300-Bed Sentinel, Task Assignment & Resolution)', async ({ page }) => {
    // 1. Doctor / Clinical Director logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Hospital Operations Command Centre
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Hospital Operations Command Centre').first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator('text=300-Bed Multi-Specialty Facility').first()).toBeVisible();

    // 3. Verify Operational KPIs & 300-Bed Total
    await expect(page.locator('text=Total Beds').first()).toBeVisible();
    await expect(page.locator('text=300').first()).toBeVisible();
    await expect(page.locator('text=Occupancy Rate').first()).toBeVisible();
    await expect(page.locator('text=Bed Cleaning').first()).toBeVisible();
    await expect(page.locator('text=Critical Safety Alerts').first()).toBeVisible();

    // 4. Inspect Department Capacity Matrix
    await expect(page.locator('text=Hospital Department Capacity Matrix').first()).toBeVisible();
    await expect(page.locator('text=Emergency Department').first()).toBeVisible();
    await expect(page.locator('text=Medical Intensive Care Unit').first()).toBeVisible();

    // 5. Click on Emergency Department to open Bed Turnover Drawer
    await page.locator('text=Emergency Department').first().click();
    await expect(page.locator('text=Live Beds: Emergency Department').first()).toBeVisible({ timeout: 10000 });

    // 6. Navigate to Dependency Bottleneck Matrix & Operational Workflow Tasks Queue
    await page.click('button:has-text("Dependency Bottlenecks")');
    await expect(page.locator('text=Hospital Operational Dependency Graph').first()).toBeVisible();
    await expect(page.locator('text=Operational Workflow Tasks & Ownership Queue').first()).toBeVisible();

    // Locate the root prerequisite task (Discharge Medication Reconciliation), assign to Dr. Sharma, and resolve with evidence
    const rootTaskCard = page.locator('[data-testid^="workflow-task-"]', {
      hasText: 'Discharge Medication Reconciliation',
    }).first();
    await expect(rootTaskCard).toBeVisible({ timeout: 10000 });

    await rootTaskCard.locator('button:has-text("Assign to Me")').click();
    await expect(page.locator('text=Assigned task to Dr. Priya Sharma').first()).toBeVisible({ timeout: 10000 });
    await expect(rootTaskCard).toContainText('Dr. Priya Sharma');

    await rootTaskCard.locator('button:has-text("Resolve Task")').click();
    await expect(page.locator('text=Resolution Verification').first()).toBeVisible();
    await page.fill(
      'textarea[placeholder*="Document clinician verification"]',
      'Verified anticoagulant dose and discharge medication schedule with inpatient cardiology and pharmacy teams.'
    );
    await page.click('button:has-text("Confirm Resolution")');

    await expect(page.locator('text=Workflow task completed with resolution evidence').first()).toBeVisible({ timeout: 10000 });
    await expect(rootTaskCard).toContainText('COMPLETED');

    // 7. Navigate to Safety Surveillance Tab
    await page.click('button:has-text("Safety Surveillance")');
    await expect(page.locator('text=Deteriorating Patient Safety Surveillance').first()).toBeVisible();

    // 8. Navigate to Surgical Readiness Tab
    await page.click('button:has-text("Surgical Readiness")');
    await expect(page.locator('text=Operating Theatre (OR-01 - 08) 5-Point Readiness Engine').first()).toBeVisible();
    await expect(page.locator('text=1. Surgical Consent').first()).toBeVisible();

    // 9. Navigate to Discharge & Revenue Tab
    await page.click('button:has-text("Discharge & Revenue Integrity")');
    await expect(page.locator('text=6-Stage Patient Discharge Flow').first()).toBeVisible();
    await expect(page.locator('text=Insurance Pre-Authorization & Clinical Documentation Integrity').first()).toBeVisible();
  });

  test('Test 9: Patient Portal Journey Experience (Self Login, Timeline Milestones, Discharge, Financials & Passport)', async ({ page }) => {
    // 1. Patient logs into their own portal session (Rajesh Mehta)
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // Sidebar must hide staff-only Hospital Operations for PATIENT role
    await expect(page.locator('nav a[href="/sentinel/operations"]')).toHaveCount(0);

    // 2. Navigate to Patient Care Journey Page
    await page.goto('/my-journey');
    await expect(page.locator('text=Patient Care Journey & Guidance Platform').first()).toBeVisible({ timeout: 15000 });
    const patientSelect = page.locator('select').first();
    await expect(patientSelect).toBeVisible();
    await expect(patientSelect.locator('option:checked')).toContainText('Rajesh Mehta');

    // 3. Verify Reassuring "What happens next?" guidance banner
    await expect(page.locator('text=What happens next with your care:').first()).toBeVisible();

    // 4. Verify Event-Driven Care Progression contains both COMPLETED and pending milestones
    await expect(page.locator('text=Event-Driven Care Progression').first()).toBeVisible();
    await expect(page.locator('text=COMPLETED').first()).toBeVisible();
    await expect(page.locator('text=AWAITING_ACTION').first()).toBeVisible();

    // 5. Open Care Companion AI Assistant Tab
    await page.click('button:has-text("Care Companion")');
    await expect(page.locator('text=MediVora Care Companion').first()).toBeVisible();

    // 6. Ask Care Companion a practical question
    const queryInput = page.locator('input[placeholder*="Ask a question about your care"]');
    await queryInput.fill('Can I drink water before my ultrasound?');
    await page.locator('button:has(svg.lucide-send)').click();
    await expect(page.locator('text=Can I drink water before my ultrasound?').first()).toBeVisible();

    // 7. Switch to Plain-Language Discharge Plan Tab
    await page.click('button:has-text("Plain-Language Discharge Plan")');
    await expect(page.locator('text=Personalized Discharge Care Plan').first()).toBeVisible({ timeout: 10000 });

    // 8. Switch to Financial Transparency Tab
    await page.click('button:has-text("Cost Transparency & Dispute")');
    await expect(page.locator('text=Treatment Financial Estimates & Billed Charges').first()).toBeVisible();

    // 9. Switch to Verifiable Medical Passport Tab & Caregiver/Consent section
    await page.click('button:has-text("Verifiable Medical Passport")');
    await expect(page.locator('text=Cryptographically Sealed by MediVora Healthcare Platform').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=SHA-256 Seal:').first()).toBeVisible();
    await expect(page.locator('text=Caregiver Delegation & Data-Sharing Consent').first()).toBeVisible();
  });

  test('Test 10: Care Companion Emergency Interception & Strict RBAC / Cross-Patient 403 Enforcement', async ({ page, request }) => {
    // 1. Authenticate as Doctor and resolve seeded Rajesh & Ananya IDs dynamically
    const docLoginRes = await request.post('http://localhost:8000/api/v1/auth/login', {
      data: { email: 'dr.sharma@medivora.ai', password: 'Doctor@123' },
    });
    expect(docLoginRes.status()).toBe(200);
    const docToken = (await docLoginRes.json()).access_token;

    const patsRes = await request.get('http://localhost:8000/api/v1/patients', {
      headers: { Authorization: `Bearer ${docToken}` },
    });
    expect(patsRes.status()).toBe(200);
    const patsBody = await patsRes.json();
    const patients = patsBody.items || patsBody;
    const rajesh = patients.find((p: any) => p.mrn === 'MRN-MEHTA-001');
    const ananya = patients.find((p: any) => p.mrn === 'MRN-SEN-002');
    expect(rajesh).toBeTruthy();
    expect(ananya).toBeTruthy();

    // 2. Query Companion with life-threatening symptom and assert Emergency Intercept Guardrails
    const companionRes = await request.post(
      `http://localhost:8000/api/v1/patient-journey/companion/${rajesh.id}/query`,
      {
        headers: { Authorization: `Bearer ${docToken}` },
        data: {
          query: 'I have severe retrosternal chest pain radiating to my left arm and breathlessness',
          language: 'en',
        },
      }
    );
    expect(companionRes.status()).toBe(200);
    const data = await companionRes.json();
    expect(data.is_emergency_routed).toBe(true);
    expect(data.answer).toContain('EMERGENCY ALERT');
    expect(data.source_category).toBe('EMERGENCY');
    expect(data.safety_disclaimer).toContain('emergency triage');

    // 3. Authenticate as Patient Rajesh and assert unauthorized endpoints + cross-patient journey fail with 403
    const patLoginRes = await request.post('http://localhost:8000/api/v1/auth/login', {
      data: { email: 'patient.raj@medivora.ai', password: 'Patient@123' },
    });
    expect(patLoginRes.status()).toBe(200);
    const patToken = (await patLoginRes.json()).access_token;

    const sentinelAttempt = await request.get('http://localhost:8000/api/v1/sentinel/operations/summary', {
      headers: { Authorization: `Bearer ${patToken}` },
    });
    expect(sentinelAttempt.status()).toBe(403);

    const crossPatientJourneyAttempt = await request.get(
      `http://localhost:8000/api/v1/patient-journey/timeline/${ananya.id}`,
      { headers: { Authorization: `Bearer ${patToken}` } }
    );
    expect(crossPatientJourneyAttempt.status()).toBe(403);

    // 4. Verify UI blocks PATIENT role if directly visiting /sentinel/operations
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);
    await page.goto('/sentinel/operations');
    await expect(page.locator('text=Access Restricted').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Hospital Department Capacity Matrix')).toHaveCount(0);
  });

  test('Test 11: Mobile Viewport (375x812) Responsive Drawer Navigation & Overflow Check', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });

    // Patient logs into portal on mobile viewport -> lands cleanly on patient dashboard without 403 error
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);
    await expect(page.locator('text=Open My Care Journey').first()).toBeVisible({ timeout: 10000 });

    // Verify zero horizontal document overflow on mobile dashboard
    const dashOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    );
    expect(dashOverflow).toBe(true);

    // Open mobile navigation drawer, navigate to /my-journey, verify drawer renders link cleanly
    const menuBtn = page.locator('button[aria-label="Open navigation menu"]');
    await expect(menuBtn).toBeVisible();
    await menuBtn.click();

    const journeyNavLink = page.locator('nav a[href="/my-journey"]');
    await expect(journeyNavLink).toBeVisible();
    await journeyNavLink.click();

    await expect(page).toHaveURL(/.*my-journey/);
    await expect(page.locator('text=Patient Care Journey & Guidance Platform').first()).toBeVisible({ timeout: 15000 });

    const journeyOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    );
    expect(journeyOverflow).toBe(true);
  });

});
