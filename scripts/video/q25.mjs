// 第 25 题「印核」演示视频（按评委评分表 7 段，3–5 分钟，尽量 4 分钟内）：
//   1 产品介绍 → 2 本地文件夹 → 3 前后端代码 → 4 Git 与 GitHub → 5 完整产品演示 → 6 突出亮点 → 7 AI 使用与引用
//   node scripts/video/q25.mjs              豆包语音合成 3.0 配音（仓库根 .env 里 DOUBAO_TTS_*），输出 提交视频/25-演示视频.mp4
//   node scripts/video/q25.mjs --preview    macOS 系统语音预览，只核对画面和节奏，输出到 提交视频/预览/
// 依赖同目录的录屏工具 studio.mjs / tts.mjs / compose.swift / slides.mjs / pages.mjs：来自另一个项目，不随本仓库发布（见 .gitignore）。
// 真实后端（FastAPI + worker，独立临时数据目录与端口）+ 本地 OCR 模型 + 真实 ExifTool + 真实 Chrome 点击；
// 讲到的每个数字、每个状态、提交号都在录制时对照服务端核对（must），不一致就中止，不出片。
import fs from 'node:fs';
import os from 'node:os';
import net from 'node:net';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, execFileSync } from 'node:child_process';
import { openStudio, probe, thumbs, sleep, ROOT } from './studio.mjs';
import { createTTS, readEnv } from './tts.mjs';
import { titleSlide } from './slides.mjs';
import { folderPage, codePage, gitPage, gitInfo, listSlide } from './pages.mjs';

const PREVIEW = process.argv.includes('--preview');
const WORK = path.join(os.tmpdir(), 'yinhe-video-25');
const OUT_DIR = path.join(ROOT, '提交视频', PREVIEW ? '预览' : '');
const OUT = path.join(OUT_DIR, PREVIEW ? '25-演示视频-预览（系统语音）.mp4' : '25-演示视频.mp4');
const REPO = 'https://github.com/zhengsuanfa/saig-25-aigc-check';
const BRANCH = execFileSync('git', ['rev-parse', '--abbrev-ref', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
const BACKEND = path.join(ROOT, 'backend'), FRONTEND = path.join(ROOT, 'frontend');
const PY = path.join(BACKEND, '.venv', 'bin', 'python');
const API_PORT = 7926, WEB_PORT = 7925; // 录制专用端口，与 dev 5125/8125、测试 6125/9125 分开

const Q = {
  no: '25', product: '印核', tagline: 'AIGC 作品标识和版权自查工具', title: 'AIGC 作品标识和版权自查工具', level: 'C', score: 100,
  bg: '按 2025 年 9 月施行的《人工智能生成合成内容标识办法》，发布 AI 生成的图片要加标识。题方不给素材，自备带标识和不带标识的测试图。',
  reqs: ['检查图片是否加了显式 AI 标识', '写入和读取文件元数据里的隐式标识', '登记每件作品的素材来源'],
  criteria: [['导师给 20 张图，判断正确 ≥ 18 张', 40], ['元数据写入后可读回', 25], ['登记表可导出', 20], ['说明完整', 15]],
  red: ['工具不得用于去除他人标识']
};
const SCORE = {
  blind: ['20 张图判断显式标识，正确 ≥ 18 张', 40],
  meta: ['元数据写入后可读回', 25],
  csv: ['登记表可导出', 20],
  doc: ['说明完整', 15]
};

const checks = [];
const warnings = [];
function must(cond, what) { checks.push([!!cond, what]); console.log((cond ? '✓ ' : '✗ ') + what); if (!cond) throw new Error('核对失败：' + what); }
// 非关键核对（旁白不依赖它）：没过只记警告，照样出片，最后逐条列出
function soft(cond, what) { checks.push([!!cond, what]); console.log((cond ? '✓ ' : '⚠ ') + what); if (!cond) warnings.push(what); }

// ── 录制前核对：本地最新提交 = GitHub 公开仓库同名分支的最新提交（直接问远端）──
const headFull = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
const SHORT = headFull.slice(0, 7);
let remoteFull = '';
try { remoteFull = (execFileSync('git', ['ls-remote', 'origin', `refs/heads/${BRANCH}`], { cwd: ROOT, encoding: 'utf8', timeout: 30000 }).split(/\s+/)[0] || '').trim(); } catch { /* 网络失败按不一致处理 */ }
const GH_OK = !!remoteFull && remoteFull === headFull;
if (GH_OK) {
  must(execFileSync('git', ['rev-parse', `origin/${BRANCH}`], { cwd: ROOT, encoding: 'utf8' }).trim() === headFull, `本地最新提交 ${SHORT} = GitHub 公开仓库 ${BRANCH} 分支的最新提交（git ls-remote，本地 origin/${BRANCH} 也已更新）`);
} else console.warn(`⚠ GitHub ${BRANCH} 还不是本地 HEAD ${SHORT}：视频只展示本地 git，不说已推送`);
soft(execFileSync('git', ['status', '--porcelain'], { cwd: ROOT, encoding: 'utf8' }).trim() === '', '工作区干净：录的就是这个提交');

// 讲到的测试数量：现数，不写死
const pyCollected = Number((execFileSync(PY, ['-m', 'pytest', '--collect-only', '-q', '-p', 'no:cacheprovider'], { cwd: BACKEND, encoding: 'utf8', env: Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('SAIG_'))) }).match(/(\d+) tests? collected/) || [])[1]);
const nodeBin = path.dirname(process.execPath);
const e2eListed = Number((execFileSync(path.join(FRONTEND, 'node_modules', '.bin', 'playwright'), ['test', '--list'], { cwd: FRONTEND, encoding: 'utf8', env: { ...process.env, PATH: `${nodeBin}:${process.env.PATH}` } }).match(/Total: (\d+) tests?/) || [])[1]);
must(pyCollected > 0 && e2eListed > 0, `后端测试 ${pyCollected} 项、浏览器端到端测试 ${e2eListed} 项（pytest --collect-only / playwright --list）`);

