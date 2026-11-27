import { test, expect, Page } from '@playwright/test';

interface A11yAuditOptions {
  pageName: string;
  requireNavLandmark?: boolean;
  requireTablistAria?: boolean;
  strictInputLabels?: boolean;
}

async function auditPageAccessibility(page: Page, opts: A11yAuditOptions) {
  const report = await page.evaluate((options) => {
    const isVisible = (el: Element): boolean => {
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
        return false;
      }
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };

    const parseRgba = (colorStr: string): [number, number, number, number] | null => {
      const m = colorStr.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] !== undefined ? Number(m[4]) : 1];
    };

    const luminance = (r: number, g: number, b: number): number => {
      const toLinear = (v: number) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * toLinear(r) + 0.7152 * toLinear(g) + 0.0722 * toLinear(b);
    };

    const contrastRatio = (fg: [number, number, number], bg: [number, number, number]): number => {
      const l1 = luminance(fg[0], fg[1], fg[2]);
      const l2 = luminance(bg[0], bg[1], bg[2]);
      const lighter = Math.max(l1, l2);
      const darker = Math.min(l1, l2);
      return (lighter + 0.05) / (darker + 0.05);
    };

    const effectiveBg = (el: Element | null): [number, number, number] => {
      let cur: Element | null = el;
      while (cur) {
        const rgba = parseRgba(window.getComputedStyle(cur).backgroundColor);
        if (rgba && rgba[3] > 0.2) {
          return [rgba[0], rgba[1], rgba[2]];
        }
        cur = cur.parentElement;
      }
      return [248, 250, 252];
    };

    const lang = document.documentElement.getAttribute('lang') || '';
    const title = document.title.trim();
    const h1Count = Array.from(document.querySelectorAll('h1')).filter(isVisible).length;
    const mainCount = Array.from(document.querySelectorAll('main, [role="main"]')).filter(isVisible).length;
    const navCount = Array.from(document.querySelectorAll('nav, [role="navigation"]')).filter(isVisible).length;

    const unlabeledButtons: string[] = [];
    Array.from(document.querySelectorAll('button')).forEach((btn) => {
      if (!isVisible(btn)) return;
      const text = (btn.innerText || btn.textContent || '').trim();
      const aria = (btn.getAttribute('aria-label') || '').trim();
      const ariaBy = (btn.getAttribute('aria-labelledby') || '').trim();
      const titleAttr = (btn.getAttribute('title') || '').trim();
      if (!text && !aria && !ariaBy && !titleAttr) {
        unlabeledButtons.push(btn.outerHTML.slice(0, 120));
      }
    });

    const unlabeledLinks: string[] = [];
    Array.from(document.querySelectorAll('a[href]')).forEach((a) => {
      if (!isVisible(a)) return;
      const text = (a.innerText || a.textContent || '').trim();
      const aria = (a.getAttribute('aria-label') || '').trim();
      const titleAttr = (a.getAttribute('title') || '').trim();
      if (!text && !aria && !titleAttr) {
        unlabeledLinks.push(a.outerHTML.slice(0, 120));
      }
    });

    const unlabeledControls: string[] = [];
    Array.from(document.querySelectorAll('input, select, textarea')).forEach((ctrl) => {
      if (!isVisible(ctrl)) return;
      const inputEl = ctrl as HTMLInputElement;
      if (inputEl.type === 'hidden') return;
      const hasLabel = inputEl.labels && inputEl.labels.length > 0;
      const hasWrappingLabel = Boolean(ctrl.closest('label'));
      const hasAria = Boolean(
        (ctrl.getAttribute('aria-label') || '').trim() ||
          (ctrl.getAttribute('aria-labelledby') || '').trim() ||
          (ctrl.getAttribute('title') || '').trim()
      );
      const hasPlaceholder = Boolean((ctrl.getAttribute('placeholder') || '').trim());
      if (options.strictInputLabels) {
        if (!hasLabel && !hasWrappingLabel && !hasAria) {
          unlabeledControls.push(ctrl.outerHTML.slice(0, 120));
        }
      } else if (!hasLabel && !hasWrappingLabel && !hasAria && !hasPlaceholder) {
        unlabeledControls.push(ctrl.outerHTML.slice(0, 120));
      }
    });

    const imagesMissingAlt: string[] = [];
    Array.from(document.querySelectorAll('img')).forEach((img) => {
      if (!isVisible(img)) return;
      if (!img.hasAttribute('alt')) {
        imagesMissingAlt.push(img.outerHTML.slice(0, 120));
      }
    });

    const badDialogs: string[] = [];
    Array.from(document.querySelectorAll('[role="dialog"]')).forEach((dlg) => {
      if (!isVisible(dlg)) return;
      if (dlg.getAttribute('aria-modal') !== 'true') {
        badDialogs.push(dlg.outerHTML.slice(0, 120));
      }
    });

    const tabElements = Array.from(document.querySelectorAll('[role="tab"]')).filter(isVisible);
    const badTabs = tabElements
      .filter((t) => !['true', 'false'].includes(t.getAttribute('aria-selected') || ''))
      .map((t) => t.outerHTML.slice(0, 120));

    const contrastFailures: string[] = [];
    const h1 = Array.from(document.querySelectorAll('h1')).find(isVisible);
    if (h1) {
      const style = window.getComputedStyle(h1);
      const fg = parseRgba(style.color);
      const bg = effectiveBg(h1);
      if (fg) {
        const ratio = contrastRatio([fg[0], fg[1], fg[2]], bg);
        const fontSize = parseFloat(style.fontSize);
        const isBold = parseInt(style.fontWeight, 10) >= 700;
        const threshold = fontSize >= 24 || (isBold && fontSize >= 18.66) ? 3.0 : 4.5;
        if (ratio < threshold) {
          contrastFailures.push(`H1 contrast ${ratio.toFixed(2)} < ${threshold}`);
        }
      }
    }

    return {
      lang,
      title,
      h1Count,
      mainCount,
      navCount,
      unlabeledButtons,
      unlabeledLinks,
      unlabeledControls,
      imagesMissingAlt,
      badDialogs,
      tabCount: tabElements.length,
      badTabs,
      contrastFailures,
    };
  }, opts);

  expect(report.lang, `${opts.pageName}: <html lang>`).toBe('en');
  expect(report.title.length, `${opts.pageName}: document.title`).toBeGreaterThan(0);
  expect(report.h1Count, `${opts.pageName}: visible <h1>`).toBeGreaterThanOrEqual(1);
  expect(report.mainCount, `${opts.pageName}: <main> landmark`).toBeGreaterThanOrEqual(1);
  if (opts.requireNavLandmark) {
    expect(report.navCount, `${opts.pageName}: <nav> landmark`).toBeGreaterThanOrEqual(1);
  }
  expect(report.unlabeledButtons, `${opts.pageName}: unlabeled buttons`).toEqual([]);
  expect(report.unlabeledLinks, `${opts.pageName}: unlabeled links`).toEqual([]);
  expect(report.unlabeledControls, `${opts.pageName}: unlabeled form controls`).toEqual([]);
  expect(report.imagesMissingAlt, `${opts.pageName}: images missing alt`).toEqual([]);
  expect(report.badDialogs, `${opts.pageName}: dialogs missing aria-modal`).toEqual([]);
  if (opts.requireTablistAria) {
    expect(report.tabCount, `${opts.pageName}: visible role="tab" elements`).toBeGreaterThanOrEqual(2);
    expect(report.badTabs, `${opts.pageName}: tabs missing aria-selected`).toEqual([]);
  }
  expect(report.contrastFailures, `${opts.pageName}: WCAG AA contrast`).toEqual([]);

  // Keyboard navigation sanity: Tab moves focus to an interactive element
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  const activeTag = await page.evaluate(() => document.activeElement?.tagName || 'BODY');
  expect(['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA']).toContain(activeTag);
}

