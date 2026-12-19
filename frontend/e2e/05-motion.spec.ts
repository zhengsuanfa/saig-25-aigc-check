import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { test, expect, useOperator, uploadAndCheck, ROOT, FIX } from './helpers'
import type { Page } from '@playwright/test'

// E2E-M01..M04 (+M05 in P05-P07): decorative three.js layer. It must be lazy, never intercept clicks or focus, fall back to a static
// look without WebGL or with reduced motion (without even downloading three.js), pause when hidden, and dispose.
test.describe.configure({ mode: 'serial' })

const IMG = resolve(FIX, 'motion-label.png')
let locateUrl = ''

function makeImage() {
  // project-made test image (not a blind sample): "AI生成" bottom-right, drawn by the backend test kit
  if (existsSync(IMG)) return
  execFileSync(resolve(ROOT, 'backend/.venv/bin/python'), ['-c', `
import sys; sys.path.insert(0, 'tests')
from testkit import labelled_png
open(sys.argv[1], 'wb').write(labelled_png(seed=7100, text="AI生成", corner="右下"))
`, IMG], { cwd: resolve(ROOT, 'backend') })
}

async function fxStates(page: Page) {
  return page.$$eval('[data-fx-state]', (els) => els.map((e) => (e as HTMLElement).dataset.fxState))
}

test('M01 WebGL path on the locate page: lazy chunk, layer never blocks clicks or focus, disposed on leave', async ({ page }) => {
  makeImage()
  const chunks: string[] = []
  page.on('request', (r) => { if (/fx-three|three\.module|node_modules\/\.vite\/deps\/three/.test(r.url())) chunks.push(r.url()) })
  await useOperator(page)
  await uploadAndCheck(page, [IMG])
  const row = page.locator('[data-testid=work-row][data-name="motion-label.png"]').first()
  await expect(row.locator('[data-status]')).toHaveAttribute('data-status', 'detected', { timeout: 120_000 })
  expect(chunks, 'three.js must not load on the list page').toEqual([])
  await row.getByRole('link', { name: /定位标识/ }).click()
  locateUrl = page.url()
  const layer = page.getByTestId('fx-scan').first()
  const webgl = await page.evaluate(() => { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')) })
  await expect(layer).toHaveAttribute('data-fx-state', webgl ? /webgl|idle|paused/ : 'static')
  if (webgl) expect(chunks.length).toBeGreaterThan(0)
  await expect(layer).toHaveCSS('pointer-events', 'none')
  await expect(layer).toHaveAttribute('aria-hidden', 'true')
  // the recognition box under the effect is what a click hits, and it is reachable by keyboard
  const box = page.getByTestId('bbox').first()
  const hit = await box.evaluate((el) => { const r = el.getBoundingClientRect(); return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === el })
  expect(hit).toBe(true)
  await box.click()
  await expect(page.getByTestId('location')).toContainText('右下')
  await box.focus()
  await expect(box).toBeFocused()
  expect(await page.locator('.fx-layer canvas[tabindex], .fx-layer [tabindex]').count()).toBe(0)
  // leaving the page removes every effect canvas (renderer disposed, context released)
  await page.getByRole('link', { name: /返回列表/ }).click()
  await expect(page.locator('.fx-layer')).toHaveCount(0)
  expect(await page.locator('canvas').count()).toBe(0)
})

test('M02 prefers-reduced-motion: static look, three.js never downloaded', async ({ page }) => {
  const chunks: string[] = []
  page.on('request', (r) => { if (/fx-three|three\.module|\/deps\/three/.test(r.url())) chunks.push(r.url()) })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(locateUrl)
  await expect(page.getByTestId('bbox').first()).toBeVisible()
  await expect.poll(() => fxStates(page)).toEqual(['reduced', 'reduced'])
  expect(await page.locator('.fx-layer canvas').count()).toBe(0)
  expect(chunks).toEqual([])
})

test('M03 no WebGL: static fallback, no three.js download, page fully usable', async ({ page }) => {
  const chunks: string[] = []
  page.on('request', (r) => { if (/fx-three|three\.module|\/deps\/three/.test(r.url())) chunks.push(r.url()) })
  await page.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext
    // @ts-expect-error test override: report WebGL as unavailable, keep 2D (used by the 400% zoom)
    HTMLCanvasElement.prototype.getContext = function (type: string, ...rest: unknown[]) { return /webgl/.test(type) ? null : orig.call(this, type as '2d', ...(rest as [])) }
  })
  await page.goto(locateUrl)
  await expect(page.getByTestId('bbox').first()).toBeVisible()
  await expect.poll(() => fxStates(page)).toEqual(['static', 'static'])
  expect(chunks).toEqual([])
  await page.getByTestId('bbox').first().click()
  await expect(page.getByTestId('location')).toContainText('右下')
})

test('M04 hidden tab pauses rendering, visible again resumes', async ({ page }) => {
  await page.goto(locateUrl)
  const webgl = await page.evaluate(() => { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')) })
  test.skip(!webgl, 'this browser has no WebGL: the static path is covered by M03')
  const layer = page.getByTestId('fx-scan').first()
  await expect(layer).toHaveAttribute('data-fx-state', /webgl|idle/)
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')) })
  await expect(layer).toHaveAttribute('data-fx-state', 'paused')
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); document.dispatchEvent(new Event('visibilitychange')) })
  await expect(layer).toHaveAttribute('data-fx-state', /webgl|idle/)
})

// M05 (readback flow layers are inert and stay out of the table) runs inside 01-product-flow P05-P07, where a real copy exists.