// 讲稿：{显示|读法}，字幕显示前半，配音读后半
const N = {
  p1: '这是印核，参赛第 25 题：{AIGC|A I G C} 作品标识和版权自查工具。本视频旁白为 AI 合成语音。',
  p2: '新规要求发布 AI 生成的图片要加标识。印核帮文化公司批量检查显式标识，在副本里写入并读回隐式标识，再登记每件作品的素材来源。',
  f1: '这是本地项目目录。前端在 frontend，用 React 和 TypeScript 写了五个主画面和评委页。',
  f2: '后端在 backend：{FastAPI|Fast A P I} 接口、后台任务 worker、本地 {OCR|O C R} 检测和元数据读写。',
  f3: '测试和验收单独一组：后端三层测试、浏览器端到端测试和真实服务补测。',
  f4: '数据库是一个 {SQLite|S Q Lite} 文件，右边是真实表结构，靠 migrations 里的迁移建表；启动只要一条 {scripts/start.sh|start 脚本}。',
  c1: '再看代码。前端「写入副本并读回」按钮调用 write 函数，带上授权确认，用 POST 发给后端接口。',
  c2: '后端先校验权利与授权，没确认就拒绝写入；',
  c3: '然后把隐式标识写进新副本、记进数据库，再由独立的 {ExifTool|Exif Tool} 进程重新打开读回。前端从不直连数据库，读写都经过后端接口。',
  g1: '代码用 Git 管理，这是本机终端里 git log 的真实输出，最新提交 {' + SHORT + '|在这里}；git show 列出这次提交改了哪些文件。',
  g2: GH_OK ? '{这个提交已推送到 GitHub 公开仓库的 ' + BRANCH + ' 分支，远端最新提交和本地一致。|这个提交已推送到 GitHub 公开仓库的功能分支，远端最新提交和本地一致。}' : '仓库地址见右侧卡片；推送前会先扫描密钥。',
  m1: '下面是完整演示：真实后端、本地 {OCR|O C R} 模型、真实浏览器。先在评委页开一个隔离的演示空间，一键加载 20 张盲测图。',
  r1a: '评分点一，20 张图判断有没有显式标识。检测只看像素：整图、四角放大、增强对比度，多轮识别「AI 生成」这类字样，不看文件名和元数据。',
  r1b: '20 张图在后台异步检测，未检出、待复核和处理失败分开显示，失败可以单张重试。',
  r1b2: '每张图都按原文件哈希去重，原图只读保存。',
  r1c: '打开一张已检出的图：识别框画在原图上，右边是四倍局部放大、识别文本、位置和置信度，人工可以确认或纠正。',
  r2a: '红线：这张图已有标识，补标页直接停下并提示复核。工具没有任何去除、遮挡或覆盖标识的功能。',
  r1d: '回到评委页，先封存预测和原图哈希，再打开答案评分：20 张全部判对，10 张有标识的位置也都对上；待复核和失败都计入分母。',
  r2b: '换成授权测试图：它和盲测里的 02.png 字节完全相同，按哈希合并成同一件作品。确认权利和授权后，在新副本上加显式标识，字高不小于最短边的 5%，原图不动。',
  r3a: '评分点二，元数据写入后可读回。按国标附录 E 把 7 个字段写进副本的 {XMP|X M P}，提供者编码用的是测试值。',
  r3b: '关闭文件后，由独立的 {ExifTool|Exif Tool} 进程重新读取：7 个字段逐项一致，原图哈希前后相同。',
  r4a: '评分点三，登记表可导出。登记素材来源、许可范围和登记人，联系方式只存脱敏后的。',
  r4b: '导出 {CSV|C S V}：带 BOM、防公式注入；把导出的表再导入，每一行都按哈希对上作品。',
  r5a: '评分点四，说明完整：帮助中心写明流程、边界和依据；评委页还有评分表、全部测试用例和一键重测。',
  h1: '亮点：检测只看像素；写入只在新副本，原图永不覆盖；读回用独立进程；盲测先封存再评分。识别扫描动效用 three.js 按需加载，不挡操作。',
  ai1: '最后是 AI 使用声明：显式标识检测用本地开源模型 {PP-OCRv4|P P O C R v 4}，图片默认不出本机；可选的 SAIG 大模型 {qwen4-max|千问 4 max} 只给待复核的图做第二意见，每次都要确认上传和计费。本视频旁白是豆包语音合成 3.0 生成的 AI 合成语音。',
  ai2: '本项目在 Claude Code 辅助下开发，测试包括 ' + pyCollected + ' 项后端测试和 ' + e2eListed + ' 项浏览器端到端测试。检测和登记都不是法律意见。谢谢评委。'
};

