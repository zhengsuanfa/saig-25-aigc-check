import { defineConfig } from '@playwright/test'
import base from './playwright.config'

// Captures the 5 real-application key screenshots into ../evidence (not a test layer; run on demand):
//   npx playwright test -c playwright.evidence.config.ts
export default defineConfig({ ...base, testDir: './e2e-evidence', reporter: [['list']], globalSetup: './e2e/global-setup.ts' })
