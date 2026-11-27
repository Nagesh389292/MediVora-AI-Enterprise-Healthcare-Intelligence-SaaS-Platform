import { defineConfig, devices } from '@playwright/test';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/**
 * Playwright E2E configuration (medivora_e2e_db isolated backend).
 * Note: `workers: 1` and `fullyParallel: false` are intentionally retained because
 * Phase 4-6E specs perform stateful mutations against shared seeded patient,
 * instruction, governance, and HL7/FHIR tables in `medivora_e2e_db`.
 * Set `PW_REUSE_SERVER=1` locally when iterating against an already-running E2E backend.
 */
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 60000,
  expect: {
    timeout: 10000,
  },
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [
    ['list'],
    ['json', { outputFile: 'test-results/playwright-results.json' }],
  ],
  use: {
    baseURL: 'http://localhost:3000',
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
  webServer: [
    {
      command: 'python -m uvicorn app.main:app --port 8000',
      cwd: path.resolve(__dirname, '../backend'),
      url: 'http://localhost:8000/health',
      env: {
        ...process.env,
        DATABASE_URL:
          process.env.DATABASE_URL ||
          'postgresql+asyncpg://medivora:medivora_secure_pass@localhost:5433/medivora_e2e_db',
      },
      reuseExistingServer: process.env.PW_REUSE_SERVER === '1',
      timeout: 30000,
    },
    {
      command: 'npm run dev -- --port 3000',
      cwd: __dirname,
      url: 'http://localhost:3000',
      reuseExistingServer: process.env.PW_REUSE_SERVER === '1',
      timeout: 30000,
    },
  ],
});
