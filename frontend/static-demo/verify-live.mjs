// Check the deployed static demo for real in system Chrome:
//   cd frontend && node static-demo/verify-live.mjs https://<site>.netlify.app
// At 1586 and 390 px: main pages render, the static-demo banner is visible, the console has 0 errors, every request
// stays on the site's own origin (never 127.0.0.1 / localhost / the model host), and a write is refused with the
// explicit "演示版不可用" notice instead of a fake success. Screenshots go to evidence/deploy/.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SITE = (process.argv[2] || '').replace(/\/$/, '');
const LOCAL = /^http:\/\/127\.0\.0\.1:\d+$/.test(SITE); // pre-deploy dry run against `vite preview --outDir dist-demo`
if (!/^https:\/\//.test(SITE) && !LOCAL) throw new Error('usage: node static-demo/verify-live.mjs https://<site>');
const OUT = LOCAL ? path.join(HERE, 'out', 'precheck') : path.resolve(HERE, '..', '..', 'evidence', 'deploy');
fs.mkdirSync(OUT, { recursive: true });
const origin = new URL(SITE).origin;
const results = [];
const fail = [];
const check = (ok, what) => { results.push({ ok: !!ok, what }); console.log((ok ? '✓ ' : '✗ ') + what); if (!ok) fail.push(what); };

const browser = await chromium.launch({ channel: 'chrome', headless: true });
for (const width of [1586, 390]) {
  const ctx = await browser.newContext({ viewport: { width, height: width > 1000 ? 992 : 844 } });
  const page = await ctx.newPage();
  const errors = [], foreign = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('request', (r) => { const u = r.url(); if (!u.startsWith(origin) && !u.startsWith('data:') && !u.startsWith('blob:')) foreign.push(u); });
  page.on('dialog', (d) => d.accept().catch(() => {}));
  const shot = (name) => page.screenshot({ path: path.join(OUT, `${width}-${name}.png`), fullPage: false });
  const visit = async (url, name, ready) => {
    await page.goto(SITE + url, { waitUntil: 'networkidle' });
    await ready();
    check(await page.getByTestId('static-demo-banner').isVisible(), `${width}px ${name}: 静态演示横幅可见`);
    await shot(name);
  };

  await visit('/', 'batch', () => page.getByTestId('work-row').first().waitFor({ timeout: 30000 }));
  check(await page.getByTestId('work-row').count() === 20, `${width}px 批量检查：20 张预置作品`);
  const locateHref = await page.getByRole('link', { name: /定位标识/ }).first().getAttribute('href');
  await visit(locateHref, 'locate', () => page.getByTestId('bbox').first().waitFor({ timeout: 30000 }));
  check(await page.getByTestId('bbox').count() > 0, `${width}px 显式标识定位：识别框可见`);
  await visit('/judge', 'judge', () => page.getByTestId('score-machine').waitFor({ timeout: 30000 }));
  check(/20\s*\/\s*20/.test(await page.getByTestId('score-machine').innerText()), `${width}px 评委页：冻结的盲测成绩 20/20`);
  check(await page.getByTestId('static-status-note').isVisible(), `${width}px 评委页：状态面板注明是导出时的快照`);
  // a write must be refused explicitly, not faked
  await page.getByTestId('run-all').click();
  const toast = page.getByTestId('toast').filter({ hasText: '演示版不可用' });
  await toast.first().waitFor({ timeout: 10000 }).catch(() => {});
  check(await toast.count() > 0, `${width}px 写操作（批量重测）被明确拒绝：提示“演示版不可用”`);
  await page.getByTestId('script-4').click();
  await page.waitForURL(/\/readback/, { timeout: 15000 });
  await page.getByTestId('write-copy').waitFor({ timeout: 30000 });
  check(await page.getByTestId('static-demo-banner').isVisible(), `${width}px 读回比对页：横幅可见`);
  await shot('readback');
  // the frozen independent readback of the real write (artifact id taken from the snapshot manifest)
  const manifest = await (await fetch(SITE + '/demo/manifest.json')).json();
  const art = Object.keys(manifest.entries).map((k) => (k.match(/^GET \/metadata\/readbacks\?artifactId=(art_[0-9a-f]+)/) || [])[1]).find(Boolean);
  await page.goto(new URL(page.url()).pathname.replace(/^/, SITE) + `?artifact=${art}`, { waitUntil: 'networkidle' });
  await page.getByTestId('match-summary').waitFor({ timeout: 30000 });
  check(/7\/7/.test(await page.getByTestId('match-summary').innerText()) && await page.getByTestId('readback-row').count() === 7, `${width}px 读回比对表：预置的独立读回 7/7（7 行）`);
  await page.getByTestId('match-summary').scrollIntoViewIfNeeded();
  await shot('readback-table');
  await visit('/archive', 'archive', () => page.getByTestId('archive-item').first().waitFor({ timeout: 30000 }));
  await visit('/help', 'help', () => page.getByRole('heading', { name: '边界' }).waitFor({ timeout: 30000 }));
  check(errors.length === 0, `${width}px 控制台 0 报错${errors.length ? '：' + errors.slice(0, 3).join(' | ') : ''}`);
  check(foreign.length === 0 && !foreign.some((u) => /127\.0\.0\.1|localhost|markyin/.test(u)), `${width}px 只请求本站（无 127.0.0.1 / localhost / 模型服务）${foreign.length ? '：' + foreign.slice(0, 3).join(' | ') : ''}`);
  await ctx.close();
}
await browser.close();
fs.writeFileSync(path.join(OUT, 'verify-live.json'), JSON.stringify({ site: SITE, at: new Date().toISOString(), results }, null, 2));
console.log(`${results.filter((r) => r.ok).length}/${results.length} checks passed → ${OUT}`);
process.exit(fail.length ? 1 : 0);