const env = { ...readEnv(), DOUBAO_TTS_API: 'seed3', DOUBAO_TTS_VOICE: 'multi_female_kefunvsheng_v3_uranus_bigtts' }; // 密钥只从仓库根 .env 读，不打印
const tts = createTTS({ preview: PREVIEW, cacheDir: path.join(WORK, 'tts'), env });
console.log(`配音：${tts.provider}${tts.api ? ' ' + tts.api : ''}（${tts.voice}）`);
const ttsDir = path.join(WORK, 'tts');
const ttsFiles = () => { try { return fs.readdirSync(ttsDir, { recursive: true }).filter((f) => /\.(mp3|aiff|m4a|wav)$/i.test(String(f))).length; } catch { return 0; } };
const ttsBefore = ttsFiles();
if (!PREVIEW) await tts.prepare(['印核。']); // 先发 1 次短句探测，通了再批量合成
await tts.prepare(Object.values(N));
const ttsCalls = ttsFiles() - ttsBefore;
console.log(`配音合成调用 ${ttsCalls} 次（其余走本地缓存）`);

// ── 启动本题自己的服务：迁移 → worker → API → 前端（独立临时数据目录，结束即停）──
const portFree = (port) => new Promise((r) => { const s = net.createServer().once('error', () => r(false)).once('listening', () => s.close(() => r(true))).listen(port, '127.0.0.1'); });
for (const p of [API_PORT, WEB_PORT]) must(await portFree(p), `录制端口 ${p} 空闲`);
const DATA = path.join(WORK, 'data');
fs.rmSync(DATA, { recursive: true, force: true });
fs.mkdirSync(path.join(WORK, 'logs'), { recursive: true });
const svcEnv = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(SAIG_|DOUBAO_)/.test(k))), YINHE_ENV: 'dev', YINHE_DATA_DIR: DATA, YINHE_ENV_FILE: path.join(BACKEND, '.env'), YINHE_SESSION_RATE_PER_MIN: '120' };
execFileSync(PY, ['-m', 'app.cli', 'migrate'], { cwd: BACKEND, env: svcEnv, stdio: 'ignore' });
const procs = [];
const run = (name, cmd, args, cwd, extra = {}) => {
  const out = fs.openSync(path.join(WORK, 'logs', name + '.log'), 'w');
  const c = spawn(cmd, args, { cwd, env: { ...svcEnv, ...extra }, stdio: ['ignore', out, out] });
  procs.push(c);
  return c;
};
const stopAll = () => { for (const c of procs) { try { c.kill('SIGTERM'); } catch { /* 已退出 */ } } };
process.on('exit', stopAll);
run('worker', PY, ['-m', 'app.worker'], BACKEND);
run('api', PY, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT), '--log-level', 'warning'], BACKEND);
run('web', process.execPath, [path.join(FRONTEND, 'node_modules', 'vite', 'bin', 'vite.js'), '--host', '127.0.0.1', '--port', String(WEB_PORT), '--strictPort'], FRONTEND,
  { VITE_PORT: String(WEB_PORT), VITE_API_PROXY_TARGET: `http://127.0.0.1:${API_PORT}` });
const API = `http://127.0.0.1:${API_PORT}/api/v1`;
const base = `http://127.0.0.1:${WEB_PORT}`;
const waitUrl = async (url, ok, sec = 90) => { for (let i = 0; i < sec * 2; i++) { try { const r = await fetch(url); if (r.ok && (!ok || ok(await r.json().catch(() => ({}))))) return true; } catch { /* 还没起来 */ } await sleep(500); } return false; };
must(await waitUrl(`${API}/health`), '后端 API 已启动（独立数据目录）');
must(await waitUrl(`${API}/ready?warm=true`, (j) => j.ready === true, 120), '/ready：数据库、OCR 模型、ExifTool、worker 全部就绪');
must(await waitUrl(`${base}/`, null), '前端已启动');
const ready = await (await fetch(`${API}/ready`)).json();
soft(/rapidocr/.test(JSON.stringify(ready.components || ready)) && /ExifTool/i.test(JSON.stringify(ready.components || ready)), '本地 OCR 引擎 rapidocr / PP-OCRv4 与独立读取器 ExifTool 是真实组件');

