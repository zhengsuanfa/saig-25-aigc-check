import { test, expect, useOperator, uploadAndCheck, AUTHORIZED } from './helpers'

// E2E-S01..S02: the optional SAIG model as the test stack really is (no key: honestly "未配置", nothing sent),
// and the consent gate in the UI. The test stack never loads SAIG credentials (scripts/test-stack.sh), so no
// paid call can happen here; S02 fakes only the *status* answer in the browser to reach the dialog and then
// proves that cancelling or leaving a box unticked sends nothing.
test.describe.configure({ mode: 'serial' })

test('S01 SAIG not configured: judge status and locate panels say so, buttons disabled, local flow unaffected', async ({ page }) => {
  await page.goto('/judge')
  await expect(page.getByTestId('llm-row')).toContainText('未配置')
  const status = await page.request.get('/api/v1/llm/status')
  const body = await status.json()
  expect(body.state).toBe('not_configured')
  expect(JSON.stringify(body)).not.toMatch(/apiKey|Bearer/)

  await useOperator(page)
  await uploadAndCheck(page, [AUTHORIZED])
  const row = page.locator('[data-testid=work-row][data-name="authorized.png"]').first()
  await expect(row.locator('[data-status]')).not.toHaveAttribute('data-status', /queued|processing/, { timeout: 120_000 })
  const href = await row.getByRole('link').last().getAttribute('href')   // the row action points at /works/<id>/...
  await page.goto(href!.replace(/\/(label|locate|readback)$/, '/locate'))
  const panel = page.getByTestId('second-opinion-panel')
  await expect(panel).toContainText('SAIG 未配置')
  await expect(panel.getByTestId('so-enable')).toBeDisabled()
  await expect(page.getByTestId('send-to-saig')).toHaveCount(0)
  const assist = page.getByTestId('assist-review_note')
  await expect(assist.getByTestId('llm-state')).toHaveAttribute('data-state', 'not_configured')
  await expect(assist.getByTestId('assist-review_note-run')).toBeDisabled()
  // the local result and review buttons are still there and usable
  await expect(page.getByTestId('confirm-absent')).toBeEnabled()
})

test('S02 consent gate: nothing is sent until both boxes are ticked; cancel sends nothing', async ({ page, allowProblem }) => {
  allowProblem(/http 503: POST .*\/api\/v1\/llm\/ping/)              // the faked "not configured" answer below
  allowProblem(/Failed to load resource: .* status of 503/)
  let pings = 0
  await page.route('**/api/v1/llm/status**', (r) => r.fulfill({ json: { state: 'available', label: '真实可用', keyConfigured: true, host: 'saig.invalid', textModel: 'm', visionModel: 'm', probe: null, lastCall: null } }))
  await page.route('**/api/v1/llm/ping', (r) => { pings += 1; return r.fulfill({ status: 503, json: { error: { code: 'LLM_NOT_CONFIGURED', message: 'test stack has no SAIG', requestId: 'e2e' } } }) })
  await page.goto('/judge')
  await page.getByTestId('start-demo').click()
  const card = page.getByTestId('saig-judge-card')
  await expect(card.getByTestId('llm-state')).toHaveAttribute('data-state', 'available')
  await card.getByTestId('saig-ping').click()
  const dlg = page.getByTestId('consent-dialog')
  await expect(dlg).toContainText('saig.invalid')
  await expect(dlg).toContainText('按调用计费')
  await expect(dlg.getByTestId('consent-confirm')).toBeDisabled()
  await dlg.getByTestId('consent-upload').check()
  await expect(dlg.getByTestId('consent-confirm')).toBeDisabled()
  await page.keyboard.press('Escape')
  await expect(dlg).toHaveCount(0)
  expect(pings).toBe(0)
  // ticking both and confirming sends exactly one request; the (faked) failure is shown, not hidden
  await card.getByTestId('saig-ping').click()
  await dlg.getByTestId('consent-upload').check()
  await dlg.getByTestId('consent-cost').check()
  await dlg.getByTestId('consent-confirm').click()
  await expect(card.getByTestId('saig-error')).toContainText('LLM_NOT_CONFIGURED')
  expect(pings).toBe(1)
})
