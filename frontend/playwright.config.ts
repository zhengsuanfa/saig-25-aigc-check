import { defineConfig, devices } from '@playwright/test'

// Isolated test environment: API 9125 (+worker, YINHE_ENV=test, fresh data dir), web 6125.
// Uses the system Google Chrome (channel: 'chrome'); no browser download needed.
const API = Number(process.env.TEST_API_PORT || 9125)
const WEB = Number(process.env.TEST_WEB_PORT || 6125)

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['json', { outputFile: 'test-results/e2e-results.json' }], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: `http://127.0.0.1:${WEB}`,
    channel: 'chrome',
    acceptDownloads: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    viewport: { width: 1586, height: 992 },
  },
  projects: [{ name: 'chrome', use: { ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1586, height: 992 } } }],
  globalSetup: './e2e/global-setup.ts',
  webServer: [
    {
      command: `bash ../scripts/test-stack.sh`,
      url: `http://127.0.0.1:${API}/api/v1/health`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: { TEST_API_PORT: String(API) },
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${WEB} --strictPort`,
      url: `http://127.0.0.1:${WEB}/`,
      timeout: 60_000,
      reuseExistingServer: false,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${API}`, VITE_PORT: String(WEB) },
    },
  ],
})
