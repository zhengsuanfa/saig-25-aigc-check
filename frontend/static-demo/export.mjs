// Export the snapshots behind the public static demo (VITE_STATIC_DEMO=1).
//   cd frontend && node static-demo/export.mjs        → frontend/static-demo/out/demo/{manifest.json, f*.bin}
// It starts its own isolated stack (temp data dir, migrations, worker, API, Vite dev server; SAIG not configured,
// so no external model is reachable), drives the real UI in system Chrome through the judge flow, and records every
// successful GET the pages make (plus the default-settings label preview). Nothing is invented: the static site can
// only show what this real local run returned. Writes, uploads and model calls are not replayable in the static build.
import fs from 'node:fs';
import os from 'node:os';
import net from 'node:net';
import path from 'node:path';
import { spawn, execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, '..');
const ROOT = path.resolve(FRONTEND, '..');
const BACKEND = path.join(ROOT, 'backend');
const PY = path.join(BACKEND, '.venv', 'bin', 'python');
const OUT = path.join(HERE, 'out', 'demo');
const WORK = fs.mkdtempSync(path.join(os.tmpdir(), 'yinhe-static-'));
const API_PORT = 7956, WEB_PORT = 7955;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// same key function as src/api.ts staticKey()
function staticKey(method, p, body) {
  let h = 0x811c9dc5;
  for (const ch of body || '') { h ^= ch.codePointAt(0); h = Math.imul(h, 0x01000193) >>> 0; }
  return `${method} ${p}${body ? ` #${h.toString(16)}` : ''}`;
}

const portFree = (port) => new Promise((r) => { const s = net.createServer().once('error', () => r(false)).once('listening', () => s.close(() => r(true))).listen(port, '127.0.0.1'); });
for (const p of [API_PORT, WEB_PORT]) if (!(await portFree(p))) throw new Error(`port ${p} busy`);
const emptyEnv = path.join(WORK, 'empty.env');
fs.writeFileSync(emptyEnv, '');
const env = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(SAIG_|DOUBAO_|VOLC_)/.test(k))),
  YINHE_ENV: 'dev', YINHE_DATA_DIR: path.join(WORK, 'data'), YINHE_ENV_FILE: emptyEnv, YINHE_SESSION_RATE_PER_MIN: '120' };
execFileSync(PY, ['-m', 'app.cli', 'migrate'], { cwd: BACKEND, env, stdio: 'ignore' });
const procs = [];
const run = (name, cmd, args, cwd, extra = {}) => { const out = fs.openSync(path.join(WORK, name + '.log'), 'w'); const c = spawn(cmd, args, { cwd, env: { ...env, ...extra }, stdio: ['ignore', out, out] }); procs.push(c); };
const stopAll = () => procs.forEach((c) => { try { c.kill('SIGTERM'); } catch { /* gone */ } });
process.on('exit', stopAll);
run('worker', PY, ['-m', 'app.worker'], BACKEND);
run('api', PY, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT), '--log-level', 'warning'], BACKEND);
run('web', process.execPath, [path.join(FRONTEND, 'node_modules', 'vite', 'bin', 'vite.js'), '--host', '127.0.0.1', '--port', String(WEB_PORT), '--strictPort'], FRONTEND,
  { VITE_PORT: String(WEB_PORT), VITE_API_PROXY_TARGET: `http://127.0.0.1:${API_PORT}` });
const API = `http://127.0.0.1:${API_PORT}/api/v1`, BASE = `http://127.0.0.1:${WEB_PORT}`;
const waitUrl = async (url, sec = 120) => { for (let i = 0; i < sec * 2; i++) { try { if ((await fetch(url)).ok) return; } catch { /* starting */ } await sleep(500); } throw new Error('not up: ' + url); };
await waitUrl(`${API}/ready?warm=true`);
await waitUrl(BASE + '/');

const captured = new Map();
let accept = () => true; // narrowed for the final case-run pass
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: 1586, height: 992 } });
page.on('dialog', (d) => d.accept().catch(() => {}));
page.on('response', async (resp) => {
  const u = new URL(resp.url());
  if (!u.pathname.startsWith('/api/v1/') || resp.status() !== 200) return;
  const req = resp.request();
  const p = u.pathname.slice('/api/v1'.length) + u.search;
  if (/^\/sessions/.test(p) || !accept(p)) return; // tokens never go into the snapshot
  const method = req.method();
  const replayable = method === 'POST' && p.startsWith('/authorized-copies/preview');
  if (method !== 'GET' && !replayable) return;
  try {
    const body = await resp.body();
    const h = resp.headers();
    const headers = {};
    for (const k of ['content-type', 'content-disposition', 'x-content-sha256']) if (h[k]) headers[k] = h[k];
    captured.set(staticKey(method, p, replayable ? req.postData() || '' : undefined), { body, headers });
  } catch { /* navigation raced the body; a later visit re-captures it */ }
});
const settle = async () => { await page.waitForLoadState('networkidle').catch(() => {}); await sleep(600); };
const goto = async (url) => { await page.goto(BASE + url); await settle(); };