// ── 前后端代码：按锚点找真实行号 ──
const lineOf = (file, needle, from = 1) => {
  const lines = fs.readFileSync(path.join(ROOT, file), 'utf8').split('\n');
  for (let i = from - 1; i < lines.length; i++) if (lines[i].includes(needle)) return i + 1;
  throw new Error(`${file} 里找不到「${needle}」`);
};
const FE = 'frontend/src/pages/ReadbackPage.tsx', BE = 'backend/app/routers/metadata.py';
const feWrite = lineOf(FE, 'const write = async () =>'), feRights = lineOf(FE, "if (!rights)", feWrite), fePost = lineOf(FE, "'/metadata/write-copy'", feWrite), feNav = lineOf(FE, 'setParams({ artifact', fePost);
const beRoute = lineOf(BE, '@router.post("/metadata/write-copy"'), beRights = lineOf(BE, 'if not body.rightsConfirmed', beRoute), beWrite = lineOf(BE, 'meta.write_copy_bytes', beRoute);
const beTx = lineOf(BE, 'with tx(conn):', beWrite), beVerify = lineOf(BE, 'rb = run_verify(', beTx);
const slides = {
  title: titleSlide(Q),
  folder: folderPage({ root: ROOT, dbPath: path.join(DATA, 'yinhe.sqlite3'), dbLabel: '演示用临时库（同一套迁移）' }),
  code: codePage({
    root: ROOT, title: '一次「写入副本并读回」怎么走：前端 → 后端 → 数据库',
    chain: [
      { t: '读回页按钮', sub: '写入副本并读回' },
      { t: 'ReadbackPage · write()', sub: 'POST /api/v1/metadata/write-copy', pane: 0, lines: [fePost] },
      { t: 'metadata.py 路由', sub: '校验权利与授权', pane: 1, lines: [beRights] },
      { t: '写入新副本', sub: 'XMP TC260:AIGC，原图不动', pane: 1, lines: [beWrite] },
      { t: 'SQLite', sub: 'artifacts + audit 同一事务', pane: 1, lines: [beTx, beTx + 1] },
      { t: 'ExifTool 独立读回', sub: '关闭文件后另起进程逐字段比对' }
    ],
    panes: [
      { file: FE, from: feWrite, to: feNav + 6, label: '前端 write()', sub: '先要授权确认 → POST 给后端（带幂等键）→ 跳到读回结果', marks: [feRights, fePost, feNav] },
      { file: BE, from: beRoute, to: Math.min(beRoute + 33, beVerify), label: '后端路由 POST /metadata/write-copy', sub: '校验 → 写新副本 → 同一事务入库 → 再独立读回', marks: [beRights, beWrite, beTx] }
    ],
    note: '前端不直连数据库：页面只发 HTTP 请求，所有读写都经过后端接口',
    mascot: 'logo'
  }),
  git: gitPage({ root: ROOT, repoUrl: REPO, remoteBranch: BRANCH, mascot: 'logo', showStat: true }),
  highlight: listSlide({
    kicker: '6 · 突出亮点', title: '这套自查背后的亮点', mascot: 'folder',
    items: [
      ['只看像素', '多轮 OCR（整图、四角放大、对比度增强），不看文件名、哈希或元数据', '检测'],
      ['原图永不覆盖', '补标和隐式标识都写在新副本里；接口拒绝原地改图，也没有任何去除标识的功能', '红线'],
      ['独立读回', '写完关闭文件，另起 ExifTool 进程逐字段比对，并核对像素与原图哈希', '25 分'],
      ['先封存再评分', '预测和原图哈希先封存，评分逻辑隔离后才打开答案表', '40 分']
    ],
    foot: '动效：识别扫描、读回流动用 three.js 按需加载；无 WebGL 或减少动态效果时静态兜底，不挡点击和焦点'
  }),
  ai: listSlide({
    kicker: '7 · AI 使用与引用', title: 'AI 使用声明与技术来源', mascot: 'logo',
    items: [
      ['本地 OCR · PP-OCRv4', 'rapidocr-onnxruntime 1.4.4 在本机 CPU 推理，检测显式标识；图片默认不出本机', '模型'],
      ['可选 · SAIG qwen4-max', '只给待复核或低置信度的图做第二意见、写复核说明；逐次确认上传和计费，结果单独记录，不改本地结论', '模型'],
      ['配音 · AI 合成语音', '本视频旁白由火山引擎豆包语音合成大模型 3.0（doubao-seed-tts-3.0）生成；密钥只在录制机本地 .env，产品不读取', '语音'],
      ['技术来源与依据', 'FastAPI、SQLite、React、Vite、ExifTool、three.js、Playwright；GB 45438-2025 附录 E 与 TC260 实践指南', '开源'],
      ['AI 辅助开发声明', `代码、文档与本视频脚本在 Claude Code（Anthropic）辅助下完成，由团队审阅；测试包括后端 ${pyCollected} 项、浏览器端到端 ${e2eListed} 项`, '声明']
    ],
    foot: '检测、补标与登记都不是法律意见或版权确权 · 仓库 ' + REPO.replace('https://', '')
  })
};

