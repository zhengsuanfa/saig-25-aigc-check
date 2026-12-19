import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { test, expect, ROOT, FIX, AUTHORIZED, useOperator, uploadAndCheck } from '../e2e/helpers'

// Real screenshots of the decorative motion layer (isolated test stack), 1586×992:
//   npx playwright test -c playwright.evidence.config.ts e2e-evidence/motion.spec.ts
test.describe.configure({ mode: 'serial' })
const OUT = resolve(ROOT, 'evidence', 'motion')
const IMG = resolve(FIX, 'motion-evidence.png')

test('motion: locate scan sweep, reduced-motion fallback, readback flow', async ({ page }) => {
  test.setTimeout(300_000)
  mkdirSync(OUT, { recursive: true })
  execFileSync(resolve(ROOT, 'backend/.venv/bin/python'), ['-c', `
import sys; sys.path.insert(0, 'tests')
from testkit import labelled_png
open(sys.argv[1], 'wb').write(labelled_png(seed=7200, text="AI生成", corner="右下"))
`, IMG], { cwd: resolve(ROOT, 'backend') })
  await page.setViewportSize({ width: 1586, height: 992 })
  await useOperator(page)
  await uploadAndCheck(page, [IMG, AUTHORIZED])
  const row = page.locator('[data-testid=work-row][data-name="motion-evidence.png"]')
  await expect(row.locator('[data-status]')).toHaveAttribute('data-status', 'detected', { timeout: 120_000 })
  await row.getByRole('link', { name: /定位标识/ }).click()
  const layer = page.getByTestId('fx-scan').first()
  await expect(layer).toHaveAttribute('data-fx-state', 'webgl')
  await page.waitForTimeout(450)          // mid-sweep: the band is part-way down the artwork
  await page.screenshot({ path: resolve(OUT, 'locate-scan.png') })
  const locateUrl = page.url()

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(locateUrl)
  await expect(layer).toHaveAttribute('data-fx-state', 'reduced')
  await page.waitForTimeout(300)
  await page.screenshot({ path: resolve(OUT, 'locate-reduced-motion.png') })
  await page.emulateMedia({ reducedMotion: 'no-preference' })

  // readback: hold the real write-copy request for 2.5 s so the flow along the steps can be photographed
  await useOperator(page)
  await page.locator('[data-testid=work-row][data-name="authorized.png"]').getByRole('link', { name: /补标预览/ }).click()
  await page.getByTestId('rights').check()
  await page.getByTestId('basis').fill('项目自制测试卡；授权仅限测试副本')
  await page.getByTestId('operator').fill('证据截图')
  await page.getByTestId('save-copy').click()
  await expect(page).toHaveURL(/\/readback\?source=art_/)
  await page.getByTestId('producer').fill('TEST-UNREGISTERED-EVIDENCE')
  await page.getByTestId('meta-rights').check()
  await page.getByTestId('meta-basis').fill('项目自制测试卡')
  await page.getByTestId('meta-operator').fill('证据截图')
  await page.getByTestId('write-copy').click()
  await expect(page.getByTestId('match-summary')).toContainText('7/7')
  await page.route('**/api/v1/metadata/verify', async (r) => { await new Promise((ok) => setTimeout(ok, 2500)); await r.continue() })
  await page.getByTestId('reverify').click()
  await expect(page.getByTestId('fx-flow').first()).toHaveAttribute('data-fx-active', 'true')
  await page.waitForTimeout(900)
  await page.locator('.stepper').scrollIntoViewIfNeeded()
  await page.screenshot({ path: resolve(OUT, 'readback-flow.png') })
  await expect(page.getByTestId('match-summary')).toContainText('7/7')
})
