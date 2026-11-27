import { test, expect } from '@playwright/test';

test.describe('MediVora AI Enterprise Healthcare - Clinical End-to-End Workflow', () => {

  test('Test 1: Doctor Login & Dashboard Verification', async ({ page }) => {
    // 1. Navigate to login page
    await page.goto('/login');
    await expect(page).toHaveURL(/.*login/);
    await expect(page.locator('text=MediVora').first()).toBeVisible();

    // 2. Doctor logs in with credentials
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');

    // 3. Assert redirected to dashboard
    await expect(page).toHaveURL(/.*dashboard/);

    // 4. Verify Doctor session and organization header
    await expect(page.locator('text=Dr. Priya Sharma').first()).toBeVisible();

    // 5. Verify 4 KPI cards
    await expect(page.locator('text=Total Active Patients').first()).toBeVisible();
    await expect(page.locator('text=Consultations Today').first()).toBeVisible();
    await expect(page.locator('text=Critical Clinical Alerts').first()).toBeVisible();
    await expect(page.locator('text=Diagnostic Lab Orders').first()).toBeVisible();

    // 6. Verify Longitudinal Vital Trends and Patient Queue sections
    await expect(page.locator('text=Ward Hemodynamics & Vitals Monitoring').first()).toBeVisible();
    await expect(page.locator("text=Today's Patient Queue").first()).toBeVisible();
  });

  test('Test 2: Patient Search & Longitudinal EHR Chart Navigation', async ({ page }) => {
    // 1. Doctor logs in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Patient Directory
    await page.goto('/patients');
    await expect(page.locator('text=Patient Master Directory').first()).toBeVisible();

    // 3. Search for patient "Rajesh"
    const searchInput = page.locator('input[placeholder*="Search by first name"]');
    await searchInput.fill('Rajesh');
    await page.waitForTimeout(600); // debounce wait

    // 4. Verify patient row appears in the directory table
    await expect(page.locator('text=Rajesh Mehta').first()).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=MRN-MEHTA-001').first()).toBeVisible();

    // 5. Open Longitudinal Patient Chart
    await page.locator('tr:has-text("Rajesh Mehta") button:has-text("View Chart")').click();
    await expect(page).toHaveURL(/.*patients\/[a-f0-9-]+/);

    // 6. Verify Master Demographic Card and Allergy Status
    await expect(page.locator('h1:has-text("Rajesh Mehta")')).toBeVisible();
    await expect(page.locator('text=MRN-MEHTA-001').first()).toBeVisible();
    await expect(page.locator('text=Known Allergy').first()).toBeVisible();
  });

  test('Test 3: Encounter Creation with Structured SOAP Notes & Diagnosis', async ({ page }) => {
    // 1. Doctor logs in and navigates to Rajesh Mehta's chart
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/patients');
    const searchInput = page.locator('input[placeholder*="Search by first name"]');
    await searchInput.fill('Rajesh');
    await page.waitForTimeout(600);
    await page.locator('tr:has-text("Rajesh Mehta") button:has-text("View Chart")').click();
    await expect(page).toHaveURL(/.*patients\/[a-f0-9-]+/);

    // 2. Click "New Consultation"
    await page.locator('button:has-text("New Consultation")').click();

    // 3. Modal opens: Fill SOAP notes & ICD-10 diagnosis
    await expect(page.locator('text=Start Clinical Consultation Encounter')).toBeVisible();
    await page.fill('input[placeholder*="Recurrent retrosternal"]', 'Acute severe lethargy and muscular fatigue');
    await page.fill('textarea[placeholder*="Patient reports"]', 'Patient describes acute onset of severe muscular weakness and occasional palpitations over past 48 hours.');
    await page.fill('textarea[placeholder*="Physical exam"], textarea[placeholder*="BP 138/86"]', 'BP 152/94 mmHg, HR 106 bpm irregular rhythm. Bilateral lower limb reflexes diminished.');
    await page.fill('textarea[placeholder*="Stage 1 Essential"]', 'Suspected severe electrolyte dysregulation (Hyperkalemia) with cardiac conduction vulnerability.');
    await page.fill('textarea[placeholder*="Initiate low sodium"]', 'Order urgent STAT serum potassium and electrolyte panel. Continuous cardiac telemetry.');

    // Diagnosis
    await page.fill('input[value="I10"]', 'E87.5');
    await page.fill('input[value="Essential (primary) hypertension"]', 'Hyperkalemia');

    // 4. Submit encounter
    await page.click('button:has-text("Sign & Open Encounter")');

    // 5. Verify modal closed and encounter appears in the longitudinal timeline
    await expect(page.locator('text=Start Clinical Consultation Encounter')).not.toBeVisible();
    await expect(page.locator('text=Acute severe lethargy and muscular fatigue').first()).toBeVisible({ timeout: 10000 });
  });

  test('Test 4: Physician Lab Ordering (STAT Serum Potassium)', async ({ page }) => {
    // 1. Doctor logs in and navigates to Rajesh Mehta's chart
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/patients');
    const searchInput = page.locator('input[placeholder*="Search by first name"]');
    await searchInput.fill('Rajesh');
    await page.waitForTimeout(600);
    await page.locator('tr:has-text("Rajesh Mehta") button:has-text("View Chart")').click();

    // 2. Click "Order Lab Panel"
    await page.locator('button:has-text("Order Lab Panel")').click();
    await expect(page.locator('text=Create Clinical Laboratory Order')).toBeVisible();

    // 3. Select Priority = STAT
    await page.locator('select').filter({ hasText: 'Routine' }).selectOption('STAT');

    // 4. Select Serum Potassium from the test catalog
    await page.locator('text=Serum Potassium (K+)').first().click();

    // 5. Transmit Order
    await page.click('button:has-text("Send Order")');
    await expect(page.locator('text=Create Clinical Laboratory Order')).not.toBeVisible();
  });

  test('Test 5: Lab Tech Workflow, Result Entry & Critical Alert Triggering', async ({ page }) => {
    // 1. Sign in as Lab Technician
    await page.goto('/login');
    await page.fill('input[type="email"]', 'lab.tech1@medivora.ai');
    await page.fill('input[type="password"]', 'LabTech@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Navigate to Diagnostics Queue
    await page.goto('/diagnostics');
    await expect(page.locator('text=Diagnostics & Clinical Laboratory')).toBeVisible();

    // 3. Wait for orders table to render and locate "Enter Results" button
    await page.waitForSelector('button:has-text("Enter Results")');
    const enterResultsBtn = page.locator('button:has-text("Enter Results")').first();
    await enterResultsBtn.click();

    // 4. Results modal opens
    await expect(page.locator('text=Enter Verified Laboratory Results')).toBeVisible();

    // 5. Enter Critical Result Value: 6.8 mmol/L (Reference high is ~5.1 -> >25% elevation triggers CRITICAL)
    const valInput = page.locator('input[placeholder*="Enter value"]').first();
    await valInput.fill('6.8');

    // Verify UI reacts with CRITICAL ALERT flag
    await expect(page.locator('text=CRITICAL ALERT').first()).toBeVisible();

    // 6. Sign and Submit verified results
    await page.click('button:has-text("Verify & Publish Results")');
    await expect(page.locator('text=Enter Verified Laboratory Results')).not.toBeVisible();

    // 7. Verify the Diagnostics page table reflects Critical Alert badge
    await expect(page.locator('span:has-text("Critical Alert")').first()).toBeVisible({ timeout: 10000 });
  });

  test('Test 6: Closed-Loop Doctor Verification of Critical Alert', async ({ page }) => {
    // 1. Doctor signs back in
    await page.goto('/login');
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Verify Doctor Dashboard Alert Queue displays critical clinical alerts
    await expect(page.locator('text=Critical Clinical Alerts').first()).toBeVisible();
    await expect(page.locator('text=Rajesh Mehta').first()).toBeVisible({ timeout: 10000 });

    // 3. Navigate to Diagnostics to verify verified completed order
    await page.goto('/diagnostics');
    await expect(page.locator('span:has-text("Critical Alert")').first()).toBeVisible();
  });

  test('Test 7: Direct API RBAC Enforcement Verification', async ({ request }) => {
    // A. Authenticate as Lab Tech
    const labLoginRes = await request.post('/api/v1/auth/login', {
      data: {
        email: 'lab.tech1@medivora.ai',
        password: 'LabTech@123',
      },
    });
    expect(labLoginRes.status()).toBe(200);
    const labToken = (await labLoginRes.json()).access_token;

    // Direct Call 1: Lab Tech attempts to access patient longitudinal clinical SOAP chart
    const chartAttempt = await request.get(
      '/api/v1/patients/f0a858f3-3c23-4ed0-a9e7-a488bce3ae88/chart',
      {
        headers: { Authorization: `Bearer ${labToken}` },
      }
    );
    // Role check: Only DOCTOR, PATIENT (self), and ADMIN can view chart; LAB_TECH must receive 403 Forbidden
    expect(chartAttempt.status()).toBe(403);
    const chartDetail = (await chartAttempt.json()).detail;
    expect(chartDetail).toContain('Access restricted');

    // B. Authenticate as Patient
    const patLoginRes = await request.post('/api/v1/auth/login', {
      data: {
        email: 'patient.raj@medivora.ai',
        password: 'Patient@123',
      },
    });
    expect(patLoginRes.status()).toBe(200);
    const patToken = (await patLoginRes.json()).access_token;

    // Direct Call 2: Patient attempts to create clinical encounter
    const encAttempt = await request.post('/api/v1/encounters', {
      headers: { Authorization: `Bearer ${patToken}` },
      data: {
        patient_id: 'f0a858f3-3c23-4ed0-a9e7-a488bce3ae88',
        encounter_type: 'OUTPATIENT',
        chief_complaint: 'Unauthorized encounter creation attempt',
      },
    });
    // Role check: Only DOCTOR can create encounters; PATIENT must receive 403 Forbidden
    expect(encAttempt.status()).toBe(403);
    const encDetail = (await encAttempt.json()).detail;
    expect(encDetail).toContain('Operation not permitted');
  });

});