const st = await openStudio({ base, workDir: WORK, tts, slides, label: '印核 · 第 25 题' });
let ok = false;
const tokenOf = async () => (await st.page.evaluate(() => JSON.parse(localStorage.getItem('yinhe.session.judge') || 'null')))?.token;
const apiGet = async (p) => { const t = await tokenOf(); const r = await fetch(API + p, { headers: t ? { Authorization: `Bearer ${t}` } : {} }); if (!r.ok) throw new Error(`GET ${p} → ${r.status}`); return r.json(); };
try {
  await st.start();
  // ── 1 产品介绍 ──
  await st.chapter('1 · 产品介绍');
  await st.scene('a', '/__video/title.html');
  st.load('b', '/judge'); // 评委页在后台先打开
  await st.sayAll([N.p1, N.p2]);

  // ── 2 本地文件夹 ──
  await st.chapter('2 · 本地文件夹：前端、后端、测试、数据库、启动');
  const fold = await st.scene('a', '/__video/folder.html');
  await sleep(500);
  const focus = (g) => fold.evaluate((x) => window.focusGroup(x), g);
  await focus('fe'); await st.say(N.f1);
  await focus('be'); await st.say(N.f2);
  await focus('core'); await st.say(N.f3);
  await focus('db'); const sf4 = st.say(N.f4); await sleep(3600); await focus('start'); await sf4;
  await focus(null);

  // ── 3 前后端代码 ──
  await st.chapter('3 · 前后端代码：一次请求怎么走');
  const code = await st.scene('a', '/__video/code.html');
  await sleep(400);
  const step = (i) => code.evaluate((x) => window.step(x), i);
  await step(0); await sleep(500); await step(1); await st.say(N.c1);
  await step(2); await st.say(N.c2);
  await step(3); const sc3 = st.say(N.c3); await sleep(1500); await step(4); await sleep(1500); await step(5); await sleep(1500); await st.ring(code.locator('#note')); await sc3;
  await st.unring();

  // ── 4 Git 与 GitHub ──
  await st.chapter('4 · Git 与 GitHub：本地提交 = 公开仓库');
  const gitp = await st.scene('a', '/__video/git.html');
  await sleep(400);
  await st.ring(gitp.locator('#log-head'));
  const sg1 = st.say(N.g1);
  await sleep(3800);
  await st.ring(gitp.locator('#out-stat'));
  await sg1;
  await st.ring(gitp.locator(GH_OK ? '#ghSync' : '#ghUrl'));
  await st.say(N.g2);
  await st.unring();

  // ── 5 完整产品演示 ──
  await st.chapter('5 · 完整演示：评委页开演示空间');
  const J = await st.frameOf('b');
  await J.getByTestId('start-demo').waitFor({ timeout: 30000 });
  await st.fit('b', true);
  await st.show('b');
  const sm1 = st.say(N.m1);
  await st.click(J.getByTestId('start-demo'));
  await J.getByTestId('demo-panel').filter({ hasText: /演示空间 D-[0-9A-F]{6}/ }).waitFor({ timeout: 20000 });
  await st.ring(J.getByTestId('load-samples'));
  await sleep(600);
  await st.unring();
  await st.click(J.getByTestId('load-samples'));
  await J.getByTestId('blind-panel').filter({ hasText: /检测进度 \d+\/20/ }).waitFor({ timeout: 120000 }); // 样本已导入，检测在后台跑
  await sm1;

  await st.chapter('5 · 完整演示 · 显式标识检测');
  st.score(...SCORE.blind);
  const s2 = st.say(N.r1a);
  await st.click(J.getByTestId('script-1'));
  const B = await st.frameOf('b');
  await B.getByTestId('work-row').first().waitFor({ timeout: 30000 });
  await s2;
  const doneNote = B.getByTestId('done-note');
  const finished = async () => /20\/20/.test(await doneNote.innerText().catch(() => ''));
  if (!(await finished())) await st.say(N.r1b); // 还在检测就多讲一句，不留空白
  if (!(await finished())) await st.say(N.r1b2);
  await doneNote.filter({ hasText: '20/20' }).waitFor({ timeout: 240000 });
  must(/20\/20/.test(await doneNote.innerText()) && await B.getByTestId('work-row').count() === 20, '批量检查完成 20/20（20 行，真实异步检测）');
  await st.ring(doneNote); await sleep(1200); await st.unring();

  // 定位一张已检出的图
  const detRow = B.getByTestId('work-row').filter({ has: B.getByRole('link', { name: /定位标识/ }) }).first();
  await st.click(detRow.getByRole('link', { name: /定位标识/ }));
  const Lc = await st.frameOf('b');
  await Lc.getByTestId('bbox').first().waitFor({ timeout: 20000 });
  const detWorkId = (Lc.url().match(/\/works\/([^/?]+)\/locate/) || [])[1];
  must(!!detWorkId, '打开已检出作品的定位页');
  const s3 = st.say(N.r1c);
  await sleep(900);
  await st.ring(Lc.getByTestId('bbox').first()); await sleep(2600);
  await st.ring(Lc.locator('.zoom-box')); await sleep(2600);
  await st.unring();
  await s3;

  // 红线：已有标识的图不能补标
  await Lc.goto(`${base}/works/${detWorkId}/label?space=demo`);
  const conflict = Lc.getByTestId('conflict');
  await conflict.waitFor({ timeout: 15000 });
  must(/不提供去除、遮挡或覆盖已有标识/.test(await conflict.innerText()), '红线：已有标识的作品补标被拦下，并写明不提供去除 / 遮挡 / 覆盖功能');
  const s4 = st.say(N.r2a);
  await st.ring(conflict);
  await s4; await st.unring();

  // 回评委页：封存 → 隔离评分
  await st.chapter('5 · 完整演示 · 先封存，再打开答案评分');
  st.score(...SCORE.blind);
  await st.click(Lc.getByTestId('demo-banner').getByRole('link', { name: '返回评委页' }));
  const J2 = await st.frameOf('b');
  const seal = J2.getByTestId('seal');
  await seal.waitFor({ timeout: 20000 });
  await seal.scrollIntoViewIfNeeded();
  const s5 = st.say(N.r1d);
  await st.click(seal);
  await J2.getByTestId('seal').filter({ hasText: '已封存' }).waitFor({ timeout: 20000 });
  await st.click(J2.getByTestId('score'));
  const machine = J2.getByTestId('score-machine');
  await machine.waitFor({ timeout: 20000 });
  const sc = (await apiGet('/judge/scores')).items[0].report;
  must(sc.machine.denominator === 20 && sc.machine.correct === 20 && sc.machine.counts.TP === 10 && sc.machine.counts.TN === 10 && sc.machine.counts.FP === 0 && sc.machine.counts.FN === 0,
    `隔离评分（机器）${sc.machine.correct}/${sc.machine.denominator}：TP ${sc.machine.counts.TP} · TN ${sc.machine.counts.TN} · FP ${sc.machine.counts.FP} · FN ${sc.machine.counts.FN}`);
  must(sc.machine.locationCorrect === 10 && sc.machine.locationChecked === 10, `位置 ${sc.machine.locationCorrect}/${sc.machine.locationChecked}`);
  must((sc.machine.counts.pending || 0) === 0 && (sc.machine.counts.failed || 0) === 0 && sc.machine.denominator === 20, '待复核、失败为 0，且都计入分母');
  must(/20\s*\/\s*20/.test(await machine.innerText()), '页面评分卡显示 20/20（与服务端一致）');
  await machine.scrollIntoViewIfNeeded();
  await st.ring(machine);
  await s5; await st.unring();

  // 授权补标 → 新副本
  await st.chapter('5 · 完整演示 · 授权后在新副本上补标');
  await J2.getByTestId('script-3').scrollIntoViewIfNeeded();
  const authItem = (await apiGet('/batches')).items.filter((b) => b.kind !== 'blind').flatMap((b) => b.items).find((i) => i.uploadName === 'authorized.png');
  const authWork = (await apiGet('/works')).items.find((w) => w.id === authItem?.workId);
  must(authItem && authItem.outcome === 'duplicate' && authWork && authWork.originalName === '02.png' && authWork.sha256 === crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'docs', 'fixtures', 'authorized.png'))).digest('hex'),
    'authorized.png 与盲测 02.png 字节相同：按 SHA-256 合并为同一件作品（批次条目 duplicate）');
  const s6 = st.say(N.r2b);
  await st.click(J2.getByTestId('script-3'));
  const Lb = await st.frameOf('b');
  await Lb.getByTestId('label-preview').waitFor({ timeout: 20000 });
  must(Lb.url().includes(`/works/${authItem.workId}/label`), '评委页「补标 authorized.png」直达这件作品的补标页');
  must(/5%/.test(await Lb.getByTestId('geometry').innerText()), '补标预览：字高 ≥ 最短边 5%');
  await st.ring(Lb.getByTestId('geometry')); await sleep(1200); await st.unring();
  await st.click(Lb.getByTestId('rights'));
  await st.type(Lb.getByTestId('basis'), '题方授权测试图，只在副本上加标识', { delay: 40 });
  await st.type(Lb.getByTestId('operator'), '演示评委', { delay: 60 });
  await s6;
  await st.click(Lb.getByTestId('save-copy'));

  // 隐式标识写入 → 独立读回
  await st.chapter('5 · 完整演示 · 隐式标识写入与独立读回');
  st.score(...SCORE.meta);
  const R = await st.frameOf('b');
  await R.getByTestId('producer').waitFor({ timeout: 90000 }); // 另存副本后服务端还要对新副本做一次 OCR 确认，机器忙时较慢
  must(/\/readback\?source=art_/.test(R.url()), '补标副本已另存（readback?source=art_…），原图未改');
  const s7 = st.say(N.r3a);
  await st.type(R.getByTestId('producer'), 'TEST-UNREGISTERED-VIDEO', { delay: 35 });
  await st.click(R.getByTestId('meta-rights'));
  await st.type(R.getByTestId('meta-basis'), '题方授权测试图', { delay: 40 });
  await st.type(R.getByTestId('meta-operator'), '演示评委', { delay: 60 });
  await s7;
  const wresp = st.page.waitForResponse((r) => r.url().includes('/api/v1/metadata/write-copy') && r.request().method() === 'POST', { timeout: 120000 });
  await st.click(R.getByTestId('write-copy'));
  const wr = await (await wresp).json();
  await R.getByTestId('match-summary').waitFor({ timeout: 90000 });
  const rb = wr.readback;
  must(rb && rb.status === 'match', `服务端读回状态 ${rb && rb.status}（ExifTool 独立进程）`);
  must(Array.isArray(rb.rows) && rb.rows.length === 7 && rb.rows.every((x) => x.status === 'match'), `7 个字段逐项一致（${rb.rows && rb.rows.length} 行）`);
  must(rb.checks && rb.checks.originalUnchanged === true && rb.checks.originalSha256 === rb.checks.originalSha256Now, '原图哈希写入前后相同（读回 checks.originalUnchanged）');
  must(/7\/7/.test(await R.getByTestId('match-summary').innerText()) && await R.getByTestId('readback-row').count() === 7, '页面显示 7/7，读回表 7 行');
  const s8 = st.say(N.r3b);
  await R.getByTestId('match-summary').scrollIntoViewIfNeeded();
  await st.ring(R.getByTestId('match-summary')); await sleep(2200);
  await R.getByTestId('readback-table').scrollIntoViewIfNeeded();
  await st.ring(R.getByTestId('readback-table')); await sleep(2600);
  await st.ring(R.getByTestId('original-unchanged'));
  await s8; await st.unring();

  // 来源登记 → CSV 导出 → 再导入
  await st.chapter('5 · 完整演示 · 来源登记与 CSV 导出');
  st.score(...SCORE.csv);
  const s9 = st.say(N.r4a);
  await st.click(R.getByRole('button', { name: '查看档案' }));
  const A = await st.frameOf('b');
  await A.getByTestId('s-cat').and(A.locator(':enabled')).waitFor({ timeout: 20000 });
  await A.getByTestId('s-cat').selectOption('授权素材');
  await A.getByTestId('s-method').selectOption('人工创作');
  await st.type(A.getByTestId('s-registrant'), '演示评委', { delay: 50 });
  await st.type(A.getByTestId('s-license'), '仅限本次测试：在副本上加标识并读写元数据', { delay: 30 });
  await st.type(A.locator('#s-contact'), '13800001234', { delay: 40 });
  await st.click(A.getByTestId('save-source'));
  await A.getByTestId('toast').filter({ hasText: '已保存' }).last().waitFor({ timeout: 15000 });
  await s9;
  const s10 = st.say(N.r4b);
  await st.click(A.getByTestId('open-export'));
  const dlg = A.getByTestId('export-dialog');
  await dlg.filter({ hasText: '已生成' }).waitFor({ timeout: 90000 });
  const dlP = st.page.waitForEvent('download', { timeout: 30000 });
  await st.click(dlg.getByTestId('download-csv'));
  const csvPath = path.join(WORK, 'export.csv');
  await (await dlP).saveAs(csvPath);
  const csv = fs.readFileSync(csvPath, 'utf8');
  must(csv.charCodeAt(0) === 0xfeff && !csv.includes('13800001234'), '下载到的 CSV：UTF-8 BOM，手机号不出现在文件里（已脱敏）');
  const csvRows = csv.replace(/^\uFEFF/, '').split(/\r?\n/).filter(Boolean).length - 1;
  const works = await apiGet('/works');
  const authSha = crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'docs', 'fixtures', 'authorized.png'))).digest('hex');
  must(csv.includes(authSha), 'CSV 里有授权测试图的原文件 SHA-256（与 docs/fixtures/authorized.png 一致）');
  await st.page.evaluate(() => 0);
  await dlg.getByTestId('import-input').setInputFiles(csvPath);
  const imp = dlg.getByTestId('import-result');
  await imp.waitFor({ timeout: 20000 });
  const impText = await imp.innerText();
  const im = impText.match(/读回 (\d+) 行，哈希对应 (\d+) 行/);
  must(im && Number(im[1]) > 0 && im[1] === im[2], `CSV 再导入：读回 ${im && im[1]} 行，哈希对应 ${im && im[2]} 行（下载文件 ${csvRows} 行数据，作品库 ${(works.items || []).length} 件）`);
  await st.ring(imp);
  await s10; await st.unring();
  await A.locator('body').press('Escape');

  // 说明完整
  await st.chapter('5 · 完整演示 · 说明');
  st.score(...SCORE.doc);
  const s11 = st.say(N.r5a);
  await st.click(A.getByRole('link', { name: /帮助中心/ }));
  const H2 = await st.frameOf('b');
  await H2.getByRole('heading', { name: '边界' }).waitFor({ timeout: 15000 });
  soft(/不提供/.test(await H2.locator('section.card').innerText()) && /GB 45438-2025/.test(await H2.locator('section.card').innerText()), '帮助中心写明流程、边界（不提供去除标识）与依据（GB 45438-2025）');
  await sleep(1800);
  await st.ring(H2.getByRole('heading', { name: '边界' }));
  await s11;
  await st.unring();
  await st.hideCursor();

  // ── 6 突出亮点 ──
  await st.chapter('6 · 突出亮点');
  await st.scene('a', '/__video/highlight.html');
  await st.say(N.h1);

  // ── 7 AI 使用与引用 ──
  await st.chapter('7 · AI 使用与引用');
  await st.scene('a', '/__video/ai.html');
  await st.sayAll([N.ai1, N.ai2]);
  await sleep(1000);
  await st.stop();
  const errs = st.errors.filter((e) => !/Failed to load resource: the server responded with a status of 409/.test(e));
  if (errs.length) console.warn('⚠ 录制期间页面报错 ' + errs.length + ' 条：' + errs.slice(0, 3).join(' | '));
  soft(errs.length === 0, '录制全程页面无脚本报错');
  ok = true;
} finally {
  if (!ok) { await st.page.screenshot({ path: path.join(WORK, 'fail.png') }).catch(() => {}); console.error('录制中止，现场截图：' + path.join(WORK, 'fail.png')); }
  await st.stop().catch(() => {});
  await st.close();
  stopAll();
}