test.describe('MediVora AI Phase 6F — Automated Accessibility (WCAG 2.1 AA, ARIA & Keyboard)', () => {
  test('Login, Clinical Dashboard, AI Clinical Governance & Interoperability Phase 6E Accessibility Audit', async ({
    page,
  }) => {
    // 1. Login Page
    await page.goto('/login');
    await expect(page.locator('input[type="email"]')).toBeVisible({ timeout: 15000 });
    await auditPageAccessibility(page, {
      pageName: 'LoginPage',
      requireNavLandmark: false,
      strictInputLabels: true,
    });

    // Sign in as Doctor
    await page.fill('input[type="email"]', 'dr.sharma@medivora.ai');
    await page.fill('input[type="password"]', 'Doctor@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    // 2. Clinical Dashboard (wait for lazy DashboardLayout + DashboardPage transition to commit)
    await expect(page.locator('nav').first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 });
    await auditPageAccessibility(page, {
      pageName: 'ClinicalDashboard',
      requireNavLandmark: true,
    });

    // 3. AI Clinical Governance (Predictive Intelligence Phase 6D)
    await page.goto('/predictive-intelligence');
    await expect(
      page.locator('text=Clinical Predictive Intelligence & Model Governance Console').first()
    ).toBeVisible({ timeout: 15000 });
    await auditPageAccessibility(page, {
      pageName: 'PredictiveIntelligencePage',
      requireNavLandmark: true,
      requireTablistAria: true,
      strictInputLabels: true,
    });

    // 4. Interoperability Control Plane (Phase 6E)
    await page.goto('/interoperability');
    await expect(page.getByTestId('interoperability-console')).toBeVisible({ timeout: 15000 });
    await auditPageAccessibility(page, {
      pageName: 'InteroperabilityPage',
      requireNavLandmark: true,
      requireTablistAria: true,
      strictInputLabels: true,
    });
  });

  test('Patient Portal & Consent Accessibility Audit', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', 'patient.raj@medivora.ai');
    await page.fill('input[type="password"]', 'Patient@123');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/.*dashboard/);

    await page.goto('/portal');
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 });
    await auditPageAccessibility(page, {
      pageName: 'PatientPortalPage',
      requireNavLandmark: true,
    });

    // Switch to Caregivers & Consent Delegation view if tab button is present
    const caregiversTab = page.locator('button:has-text("Caregivers")').first();
    if (await caregiversTab.isVisible()) {
      await caregiversTab.click();
      await expect(page.locator('text=Caregiver').first()).toBeVisible({ timeout: 10000 });
      await auditPageAccessibility(page, {
        pageName: 'PatientPortalConsentTab',
        requireNavLandmark: true,
      });
    }
  });
});
