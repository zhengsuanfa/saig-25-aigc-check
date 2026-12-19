import { resolve } from 'node:path'
import { mkdirSync } from 'node:fs'
import { test, expect, ROOT } from '../e2e/helpers'

// Real screenshots of the running app (isolated test stack, demo space with blind-20 + authorized.png loaded).
test.describe.configure({ mode: 'serial' })
const OUT = resolve(ROOT, 'evidence')
const shot = (n: string) => resolve(OUT, n)

test('capture 01-05 + judge', async ({ page }) => {
  test.setTimeout(600_000)
  mkdirSync(OUT, { recursive: true })
  await page.setViewportSize({ width: 1586, height: 992 })
  await page.goto('/judge')
  await page.getByTestId('start-demo').click()
  await expect(page.getByTestId('demo-panel')).toContainText(/D-[0-9A-F]{6}/)
  await page.getByTestId('load-samples').click()
  await expect(page.getByTestId('blind-panel')).toContainText('检测进度 20/20', { timeout: 300_000 })

  // 01 batch check
  await page.goto('/?space=demo')
  await expect(page.getByTestId('done-note')).toContainText('20/20')
  await page.waitForLoadState('networkidle')
  await page.screenshot({ path: shot('01-batch-check.png') })

  // 02 locate: first detected work, review it
  const detected = page.locator('[data-testid=work-row]').filter({ has: page.locator('[data-status=detected]') }).nth(1)
  await detected.getByRole('link', { name: /定位标识/ }).click()
  await expect(page.getByTestId('bbox').first()).toBeVisible()
  await page.getByPlaceholder('填写姓名').fill('演示评委')
  await page.waitForLoadState('networkidle')
  await page.screenshot({ path: shot('02-locate-label.png') })

  // 03 authorised label preview on 02.png (same bytes as authorized.png)
  await page.goto('/?space=demo')
  const auth = page.locator('[data-testid=work-row][data-name="02.png"]')
  await auth.getByRole('link', { name: /补标预览/ }).click()
  await expect(page.getByTestId('label-preview')).toBeVisible()
  await page.getByTestId('tab-copy').click().catch(() => {})
  await page.getByTestId('rights').check()
  await page.getByTestId('basis').fill('项目自制测试卡；source-record.json：仅供本项目测试在副本中增加标识')
  await page.getByTestId('operator').fill('演示评委')
  await page.waitForTimeout(800)
  await page.screenshot({ path: shot('03-authorized-label.png') })
  await page.getByTestId('save-copy').click()
  await expect(page).toHaveURL(/readback\?source=/)

  // 04 implicit label write + independent readback
  await page.getByTestId('producer').fill('TEST-UNREGISTERED-DEMO')
  await page.getByTestId('meta-rights').check()
  await page.getByTestId('meta-basis').fill('项目自制测试卡')
  await page.getByTestId('meta-operator').fill('演示评委')
  await page.getByTestId('write-copy').click()
  await expect(page.getByTestId('match-summary')).toContainText('7/7')
  await page.waitForTimeout(500)
  await page.screenshot({ path: shot('04-implicit-readback.png') })

  // 05 archive + export overlay
  await page.goto('/archive?space=demo')
  await page.getByTestId('archive-item').filter({ hasText: '02.png' }).click()
  await expect(page.getByTestId('s-cat')).toBeEnabled() // form unlocks once the selected work's record has loaded
  await page.getByTestId('s-cat').selectOption('授权素材')
  await page.getByTestId('s-method').selectOption('人工创作')
  await page.getByTestId('s-registrant').fill('SAIG-25 QA')
  await page.getByTestId('s-license').fill('仅供本项目测试在副本中增加标识和读写元数据')
  await page.getByTestId('save-source').click()
  await expect(page.getByTestId('toast').last()).toContainText('已保存')
  await page.getByTestId('open-export').click()
  await expect(page.getByTestId('export-dialog')).toContainText('已生成')
  await page.waitForTimeout(400)
  await page.screenshot({ path: shot('05-archive-export.png') })

  // supplementary: judge page after seal + score
  await page.goto('/judge')
  await page.getByTestId('seal').click()
  await page.getByTestId('score').click()
  await expect(page.getByTestId('score-machine')).toBeVisible()
  await page.getByTestId('blind-panel').scrollIntoViewIfNeeded()
  await page.screenshot({ path: shot('judge-blind-score.png') })
})