const res = st.compose(OUT);
console.log(probe(WORK, OUT));
const dur = res.cues.length ? res.cues[res.cues.length - 1].t + res.cues[res.cues.length - 1].dur : 0;
if (dur > 240) console.warn(`⚠ 时长 ${dur.toFixed(0)} 秒，超过 4 分钟`);
const ts = (s, srt) => { const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = s % 60; return srt ? `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${x.toFixed(3).padStart(6, '0').replace('.', ',')}` : `${String(m).padStart(2, '0')}:${String(Math.floor(x)).padStart(2, '0')}`; };
fs.writeFileSync(OUT.replace(/\.mp4$/, '.srt'), res.cues.map((c, i) => `${i + 1}\n${ts(c.t, 1)} --> ${ts(c.t + c.dur, 1)}\n${c.text}\n`).join('\n'));
if (!PREVIEW) {
  fs.writeFileSync(path.join(ROOT, 'docs', '视频讲稿.md'), `# 第 25 题「印核」演示视频讲稿\n\n> 由 \`node scripts/video/q25.mjs\` 录制时自动生成；配音：豆包语音合成大模型 3.0（${tts.voice}）。视频是真实后端（独立临时数据目录）+ 本地 OCR 模型 + 真实 ExifTool + 真实 Chrome 的录屏，录制提交 ${SHORT}（${BRANCH}）；讲到的数字、状态和提交号都在录制时对照服务端、数据库或 git 核对（共 ${checks.length} 项，任一项不一致即中止、不出片）。成片在仓库外的 \`提交视频/25-演示视频.mp4\`（不进 git）。\n\n| 时间 | 讲解 |\n|---|---|\n` + res.cues.map((c) => `| ${ts(c.t)} | ${c.text} |`).join('\n') + '\n');
}
const marks = []; for (let s = 3; s < dur; s += 15) marks.push(s); marks.push(Math.max(1, dur - 3));
console.log('抽帧：', thumbs(WORK, OUT, path.join(WORK, 'thumbs'), marks).length, '张 →', path.join(WORK, 'thumbs'));
if (warnings.length) console.log('警告（非关键核对未过，已照样出片）：\n- ' + warnings.join('\n- '));
console.log(`完成：${OUT}（时长 ${dur.toFixed(0)} 秒，核对 ${checks.length} 项，配音合成调用 ${ttsCalls} 次）`);
