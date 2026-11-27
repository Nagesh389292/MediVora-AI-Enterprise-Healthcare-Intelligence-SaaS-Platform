import { defineConfig, devices } from '@playwright/test';

/**
 * Live-stack Playwright configuration (targets PW_BASE_URL, e.g. Nginx/Docker on port 8080).
 * Keeps `workers: 1` & `fullyParallel: false` to avoid cross-spec DB race conditions on
 * stateful clinical/governance workflows.
 */
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 60000,
  expect: {
    timeout: 12000,
  },
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.PW_BASE_URL || 'http://localhost:3000',
    actionTimeout: 10000,
    navigationTimeout: 20000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
    headless: true,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