try {
  // judge: demo space, blind-20, seal, isolated score, automatable cases
  await goto('/judge');
  await page.getByTestId('start-demo').click();
  await page.getByTestId('demo-panel').filter({ hasText: /演示空间 D-[0-9A-F]{6}/ }).waitFor({ timeout: 30000 });
  await page.getByTestId('load-samples').click();
  await page.getByTestId('blind-panel').filter({ hasText: '检测进度 20/20' }).waitFor({ timeout: 300000 });
  await page.getByTestId('seal').click();
  await page.getByTestId('seal').filter({ hasText: '已封存' }).waitFor({ timeout: 30000 });
  await page.getByTestId('score').click();
  await page.getByTestId('score-machine').waitFor({ timeout: 30000 });
  await settle();

  const token = await page.evaluate(() => JSON.parse(localStorage.getItem('yinhe.session.judge') || 'null')?.token);
  const get = async (p) => (await fetch(API + p, { headers: { Authorization: `Bearer ${token}` } })).json();
  const works = (await get('/works')).items;
  const authId = (await get('/batches')).items.filter((b) => b.kind !== 'blind').flatMap((b) => b.items).find((i) => i.uploadName === 'authorized.png').workId;
  const detected = works.find((w) => ['detected', 'confirmed_present'].includes(w.explicitStatus));

  // product pages inside the demo space
  await goto('/?space=demo');
  await page.getByTestId('done-note').filter({ hasText: '20/20' }).waitFor({ timeout: 60000 });
  for (const w of works) { await goto(`/works/${w.id}/locate?space=demo`); }
  await goto(`/works/${detected.id}/label?space=demo`);

  // authorised copy → implicit label write → independent readback (all real)
  await goto(`/works/${authId}/label?space=demo`);
  await page.getByTestId('label-preview').waitFor({ timeout: 60000 });
  await settle();
  await page.getByTestId('rights').click();
  await page.getByTestId('basis').fill('题方授权测试图，只在副本上加标识');
  await page.getByTestId('operator').fill('演示评委');
  await page.getByTestId('save-copy').click();
  await page.waitForURL(/\/readback\?source=art_/, { timeout: 180000 });
  await page.getByTestId('producer').fill('TEST-UNREGISTERED-DEMO');
  await page.getByTestId('meta-rights').click();
  await page.getByTestId('meta-basis').fill('题方授权测试图');
  await page.getByTestId('meta-operator').fill('演示评委');
  await page.getByTestId('write-copy').click();
  await page.getByTestId('match-summary').waitFor({ timeout: 180000 });
  await settle();
  const readbackUrl = new URL(page.url());
  await goto(readbackUrl.pathname + readbackUrl.search);
  await goto(`/works/${authId}/readback?space=demo`);

  // source registration (contact masked by the server)
  await goto(`/archive?space=demo&work=${authId}`);
  await page.getByTestId('s-cat').and(page.locator(':enabled')).waitFor({ timeout: 30000 });
  await page.getByTestId('s-cat').selectOption('授权素材');
  await page.getByTestId('s-method').selectOption('人工创作');
  await page.getByTestId('s-registrant').fill('演示评委');
  await page.getByTestId('s-license').fill('仅限本次测试：在副本上加标识并读写元数据');
  await page.locator('#s-contact').fill('13800001234');
  await page.getByTestId('save-source').click();
  await page.getByTestId('toast').filter({ hasText: '已保存' }).last().waitFor({ timeout: 30000 });
  await goto(`/archive?space=demo&work=${authId}`);
  await goto('/archive?space=demo');
  await goto('/help?space=demo');
  await goto('/judge');
  await goto('/judge/report');
  await goto('/?space=demo');

  // last: run the automatable cases for real. Their inputs land in the same demo space, so this pass only
  // records the case list, run log and report — the product pages above keep the clean blind-20 state.
  accept = (p) => /^\/judge\/(cases|runs|report)/.test(p);
  await goto('/judge');
  await page.getByTestId('run-all').click();
  await page.getByTestId('run-all').and(page.locator(':enabled')).waitFor({ timeout: 600000 });
  await goto('/judge');
  await goto('/judge/report');
} finally {
  await browser.close();
  stopAll();
}

fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const entries = {};
let n = 0;
for (const [key, v] of captured) {
  const file = `f${String(++n).padStart(4, '0')}.bin`;
  fs.writeFileSync(path.join(OUT, file), v.body);
  entries[key] = { file, status: 200, headers: v.headers };
}
const sourceCommit = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
fs.writeFileSync(path.join(OUT, 'manifest.json'), JSON.stringify({ generatedAt: new Date().toISOString(), sourceCommit, entries }, null, 1));
console.log(`exported ${n} responses → ${OUT} (source ${sourceCommit.slice(0, 7)})`);
fs.rmSync(WORK, { recursive: true, force: true });
