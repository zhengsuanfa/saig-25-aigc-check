import { test, expect, useOperator } from './helpers'

// E2E-E01..E04 error states from the real network layer; E2E-R01 responsive widths.

test('E01 network failure on the works list shows an error with retry, retry recovers', async ({ page, allowProblem }) => {
  allowProblem(/requestfailed: GET .*\/api\/v1\/works|ERR_FAILED|net::ERR|Failed to load resource/)
  await useOperator(page)
  let fail = true
  await page.route('**/api/v1/works?**', (r) => (fail ? r.abort('failed') : r.continue()))
  await page.route('**/api/v1/works', (r) => (fail ? r.abort('failed') : r.continue()))
  await page.reload()
  const alert = page.getByRole('alert').filter({ hasText: '读取作品失败' })
  await expect(alert).toBeVisible()
  fail = false
  await alert.getByRole('button', { name: '重试' }).click()
  await expect(alert).toBeHidden()
  await expect(page.getByTestId('works-table').or(page.getByTestId('empty-state'))).toBeVisible()
})

test('E02 expired / invalid session is detected and a new one is issued (no silent demo data)', async ({ page, allowProblem }) => {
  allowProblem(/status of 401|http 401|Failed to load resource/)
  await useOperator(page)
  await page.evaluate(() => {
    const s = JSON.parse(localStorage.getItem('yinhe.session.operator') || '{}')
    s.token = 'invalid-token-for-test'
    localStorage.setItem('yinhe.session.operator', JSON.stringify(s))
  })
  await page.reload()
  await expect(page.getByTestId('user-chip')).toBeVisible()
  const token = await page.evaluate(() => JSON.parse(localStorage.getItem('yinhe.session.operator') || '{}').token)
  expect(token).not.toBe('invalid-token-for-test')
})

test('E03 unknown work id shows not-found, not someone else\'s data', async ({ page, allowProblem }) => {
  allowProblem(/status of 404|Failed to load resource/)
  await useOperator(page)
  await page.goto('/works/wk_doesnotexist0000/locate')
  await expect(page.getByRole('alert')).toContainText(/不存在|NOT_FOUND|无权/)
})

test('E04 API timeout surfaces as a timeout message', async ({ page, allowProblem }) => {
  allowProblem(/.*/) // the aborted request is the point of this test
  await useOperator(page)
  await page.route('**/api/v1/sources/options', async (r) => { await new Promise((res) => setTimeout(res, 35_000)); await r.continue().catch(() => {}) })
  await page.goto('/archive')
  await expect(page.getByText(/超时|TIMEOUT/).first()).toBeVisible({ timeout: 45_000 })
})

for (const [w, h] of [[1440, 900], [1280, 800], [390, 844], [375, 812], [320, 640]] as const) {
  test(`R01 ${w}px: no horizontal overflow, navigation and primary actions reachable`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/?space=product')
    const wid = await page.evaluate(async () => {
      const s = JSON.parse(localStorage.getItem('yinhe.session.operator') || '{}')
      const r = await fetch('/api/v1/works', { headers: { Authorization: `Bearer ${s.token}` } })
      return (await r.json()).items?.[0]?.id as string | undefined
    })
    const detail = wid ? [`/works/${wid}/locate`, `/works/${wid}/label`, `/works/${wid}/readback`] : []
    for (const path of ['/?space=product', '/archive', '/help', '/judge', '/judge/report', ...detail]) {
      await page.goto(path)
      await page.waitForLoadState('networkidle')
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(over, `${path} overflows by ${over}px at ${w}px`).toBeLessThanOrEqual(1)
    }
    await page.goto('/?space=product')
    const start = page.getByTestId('start-check')
    await expect(start).toBeVisible()
    const box = await start.boundingBox()
    expect(box!.height).toBeGreaterThanOrEqual(40)
    await page.keyboard.press('Tab')
    const focused = await page.evaluate(() => document.activeElement?.tagName)
    expect(['A', 'BUTTON', 'INPUT', 'SELECT']).toContain(focused)
  })
}
