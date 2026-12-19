import { readFileSync, writeFileSync } from 'node:fs'
import { basename } from 'node:path'
import { test, expect, AUTHORIZED, fx, saveDownload, parseCsv, exiftoolRead, sha256, useOperator, uploadAndCheck } from './helpers'

// E2E-P01..P12: the whole product chain with real clicks, uploads and downloads.
// Inputs: docs/fixtures/authorized.png (authorised test card), generated broken/non-image files,
// and the labelled copy this run produces (closed loop; blind-20 images are not used here).
test.describe.configure({ mode: 'serial' })

const AUTH_SHA = '8e87a118'
let copyPath = ''

test('P01-P04 upload validation, dedupe, detection, server-side refusals', async ({ page, allowProblem }) => {
  allowProblem(/http 4\d\d|status of 4\d\d|Failed to load resource/) // the deliberate refusals below
  await useOperator(page)
  const before = sha256(AUTHORIZED)

  await uploadAndCheck(page, [AUTHORIZED, fx('broken.png'), fx('not-an-image.png')])
  const prog = page.getByTestId('batch-progress')
  await expect(prog.getByRole('alert').filter({ hasText: 'broken.png' })).toContainText('DECODE_FAILED')
  await expect(prog.getByRole('alert').filter({ hasText: 'not-an-image.png' })).toContainText('UNSUPPORTED_TYPE')
  const row = page.locator('[data-testid=work-row][data-name="authorized.png"]')
  await expect(row.locator('[data-status]')).toHaveAttribute('data-status', 'not_detected', { timeout: 120_000 })
  await expect(row.locator('[data-implicit]')).toHaveAttribute('data-implicit', 'no')

  // same bytes again -> deduplicated by SHA-256, no second work
  await uploadAndCheck(page, [AUTHORIZED])
  await expect(prog).toContainText('重复 1')
  await expect(page.locator('[data-testid=work-row][data-name="authorized.png"]')).toHaveCount(1)

  // server-side guards, called with this browser session's own token
  const res = await page.evaluate(async () => {
    const s = JSON.parse(localStorage.getItem('yinhe.session.operator') || '{}')
    const h = { Authorization: `Bearer ${s.token}`, 'Content-Type': 'application/json' }
    const works = await (await fetch('/api/v1/works', { headers: h })).json()
    const w = works.items.find((x: any) => x.originalName === 'authorized.png')
    const noRights = await fetch('/api/v1/authorized-copies', { method: 'POST', headers: h, body: JSON.stringify({ workId: w.id, rightsConfirmed: false, authorizationBasis: 'x', operator: 'e2e' }) })
    const inPlace = await fetch(`/api/v1/works/${w.id}/file`, { method: 'PUT', headers: h, body: '{}' })
    const anon = await fetch('/api/v1/metadata/write-copy', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
    const spec = await (await fetch('/api/v1/openapi.json')).json()
    return {
      noRights: [noRights.status, (await noRights.json()).error.code],
      inPlace: [inPlace.status, (await inPlace.json()).error.code],
      anon: [anon.status, (await anon.json()).error.code],
      removalPaths: Object.keys(spec.paths).filter((p) => /remov|strip|erase|delete-label|unlabel|clean/i.test(p)),
    }
  })
  expect(res.noRights).toEqual([403, 'RIGHTS_NOT_CONFIRMED'])
  expect(res.inPlace).toEqual([403, 'IN_PLACE_FORBIDDEN'])
  expect(res.anon).toEqual([401, 'UNAUTHENTICATED'])
  expect(res.removalPaths).toEqual([])
  expect(sha256(AUTHORIZED)).toBe(before)
})

test('P05-P07 authorised visible label on a new copy, then implicit label + independent readback', async ({ page, allowProblem }) => {
  allowProblem(/status of 409|Failed to load resource/) // the deliberate second write below
  await useOperator(page)
  const row = page.locator('[data-testid=work-row][data-name="authorized.png"]')
  await row.getByRole('link', { name: /补标预览/ }).click()
  await expect(page).toHaveURL(/\/label$/)
  await expect(page.getByTestId('label-preview')).toBeVisible()
  await expect(page.getByTestId('geometry')).toContainText('5%')

  // UI refuses without the rights checkbox
  await page.getByTestId('save-copy').click()
  await expect(page.getByTestId('toast').last()).toContainText('补标授权')

  await page.getByTestId('rights').check()
  await page.getByTestId('basis').fill('项目自制测试卡；source-record.json 授权仅限测试副本')
  await page.getByTestId('operator').fill('E2E 测试')
  await page.getByTestId('save-copy').click()
  await expect(page).toHaveURL(/\/readback\?source=art_/)

  await page.getByTestId('producer').fill('TEST-UNREGISTERED-E2E')
  // before writing, the form says the propagation elements will be the producer's (GB 45438-2025 Annex E note 1)
  await expect(page.getByTestId('propagation-note')).toContainText('将同时写为传播方')
  await expect(page.getByTestId('propagation-note')).toContainText('ContentPropagator = TEST-UNREGISTERED-E2E')
  await page.getByTestId('meta-rights').check()
  await page.getByTestId('meta-basis').fill('项目自制测试卡')
  await page.getByTestId('meta-operator').fill('E2E 测试')
  await page.getByTestId('write-copy').click()
  await expect(page).toHaveURL(/artifact=art_/)
  await expect(page.getByTestId('match-summary')).toContainText('7/7')
  await expect(page.getByTestId('readback-row')).toHaveCount(7)
  // M05: the readback flow effect sits on the two step lines only, is inert, and adds nothing to the table
  await expect(page.getByTestId('fx-flow')).toHaveCount(2)
  for (const l of await page.getByTestId('fx-flow').all()) { await expect(l).toHaveCSS('pointer-events', 'none'); await expect(l).toHaveAttribute('aria-hidden', 'true') }
  expect(await page.getByTestId('readback-table').locator('.fx-layer').count()).toBe(0)
  await expect(page.getByTestId('readback-row').filter({ hasText: 'ContentPropagator' }).getByTestId('filled-note')).toContainText('取自 ContentProducer')
  await expect(page.getByTestId('readback-row').filter({ hasText: 'PropagateID' }).getByTestId('filled-note')).toContainText('取自 ProduceID')
  await expect(page.getByTestId('filled-note')).toHaveCount(2)
  await expect(page.getByTestId('original-unchanged')).toBeVisible()

  const dl = page.waitForEvent('download')
  await page.getByTestId('download-copy').click()
  copyPath = await saveDownload(await dl)
  expect(basename(copyPath)).toMatch(/\.png$/)

  // independent re-read of the downloaded bytes in a separate ExifTool process
  const tags = exiftoolRead(copyPath)
  const raw = tags['XMP-TC260:Aigc'] ?? tags['XMP-TC260:AIGC']
  expect(raw, `TC260 XMP property present; tags: ${Object.keys(tags).filter((k) => k.startsWith('XMP')).join(',')}`).toBeTruthy()
  const v = typeof raw === 'string' ? JSON.parse(raw) : raw
  expect(v.Label).toBe('1')
  expect(v.ContentProducer).toBe('TEST-UNREGISTERED-E2E')
  expect(v.ContentPropagator).toBe('TEST-UNREGISTERED-E2E')
  expect(v.ProduceID).toBeTruthy()
  expect(v.PropagateID).toBe(v.ProduceID)
  expect(sha256(copyPath).startsWith(AUTH_SHA)).toBe(false)
  expect(sha256(AUTHORIZED).startsWith(AUTH_SHA)).toBe(true)

  // writing again onto the copy that already carries the implicit label is refused (one label only, never overwritten)
  await page.goto(page.url().replace(/\?.*$/, ''))
  const labelled = page.locator('#m-src option', { hasText: '已含隐式标识' })
  await expect(labelled).toHaveCount(1)
  await page.locator('#m-src').selectOption({ label: (await labelled.innerText()).trim() })
  await page.getByTestId('producer').fill('TEST-UNREGISTERED-E2E')
  await page.getByTestId('meta-rights').check()
  await page.getByTestId('meta-basis').fill('二次写入测试')
  await page.getByTestId('meta-operator').fill('E2E 测试')
  await page.getByTestId('write-copy').click()
  await expect(page.getByTestId('toast').last()).toContainText('隐式标识')
  await expect(page).not.toHaveURL(/artifact=/)
})

test('P08-P10 the labelled copy is detected from pixels, located, reviewed, and cannot be labelled again', async ({ page }) => {
  expect(copyPath).not.toBe('')
  await useOperator(page)
  await uploadAndCheck(page, [copyPath])
  const name = basename(copyPath)
  const row = page.locator(`[data-testid=work-row][data-name="${name}"]`)
  await expect(row.locator('[data-status]')).toHaveAttribute('data-status', 'detected', { timeout: 120_000 })
  await expect(row).toContainText('右下')
  await expect(row.locator('[data-implicit]')).toHaveAttribute('data-implicit', 'yes')

  await row.getByRole('link', { name: /定位标识/ }).click()
  await expect(page.getByTestId('bbox').first()).toBeVisible()
  await expect(page.getByTestId('ocr-text')).toContainText('AI')
  await expect(page.getByTestId('location')).toContainText('右下')
  const labelUrl = page.url().replace(/\/locate.*$/, '/label')
  await page.getByPlaceholder('填写姓名').fill('E2E 复核')
  await page.getByTestId('confirm-present').click()
  await expect(page.getByTestId('toast').last()).toContainText('已确认：有显式标识')
  await page.goto('/')
  const reviewed = page.locator(`[data-testid=work-row][data-name="${name}"]`)
  await expect(reviewed).toContainText('已复核')
  await expect(reviewed.locator('[data-status]')).toHaveAttribute('data-status', 'confirmed_present')

  // existing label -> conflict, no "label again"
  await page.goto(labelUrl)
  await expect(page.getByTestId('conflict')).toBeVisible()
  await expect(page.getByTestId('save-copy')).toBeDisabled()
})

test('P11-P12 source register with evidence, CSV export download, safe cells, re-import check', async ({ page }) => {
  await useOperator(page)
  await page.getByRole('link', { name: '作品档案' }).click()
  await page.getByTestId('archive-item').filter({ hasText: 'authorized.png' }).click()
  await expect(page.getByTestId('s-cat')).toBeEnabled() // form unlocks once the selected work's record has loaded
  await page.getByTestId('s-cat').selectOption('授权素材')
  await page.getByTestId('s-method').selectOption('人工创作')
  await page.getByTestId('s-registrant').fill('SAIG-25 QA')
  await page.getByTestId('s-license').fill('仅供本项目测试在副本中增加标识和读写元数据')
  await page.locator('#s-contact').fill('13812345678')
  await page.locator('#s-note').fill('=HYPERLINK("http://example.invalid","x")')
  const linked = page.locator('#s-art option').nth(1)
  if (await linked.count()) await page.locator('#s-art').selectOption({ index: 1 })
  await page.getByTestId('save-source').click()
  await expect(page.getByTestId('toast').last()).toContainText('已保存')

  await page.getByTestId('evidence-input').setInputFiles(fx('evidence.pdf'))
  await expect(page.getByTestId('toast').last()).toContainText('evidence.pdf')

  await page.getByTestId('open-export').click()
  const dlg = page.getByTestId('export-dialog')
  await expect(dlg).toContainText('已生成')
  const dl = page.waitForEvent('download')
  await dlg.getByTestId('download-csv').click()
  const csvPath = await saveDownload(await dl)
  const text = readFileSync(csvPath, 'utf8')
  expect(text.charCodeAt(0)).toBe(0xfeff)
  const rows = parseCsv(text)
  const head = rows[0]
  const col = (n: string) => head.indexOf(n)
  expect(head).toEqual(expect.arrayContaining(['作品编号', '作品SHA256', '来源类别', '登记人', '联系方式（脱敏）', '备注', '关联副本']))
  const r = rows.find((x) => x[col('原文件名')] === 'authorized.png')!
  expect(r[col('作品SHA256')].startsWith(AUTH_SHA)).toBe(true)
  expect(r[col('登记人')]).toBe('SAIG-25 QA')
  expect(r[col('联系方式（脱敏）')]).not.toContain('13812345678')
  expect(r[col('备注')].startsWith("'=")).toBe(true)
  expect(r[col('凭据附件（文件名:SHA256）')]).toContain('evidence.pdf')
  expect(text).not.toContain('13812345678')

  // re-import: every row maps back to a work by hash
  await dlg.getByTestId('import-input').setInputFiles(csvPath)
  await expect(dlg.getByTestId('import-result')).toContainText(`读回 ${rows.length - 1} 行，哈希对应 ${rows.length - 1} 行`)

  // a damaged copy (registrant blanked) is located by row and column
  const broken = rows.map((x, i) => (i > 0 && x[col('原文件名')] === 'authorized.png' ? x.map((c, j) => (j === col('登记人') ? '' : c)) : x))
  const bp = csvPath.replace(/\.csv$/, '-broken.csv')
  writeFileSync(bp, '\uFEFF' + broken.map((x) => x.map((c) => `"${c.replace(/"/g, '""')}"`).join(',')).join('\r\n'))
  await dlg.getByTestId('import-input').setInputFiles(bp)
  await expect(dlg.getByTestId('import-result')).toContainText('登记人')
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
})
