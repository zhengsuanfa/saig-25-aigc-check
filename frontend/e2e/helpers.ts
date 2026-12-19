import { createHash } from 'node:crypto'
import { expect, type Page, type Download, test as base } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath as __f2p } from 'node:url'
import { dirname as __dn } from 'node:path'
const HERE = __dn(__f2p(import.meta.url))

export const ROOT = resolve(HERE, '..', '..')
export const FIX = resolve(HERE, '..', 'test-results', 'fixtures')
export const fx = (n: string) => resolve(FIX, n)
export const AUTHORIZED = resolve(ROOT, 'docs', 'fixtures', 'authorized.png')
export const SESSIONS = resolve(HERE, '..', 'test-results', 'sessions.json')

/** Each test gets a fresh browser context; carry the app's own session tokens (operator / judge) across the
 *  serial steps of one run, the way a returning user keeps them in localStorage. */
async function restoreSessions(page: Page) {
  if (!existsSync(SESSIONS)) return
  const saved = readFileSync(SESSIONS, 'utf8')
  await page.addInitScript((raw) => {
    const o = JSON.parse(raw) as Record<string, string>
    for (const [k, v] of Object.entries(o)) if (!localStorage.getItem(k)) localStorage.setItem(k, v)
  }, saved)
}
async function saveSessions(page: Page) {
  if (page.isClosed() || !page.url().startsWith('http')) return
  const now = await page.evaluate(() => Object.fromEntries(Object.keys(localStorage).filter((k) => k.startsWith('yinhe.session.')).map((k) => [k, localStorage.getItem(k) || ''])))
  const old = existsSync(SESSIONS) ? JSON.parse(readFileSync(SESSIONS, 'utf8')) : {}
  mkdirSync(resolve(SESSIONS, '..'), { recursive: true })
  writeFileSync(SESSIONS, JSON.stringify({ ...old, ...now }, null, 2))
}

/** Records console errors and failed / 5xx API requests for every test (auto fixture) and fails the test on
 *  any that the test did not explicitly allow with allowProblem(/regex/). */
export const test = base.extend<{ allowProblem: (re: RegExp) => void }>({
  allowProblem: [async ({ page }, use, info) => {
    const problems: string[] = []
    const allowed: RegExp[] = []
    await restoreSessions(page)
    page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`) })
    page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`))
    // net::ERR_ABORTED = the browser cancelled an in-flight request because the test navigated away (not an app error)
    page.on('requestfailed', (r) => { if (r.url().includes('/api/') && r.failure()?.errorText !== 'net::ERR_ABORTED') problems.push(`requestfailed: ${r.method()} ${r.url()} ${r.failure()?.errorText}`) })
    page.on('response', (r) => { if (r.url().includes('/api/') && r.status() >= 500) problems.push(`http ${r.status()}: ${r.request().method()} ${r.url()}`) })
    await use((re) => { allowed.push(re) })
    await saveSessions(page).catch(() => {})
    await info.attach('browser-problems.json', { body: JSON.stringify(problems, null, 2), contentType: 'application/json' })
    const unexpected = problems.filter((p) => !allowed.some((re) => re.test(p)))
    expect(unexpected, 'unexpected browser console errors / failed API requests').toEqual([])
  }, { auto: true }],
})
export { expect }

export async function saveDownload(d: Download, name?: string) {
  const p = resolve(HERE, '..', 'test-results', 'downloads', name || d.suggestedFilename())
  await d.saveAs(p)
  return p
}

/** RFC 4180 CSV parser (handles quotes, embedded commas/newlines, BOM). */
export function parseCsv(text: string): string[][] {
  const s = text.replace(/^\uFEFF/, '')
  const rows: string[][] = []
  let row: string[] = [], cell = '', q = false
  for (let i = 0; i < s.length; i++) {
    const c = s[i]
    if (q) {
      if (c === '"') { if (s[i + 1] === '"') { cell += '"'; i++ } else q = false } else cell += c
    } else if (c === '"') q = true
    else if (c === ',') { row.push(cell); cell = '' }
    else if (c === '\n' || c === '\r') { if (c === '\r' && s[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = '' }
    else cell += c
  }
  if (cell || row.length) { row.push(cell); rows.push(row) }
  return rows.filter((r) => r.some((x) => x !== ''))
}

/** Independent reader: ExifTool in a separate Perl process, on the downloaded bytes. */
export function exiftoolRead(path: string): Record<string, any> {
  const tool = resolve(ROOT, 'backend', 'vendor', 'exiftool', 'exiftool')
  const out = execFileSync('/usr/bin/perl', [tool, '-j', '-G1', '-a', '-struct', '-charset', 'filename=utf8', path], { encoding: 'utf8' })
  return JSON.parse(out)[0]
}

export function sha256(path: string) {
  return createHash('sha256').update(readFileSync(path)).digest('hex')
}

export async function useOperator(page: Page) {
  await page.goto('/?space=product')
  await expect(page.getByTestId('user-chip')).toBeVisible()
}

export async function uploadAndCheck(page: Page, files: string[]) {
  await page.getByTestId('file-input').setInputFiles(files)
  await expect(page.getByTestId('staged')).toContainText(`已选择 ${files.length} 张`)
  await page.getByTestId('start-check').click()
}
