import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { test, expect, ROOT, saveDownload, parseCsv, sha256 } from './helpers'
import { fileURLToPath as __f2p } from 'node:url'
import { dirname as __dn } from 'node:path'
const HERE = __dn(__f2p(import.meta.url))

// E2E-J01..J08: the /judge page as a teacher uses it. The blind-20 pack is used ONLY here, through the
// real import -> detect -> seal -> score path; the answer key is opened by the isolated scorer after sealing.
test.describe.configure({ mode: 'serial' })

test('J01-J02 public overview, live status, fixtures download with real bytes', async ({ page }) => {
  await page.goto('/judge')
  await expect(page.getByRole('heading', { name: /#25 AIGC 作品标识和版权自查工具/ })).toBeVisible()
  for (const t of ['业务痛点', '需回答的问题', '评分表', '红线', '开发完成范围']) await expect(page.getByText(t, { exact: false }).first()).toBeVisible()
  await expect(page.getByRole('button', { name: '进入产品' }).or(page.getByRole('link', { name: '进入产品' })).first()).toBeVisible()
  await expect(page.getByTestId('status-panel')).toContainText('SQLite')
  await expect(page.getByTestId('status-panel')).toContainText('ExifTool')

  const dl = page.waitForEvent('download')
  await page.getByTestId('fixture-blind-20.zip').click()
  const p = await saveDownload(await dl, 'blind-20.zip')
  expect(sha256(p)).toBe(sha256(resolve(ROOT, 'docs/fixtures/blind-20.zip')))
  await expect(page.locator('tr', { hasText: 'answer-key.csv' }).getByRole('button')).toBeDisabled()
})

test('J03-J05 demo space: load blind-20, seal, isolated scoring, answer key only after seal', async ({ page }) => {
  await page.goto('/judge')
  await page.getByTestId('start-demo').click()
  const panel = page.getByTestId('demo-panel')
  await expect(panel).toContainText(/演示空间 D-[0-9A-F]{6}/)
  await page.getByTestId('load-samples').click()
  const blind = page.getByTestId('blind-panel')
  await expect(blind).toContainText('检测进度 20/20', { timeout: 240_000 })
  await page.getByTestId('seal').click()
  await expect(page.getByTestId('seal')).toContainText('已封存')
  await page.getByTestId('score').click()
  const machine = page.getByTestId('score-machine')
  await expect(machine).toBeVisible()
  const mtext = await machine.innerText()
  const m = mtext.match(/(\d+)\/(\d+)/)!
  const correct = Number(m[1]), denom = Number(m[2])
  expect(denom).toBe(20) // failed / pending stay in the denominator
  const human = await page.getByTestId('score-human').innerText()
  mkdirSync(resolve(HERE, '..', 'test-results'), { recursive: true })
  writeFileSync(resolve(HERE, '..', 'test-results', 'blind-score-e2e.json'), JSON.stringify({ machine: mtext, human, correct, denom, at: new Date().toISOString() }, null, 2))
  // Brief acceptance line (>=18/20). The measured number is recorded above, never asserted as a forecast.
  expect(correct, `machine blind score ${correct}/${denom}`).toBeGreaterThanOrEqual(18)

  const dl = page.waitForEvent('download')
  await page.locator('tr', { hasText: 'answer-key.csv' }).getByRole('button', { name: /下载/ }).click()
  const ak = readFileSync(await saveDownload(await dl, 'answer-key.csv'), 'utf8')
  expect(parseCsv(ak)[0]).toEqual(['id', 'visible', 'expectedLocation', 'sha256'])
})

test('J06 deep link opens the product inside the demo space', async ({ page }) => {
  await page.goto('/judge')
  await page.getByTestId('script-1').click()
  await expect(page.getByTestId('demo-banner')).toBeVisible()
  await expect(page.getByTestId('work-row')).toHaveCount(20, { timeout: 30_000 })
  await expect(page.getByTestId('done-note')).toContainText('20/20')
})

test('J06b script links 3/4 open the authorised sample even when blind-20 holds the same bytes (SHA-256 dedup)', async ({ page }) => {
  await page.goto('/judge')
  // blind-20 carries authorized.png's exact bytes under another name, so the demo load dedups it into that work;
  // the link must follow the upload, not the work's first file name.
  await expect(page.getByTestId('script-3')).toContainText('补标 authorized.png')
  await page.getByTestId('script-3').click()
  await expect(page).toHaveURL(/\/works\/wk_[^/]+\/label\?space=demo/)
  await expect(page.getByTestId('label-preview')).toBeVisible()
  await page.goto('/judge')
  await page.getByTestId('script-4').click()
  await expect(page).toHaveURL(/\/works\/wk_[^/]+\/readback\?space=demo/)
  await expect(page.getByTestId('write-copy')).toBeVisible()
})

test('J07 case runner: 25-21..25-23 execute for real, verdicts and evidence; JSON report download', async ({ page }) => {
  test.setTimeout(300_000)
  await page.goto('/judge')
  for (const id of ['25-21', '25-22', '25-23']) {
    const row = page.locator(`[data-testid=case-row][data-case="${id}"]`)
    await row.getByTestId(`run-${id}`).click()
    await expect(row.locator('.verdict-pass, .verdict-fail, .verdict-blocked, .verdict-needs_review').first()).toBeVisible({ timeout: 120_000 })
    await expect(row, `case ${id}`).toContainText('通过')
    await expect(row).toContainText('真实本地执行')
  }
  const row01 = page.locator('[data-testid=case-row][data-case="25-01"]')
  await row01.getByTestId('run-25-01').click()
  await expect(row01.locator('[class*=verdict-]').first()).toBeVisible({ timeout: 120_000 })

  const dl = page.waitForEvent('download')
  await page.getByTestId('export-json').click()
  const rep = JSON.parse(readFileSync(await saveDownload(await dl, 'judge-report-25.json'), 'utf8'))
  expect(rep.caseNo).toContain('25')
  expect(rep.cases).toHaveLength(23)
  expect(rep.headerNote).toMatch(/示例分|不是老师打分/)
  for (const id of ['25-21', '25-22', '25-23']) expect(rep.cases.find((c: any) => c.id === id).latestRun.verdict).toBe('pass')
  const dlc = page.waitForEvent('download')
  await page.getByTestId('export-csv').click()
  const csv = parseCsv(readFileSync(await saveDownload(await dlc, 'judge-report-25.csv'), 'utf8'))
  expect(csv.length).toBeGreaterThanOrEqual(24)

  await page.goto('/judge/report')
  await expect(page.getByTestId('printable-report')).toContainText('25-23')
})

test('J08 reset only this demo space, with typed confirmation', async ({ page }) => {
  await page.goto('/judge')
  const panel = page.getByTestId('demo-panel')
  const code = (await panel.innerText()).match(/D-[0-9A-F]{6}/)![0]
  await page.getByTestId('reset-input').fill('RESET D-000000')
  await expect(page.getByTestId('reset-demo')).toBeDisabled()
  await page.getByTestId('reset-input').fill(`RESET ${code}`)
  await page.getByTestId('reset-demo').click()
  await expect(page.getByTestId('toast').last()).toContainText(`已重置演示空间 ${code}`)
  // product (operator) data from 01-product-flow is untouched
  await page.goto('/?space=product')
  await expect(page.locator('[data-testid=work-row][data-name="authorized.png"]')).toHaveCount(1)
})
