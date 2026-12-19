import { defineConfig } from '@playwright/test'
import base from './playwright.config'

// Real SAIG chain in a real browser (paid: 1 chat call). Not part of test-all; run by scripts/test-real.sh:
//   npx playwright test -c playwright.real.config.ts
// The isolated test stack is started with SAIG_REAL=1 so it loads backend/.env (git-ignored); the key stays server-side.
const API = Number(process.env.TEST_API_PORT || 9125)
const WEB = Number(process.env.TEST_WEB_PORT || 6125)
export default defineConfig({
  ...base,
  testDir: './e2e-real',
  reporter: [['list']],
  globalSetup: undefined,
  webServer: [
    { command: 'bash ../scripts/test-stack.sh', url: `http://127.0.0.1:${API}/api/v1/health`, timeout: 120_000, reuseExistingServer: false,
      env: { TEST_API_PORT: String(API), SAIG_REAL: '1' } },
    { command: `npx vite --host 127.0.0.1 --port ${WEB} --strictPort`, url: `http://127.0.0.1:${WEB}/`, timeout: 60_000, reuseExistingServer: false,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${API}`, VITE_PORT: String(WEB) } },
  ],
})
