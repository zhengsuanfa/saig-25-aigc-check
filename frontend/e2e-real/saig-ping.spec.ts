import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', 'evidence', 'saig')

// Browser → our backend (/api/v1/llm/ping) → SAIG. One paid call, after the same explicit consent a user gives.
test('real SAIG ping from the judge page answers "SAIG OK"', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto('/judge')
  await page.evaluate(async () => {
    const r = await fetch('/api/v1/sessions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role: 'judge', name: 'saig-real-e2e' }) })
    localStorage.setItem('yinhe.session.judge', JSON.stringify(await r.json()))
  })
  await page.reload()
  const card = page.getByTestId('saig-judge-card')
  await expect(card.getByTestId('llm-state')).toHaveAttribute('data-state', /available|configured/)
  await card.getByTestId('saig-ping').click()
  const dlg = page.getByTestId('consent-dialog')
  await expect(dlg).toContainText('llm.markyin.com')
  await expect(dlg.getByTestId('consent-confirm')).toBeDisabled()
  await dlg.getByTestId('consent-upload').check()
  await dlg.getByTestId('consent-cost').check()
  const [resp] = await Promise.all([page.waitForResponse((r) => r.url().endsWith('/api/v1/llm/ping')), dlg.getByTestId('consent-confirm').click()])
  const body = await resp.json()
  expect(resp.status()).toBe(200)
  expect(body.reply.trim()).toBe('SAIG OK')
  await expect(card.getByTestId('saig-ping-result')).toHaveAttribute('data-ok', 'true')
  await expect(card.getByTestId('llm-state')).toHaveAttribute('data-state', 'available')
  mkdirSync(OUT, { recursive: true })
  await card.screenshot({ path: resolve(OUT, 'ping-e2e.png') })
  writeFileSync(resolve(OUT, 'ping-e2e.json'), JSON.stringify({ at: new Date().toISOString(), paidCalls: body.attempts, response: body, consoleErrors: errors }, null, 1))
  const html = await page.content()
  expect(html).not.toMatch(/sk-[A-Za-z0-9]{12,}|Bearer\s+sk-/)   // no key in the page
  expect(errors).toEqual([])
})
