# 印核 · AIGC 作品标识和版权自查工具

**SAIG #25　/　T04 文化创意与内容**　·　江岸区墨以文化

[评委手册](JUDGE.md)　·　[题目及评分](BRIEF.md)　·　[标识依据与差距](docs/standards.md)　·　[API 与错误码](docs/api/README.md)　·　[验收矩阵](docs/acceptance-matrix.md)　·　[控件→接口清单](docs/inventory.md)　·　[5 分钟演示稿](docs/demo-script.md)　·　[测试报告](evidence/test-report.md)

本仓库包含可在本机运行的完整产品：上传作品后用本地 OCR 检查像素里的显式 AI 标识，定位并人工复核；确认授权后另存带显式标识的新副本；按 GB 45438-2025 附录 E 把隐式标识写入新副本的 XMP，再用独立进程读回逐字段比对；登记素材来源并导出、再导入 CSV。另有独立的评委页 `/judge`，可做盲测封存评分、逐题实测和报告导出。

> 检测与登记不是法律意见，也不是版权确权；“未检出”不代表非 AI 生成。本工具**不提供**任何去除、遮挡或覆盖已有标识的功能。

## 快速开始（macOS / Linux，新工作副本）

需要：Python 3.9+（`/usr/bin/python3`）、Node.js 18+（本机在 `~/.local/node/bin`）、Perl 5（系统自带，ExifTool 用）、Google Chrome（仅端到端测试用）。

```bash
scripts/setup.sh
```

```bash
scripts/start.sh
```

- 产品：http://127.0.0.1:5125/
- 评委页：http://127.0.0.1:5125/judge
- API：http://127.0.0.1:8125/api/v1/health 、 /api/v1/ready 、 /api/v1/docs（OpenAPI）

```bash
scripts/stop.sh
```

```bash
scripts/reset-demo.sh
```

`setup.sh` 依次完成：建 `backend/.venv` 并按 `backend/requirements.lock` 安装；下载并校验 ExifTool（固定版本与 SHA-256）；`npm ci`；从 `.env.example` 生成 `backend/.env`；迁移 dev 数据库；预热 OCR 模型。
`start.sh` 在后台启动 API（8125）、任务 worker、前端（5125），日志与 PID 在 `.run/`。`reset-demo.sh` 只删除评委演示空间（`kind=demo`）的数据与文件，产品作品库不受影响。

演示数据：不需要预装。在评委页点“开始 5 分钟演示”→“一键加载样本”，会把 `docs/fixtures/blind-20.zip` 与 `authorized.png` 加载到一个隔离的演示空间（`D-XXXXXX`）。

## 测试

```bash
scripts/test-all.sh
```

依次运行：素材校验 `tests/verify.py` → 后端 pytest（unit / integration / api 三层，隔离数据目录）→ 前端类型检查与构建 → Playwright 端到端（系统 Chrome，隔离测试栈 API 9125 + worker + 前端 6125，每次清空 `backend/.test-data/e2e`）→ API 示例脚本实跑。各层通过/失败/跳过数字写在 [evidence/test-report.md](evidence/test-report.md)。

```bash
scripts/test-real.sh
```

真实引擎补测：起一套隔离测试栈，用真实 OCR 与 ExifTool 跑评委页全部可自动化用例（cases.json 23 题）、盲测封存评分（只用本地检测），并打印每题判定。若 `backend/.env` 配了 SAIG，再经本后端真实调用 SAIG（计费，见下文“SAIG 大模型”）；`SAIG_REAL=0 scripts/test-real.sh` 跳过付费部分。如需与经授权的真实平台导出图交叉验证，见 docs/standards.md §5。

默认的 `scripts/test-all.sh` 从不调用 SAIG：pytest 启动时清掉所有 `SAIG_*` 变量并且不读 `backend/.env`，SAIG 行为用测试内的假网关（httpx MockTransport）验证；E2E 测试栈同样不加载密钥（`scripts/test-stack.sh` 只在 `SAIG_REAL=1` 时读 `backend/.env`）。

```bash
scripts/eval-detector.sh
```

独立留出集评测：用与开发集不同的字体、种子和措辞合成 60 张图（`backend/tools/synth.py holdout`），只跑一次检测并输出混淆表。待复核与失败都计入分母。

清理隔离测试数据：

```bash
rm -rf backend/.test-data frontend/test-results frontend/playwright-report
```

## 目录

| 路径 | 内容 |
|---|---|
| `backend/app` | FastAPI 应用：`routers/`（接口）、`detect/`（OCR 检测与词表）、`metadata/`（PNG/JPEG 容器、XMP、ExifTool 读回）、`judge/`（盲测评分与用例执行）、`worker.py`（可恢复任务） |
| `backend/migrations` | 编号 SQL 迁移（带校验和） |
| `backend/tests` | pytest（`-m unit` / `-m integration` / `-m api`） |
| `backend/tools` | 合成测试集生成与检测评测脚本 |
| `frontend/src` | React + TypeScript + Vite：五个产品画面、导出浮层、评委页、打印报告 |
| `frontend/e2e` | Playwright 端到端（`e2e-real/`：只在 test-real 里跑的真实 SAIG 浏览器链路） |
| `scripts/` | setup / start / stop / reset-demo / test-all / test-real / eval-detector / test-stack / api-examples / fetch_exiftool |
| `docs/` | 依据与差距、API、验收矩阵、清单、演示稿；原交接材料（design、fixtures、index.html） |
| `evidence/` | 5 张真实应用截图与脱敏测试报告 |

## 环境与隔离

| | dev | test |
|---|---|---|
| 前端 | 5125 | 6125 |
| API | 8125 | 9125 |
| 数据目录（SQLite + 文件 + 任务队列） | `backend/.data/dev` | `backend/.test-data/<run>` |

配置项见 `backend/.env.example`（只有变量名和无敏感意义的示例值）与 `frontend/.env.example`。管理令牌 `YINHE_ADMIN_TOKEN` 默认为空即关闭管理接口；令牌只以 SHA-256 存库，不写日志。

技术选择：SQLite（WAL）+ 编号 SQL 迁移，任务队列放在同一数据库（租约 + 心跳 + 指数退避 + 过期回收），单机即可恢复，免装 Redis/Postgres；这是本地单机工具，需要多机时可换 Postgres（SQL 已避免 SQLite 专有语法以外的特性，迁移需另写）。

## 依赖（全部免费、开源，本地运行）

| 依赖 | 版本 | 来源 | 许可 | 体积 | 用途 |
|---|---|---|---|---|---|
| rapidocr-onnxruntime（含 PP-OCRv4 中文检测/识别 ONNX 模型） | 1.4.4 | PyPI | Apache-2.0 | 16 MB（模型约 16 MB） | 显式标识 OCR |
| onnxruntime | 1.19.2 | PyPI | MIT | 60 MB | 模型推理（CPU） |
| opencv-python | 见 lock | PyPI | Apache-2.0 | 66 MB | 预处理（CLAHE 等） |
| Pillow / numpy | 11.3.0 / 2.0.2 | PyPI | MIT-CMU / BSD | 13 MB / 20 MB | 解码、像素比对 |
| FastAPI / uvicorn / pydantic / python-multipart | 见 lock | PyPI | MIT / BSD | < 5 MB | API |
| ExifTool | 13.69 | SourceForge（exiftool.org 镜像），SHA-256 校验 | Perl Artistic / GPL | 21 MB 解压 | 独立元数据读取器（独立 Perl 进程） |
| React / react-router-dom / lucide-react / Vite / TypeScript | 见 package-lock.json | npm | MIT / ISC | node_modules 129 MB | 前端 |
| @playwright/test | 1.66.1 | npm | Apache-2.0 | 随 node_modules | 端到端（使用系统 Chrome，不另下浏览器） |
| three（+ @types/three，仅类型） | 0.187.0 | npm | MIT | node_modules 23 MB；构建后按需加载块 `fx-three-*.js` 514.9 kB（gzip 128.0 kB），主包只增 5.3 kB（gzip 2.5 kB） | 识别扫描与读回流动的轻量动效（见下节） |

Python 虚拟环境共约 250 MB。OCR、补标、隐式标识写入与读回全部在本机完成；唯一的外部能力是可选的 SAIG 大模型（见下节），默认不调用。

### 依赖安全审计（2026-12-19）

**审计方式**
- 前端：`cd frontend && npm audit`。
- 后端：`pip-audit --path backend/.venv/lib/python3.9/site-packages`。pip-audit 2.9.0 装在仓库外的临时虚拟环境里，不是本项目依赖。

**结论：没有可用的兼容补丁或小版本升级，本次未升级任何依赖。**
- 前端：vite 5.4.21、react-router / react-router-dom 6.30.6 已是各自主版本线的最新版。修复只在 vite ≥ 6.4.6 和 react-router ≥ 7.18.3，都是主版本升级。
- 后端：运行时依赖都已是 Python 3.9.6 能安装的最新版。所有修复版本都要求 Python ≥ 3.10，并伴随主版本升级。升级 Python 属于系统级安装，需要另行授权。

本次做的兼容加固：所有对上传或存储字节的解码都只允许 Pillow 的 PNG、JPEG、WebP 三个解码器（`app/imaging.py` 的 `open_image`）。即使魔数判断被改动，其他格式插件也不会被调用。单元测试 `test_only_png_jpeg_webp_decoders_are_reachable` 同时检查“其他格式被拒”和“应用代码里没有别处直接调用 `Image.open`”。

| 包 | 版本 | 级别（审计工具） | 公告要点 | 为什么不影响本地演示 / 为什么暂不升级 |
|---|---|---|---|---|
| vite | 5.4.21 | 严重 | 开发服务器：暴露到网络时远程代码执行（GHSA-p4f5）、`.map` 路径穿越、`server.fs.allow` 绕过；自定义中间件模式跨源执行脚本；launch-editor（Vite 用户仅 WSL 受影响）；另有两项只影响 Windows | 前三项都要求用 `--host` 或 `server.host` 把开发服务器暴露到网络。本项目 `vite.config.ts` 和 `scripts/start.sh` 都只绑定 `127.0.0.1`，appType 为默认 spa，运行在 macOS。修复需 vite 6.4.6+（主版本） |
| esbuild（经 vite） | 0.21.5 | 中 | `esbuild serve` 开发服务器 CORS 放开 | Vite 只用 esbuild 转译和打包，不用它的 serve 功能 |
| react-router / react-router-dom | 6.30.6 | 高 / 中 | `<Link>`、`useNavigate` 反斜杠开放重定向；`redirect()` 制表符绕过；SSR 水合构造器注入；`matchPath` 正则拒绝服务 | 纯客户端 BrowserRouter，没有 SSR，没有数据路由或 `redirect()`。所有跳转目标都是常量或服务端生成的 ID，没有用户提供的路径。正则拒绝服务只影响打开构造链接的那个标签页。修复需 7.18.3+（主版本，API 变化） |
| Pillow | 11.3.0 | 59 条（多为内存安全、拒绝服务） | 绝大多数在本项目不使用的解码器或接口：PSD、TIFF/libtiff、PDF、EPS、GIF、BMP、TGA、FITS、JPEG 2000、MSP、MIC、SPIDER、XBM、WMF、PCF/BDF 字体、ImageCms、秩滤波、ImageMorph、Arrow、TarIO、Windows 专属 | 上传先按魔数只接受 PNG/JPEG/WebP，再经上述解码器白名单；单张 ≤ 25 MB、≤ 4000 万像素，解压炸弹当错误。仍在 PNG/JPEG/WebP 路径上的是 EXIF 解析拒绝服务（PYSEC-2026-4342、GHSA-wqgw-9xfh-qf2g），以及授权补标另存 JPEG 时带源 ICC 与注释可能触发的写缓冲溢出（GHSA-g7cr-3p24-7wf7）。这些只能由操作者本人在本机导入的文件触发。修复需 Pillow 12.3/13.0，要求 Python ≥ 3.10 |
| starlette（经 FastAPI 0.128.8） | 0.49.3 | 5 条 | Host 头重建 URL、请求路径校验、表单字段上限、StaticFiles（Windows）SSRF、HTTPEndpoint 方法分发 | API 只绑定 `127.0.0.1`；没有基于 `request.url` 的重定向（日志只记路径）；不使用 StaticFiles 和 HTTPEndpoint。修复需 starlette 1.x（主版本，要求 Python ≥ 3.10 并升级 FastAPI） |
| python-multipart | 0.0.20 | 6 条 | 非默认 `UPLOAD_DIR` 配合 `UPLOAD_KEEP_FILENAME` 时的路径穿越；解析拒绝服务；urlencoded 分隔符 | 不使用那两个配置，上传有大小上限，只在本机。修复版本要求 Python ≥ 3.10 |
| anyio | 4.12.1 | 2 条 | `connect_tcp()` 国际化域名 TLS 校验；进程池 stderr 管道 | SAIG 主机名是 ASCII，httpx 同步客户端不走 anyio 的 `connect_tcp`；不使用 anyio 进程池。修复版本要求 Python ≥ 3.10 |
| python-dotenv（经 uvicorn[standard]） | 1.2.1 | 1 条 | `set_key()` / `unset_key()` | 本项目用自己的读取函数，从不写 .env |
| pytest | 8.4.2 | 1 条 | `/tmp/pytest-of-{user}` 本机拒绝服务 | 只在测试中使用，单用户本机 |
| pip / setuptools | 26.0.1 / 58.0.4 | 4 / 5 条 | 安装期工具（下载、解包、索引页面） | 不是运行时依赖，只从 PyPI 安装 lock 中钉死的版本。setuptools 修复需 65–84（主版本） |

**根本修复路径**：把后端改到 Python 3.11 或 3.12（系统级安装，需授权）；再升级 Pillow 13、FastAPI/starlette 1.x 等；前端另行升级 vite 6.4.6+ 和 react-router 7.18.3+。每一步都要跑完整回归。

## 动效（three.js，装饰层）

只在两处、轻量：

- 定位屏：图片载入、检测进行中时，原图上有一道翡翠绿扫描带扫过；选中别的识别框时，400% 放大框里也会扫一下。
- 读回屏：写入副本或重新读回进行中时，“写入副本 → 重新打开副本 → 读取元数据”之间的连线上有流动的小点。

识别框、表格和文字始终在最上层，不透明度很低，不做大屏式装饰，也不把检测包装成版权确权。

- **按需加载**：只有这两个页面、浏览器支持 WebGL、且没开“减少动态效果”时，才动态 `import()` 一个只含 6 个 three 类的小块（`frontend/src/components/fx-three.ts`）。列表页、评委页不加载。
- **静态兜底**：没有 WebGL、three 加载失败或系统设为减少动态效果时，换成静态描边（扫描）或虚线（流动），不下载 three。
- **不打扰操作**：图层是 `pointer-events: none`、`aria-hidden`，没有 tabindex，识别框的 z-index 在它之上。点击与键盘焦点都不受影响。
- **省资源**：页面隐藏或图层滚出视口时暂停渲染；动画结束后停掉循环；卸载时释放 geometry、material、renderer 并主动丢弃 WebGL 上下文。
- **不进成果**：动效只是界面上的兄弟 DOM 层，不进入任何副本、导出、报告或元数据。补标与写入都在服务端对原始像素完成，打印样式也隐藏它。
- **测试**：E2E M01–M04（WebGL 路径、懒加载、点击穿透与焦点、离开即释放；减少动态效果与无 WebGL 两条兜底路径都断言不下载 three；隐藏时暂停），P05–P07 内的 M05（读回流动层惰性、不进表格），R01 在 1440/1280/390/375/320 下零横向溢出、零控制台错误。
- **截图**：`evidence/motion/locate-scan.png`、`locate-reduced-motion.png`、`readback-flow.png`

## SAIG 大模型（可选外部能力，计费，默认不调用）

任务书原则不变：默认本地处理，外部上传必须经明确授权。SAIG 只做两件辅助的事，结果单独记录来源，从不覆盖本地 OCR 结论：

1. **视觉第二意见**：只对“待复核”或本地置信度低于 0.85 的作品，由用户在定位屏点“发送到 SAIG 复核”。弹窗写明会上传到外部网关、按调用计费，两项都勾选才发送。发出去的只有像素：服务端从解码后的像素重新编码，不含文件名、XMP/EXIF 等元数据和登记信息。第二意见默认关闭，按工作区开启。
2. **文字说明**：定位屏的“复核说明”只发识别片段文字、位置、置信度与状态；档案屏的“来源摘要”只发登记字段，权利人和登记人脱敏，不发联系方式和附件。支持追问，每个对话最多 6 轮。
   - 服务端对输出做规则拦截：法律结论、服务提供者身份或编号、去除/遮挡/淡化标识类语句会被删除，并显示拦截了几句。
   - 每条说明都附“本说明由外部大模型生成，仅供人工复核参考；登记和检测不是法律意见，也不是版权确权。”

盲测默认只用本地检测，封存流程不变。评委在封存前明确开启并确认费用后，可以把批次（只送待复核/低置信度，或全部）送 SAIG；先用 `dryRun` 算出张数再确认；超过每分钟上限时排队等待，不当作失败。SAIG 结果作为第三套预测一起封存、单独计分；没送的按待复核计入分母，失败的按失败计入分母。本地两套成绩不受影响。

### 改动文件

- 后端：`backend/app/llm/`（`config.py` 集中配置；`client.py` 网关客户端：超时、并发上限、本地限流、错误分类、有上限的重试、脱敏日志；`structured.py` JSON Schema 校验与有上限的修复；`prompts.py` 系统提示词与输出 schema；`guard.py` 输出拦截；`service.py` 第二意见、说明、状态与启动恢复）
- 后端：`backend/app/routers/llm.py`（接口），`backend/migrations/0002_saig.sql`（`workspace_settings` / `llm_calls` / `second_opinions` / `assist_threads`）
- 后端（修改）：`app/errors.py`（LLM_* 错误码）、`app/main.py`（挂载与启动恢复）、`app/routers/system.py`（`/ready` 的 `llm` 组件）、`app/routers/judge.py` 与 `app/judge/scoring.py`（SAIG 第三套预测单独封存、单独计分）、`app/auth.py`
- 前端：`frontend/src/components/Saig.tsx`（确认弹窗、第二意见面板、说明面板、评委页状态与联通测试），`pages/LocatePage.tsx`、`pages/ArchivePage.tsx`、`pages/JudgePage.tsx`、`api.ts`、`styles.css`
- 测试与脚本：`backend/tests/test_unit_llm.py`、`backend/tests/test_api_llm.py`、`backend/tools/saig_real.py`、`frontend/e2e-real/saig-ping.spec.ts`、`frontend/playwright.real.config.ts`，以及 `scripts/start.sh`、`scripts/test-stack.sh`、`scripts/test-real.sh`
- 证据：`evidence/saig/`

### 启动

把下列变量写进 `backend/.env`（已被 git 忽略；只写名字，值不进前端、日志、截图或提交），然后运行 `scripts/start.sh`：

```
SAIG_BASE_URL   SAIG_API_KEY   SAIG_MODEL   SAIG_VISION_MODEL（可空，默认同 SAIG_MODEL）
SAIG_TIMEOUT_SECONDS  SAIG_VISION_TIMEOUT_SECONDS  SAIG_MAX_CONCURRENCY  SAIG_RATE_PER_MIN
SAIG_MAX_RETRIES  SAIG_MAX_REPAIRS  SAIG_MAX_IMAGE_SIDE  SAIG_QUEUE_WAIT_SECONDS
```

如果 `backend/.env` 和环境变量里都没有密钥，`start.sh` 会静默尝试 macOS 钥匙串项 `SAIG-2026-Claude-Code`（账户 `qidu`）。读不到就当作未配置，不会创建钥匙串项，也不回显。未配置时工具照常本地运行，`/ready` 和评委页显示“未配置”。

状态三分，`GET /api/v1/llm/status`、`/ready` 的 `components.llm` 和评委页都显示：

- 真实可用：不计费的 `GET /models` 检查（60 秒缓存，5 秒超时）或最近一次真实调用成功
- 未配置
- 上游故障：最近一次检查或调用失败，附错误码

配好但还没检查过时显示“已配置，尚未实测”。

### 调用

前端只调本后端，后端再调 SAIG。每个计费接口都要求请求体带 `"consent": {"externalUpload": true, "cost": true}`，缺了返回 403 `CONSENT_REQUIRED`：

| 接口 | 用途 | 计费 |
|---|---|---|
| `POST /api/v1/llm/ping` | 发送“只回复 SAIG OK”，返回回复、模型、耗时、上游与本机 requestId | 1 次 |
| `PUT /api/v1/settings/second-opinion` `{"enabled": true}` | 本工作区开启第二意见（默认关） | 否 |
| `POST /api/v1/second-opinions` `{"workId", "consent"}` | 单张第二意见（只限待复核/低置信度，否则 409 `NOT_ELIGIBLE`） | 1 次起（含 schema 修复） |
| `POST /api/v1/assist/review-note`、`/assist/source-summary` `{"workId", "consent", "threadId"?, "question"?}` | 复核说明 / 来源摘要，可追问 | 每轮 1 次起 |
| `POST /api/v1/judge/blind/{batchId}/second-opinions` `{"scope", "dryRun"?, "consent"}` | 评委：盲测批次送第二意见（封存前，异步） | 每张 1 次起 |

错误分类：

| 错误码 | HTTP | 是否重试 |
|---|---|---|
| `LLM_AUTH`（上游 401） | 502 | 从不重试 |
| `LLM_FORBIDDEN`（上游 403） | 502 | 从不重试 |
| `LLM_RATE_LIMITED`（上游 429） | 429 | 按 Retry-After 重试，最多等 8 秒 |
| `LLM_UPSTREAM`（上游 5xx） | 502 | 重试 |
| `LLM_TIMEOUT` | 504 | 重试 |
| `LLM_NETWORK` | 502 | 重试 |
| `LLM_SCHEMA_INVALID`（修复次数用尽） | 502 | — |
| `LLM_LOCAL_RATE_LIMITED`（本地每分钟上限） | 429 | — |
| `LLM_BUSY`（并发排队超时） | 503 | — |
| `LLM_NOT_CONFIGURED` | 503 | — |

重试次数上限为 `SAIG_MAX_RETRIES`。每次调用都记入 `llm_calls`（用途、模型、状态、错误码、耗时、上游与本机 requestId，不存提示词和密钥）。

### 切换模型

改 `SAIG_MODEL`（文本）和 `SAIG_VISION_MODEL`（视觉）后重启 API。网关可用模型名用 `GET {SAIG_BASE_URL}/models` 查（不计费），评委页的不计费检查也会显示当前模型是否在列表里。2026-12-19 实测（项目自制图上写“AI生成 4932”，每个模型 1 次计费调用）以下模型都能读图并准确读出文字：

| 模型 | 耗时 |
|---|---|
| qwen4-max（当前默认，文本与视觉同用） | 3393 ms |
| qwen3.8-max | 2404 ms |
| qwen3.7-plus | 3326 ms |
| qwen3.8-flash | 3250 ms |
| kimi-k3.1-pro | 2215 ms |
| glm-5.4 | 1639 ms |

`qwen-image*`、`wan*` 是生图模型，不用于本工具。

### 真实测试结果

见 [evidence/saig/](evidence/saig/)，均为经浏览器 → 本后端 → SAIG 的真实调用，已脱敏，不含密钥：

- `ping-browser.json`：回复 “SAIG OK”，qwen4-max，1783 ms
- `second-opinion-browser.json`：一张本地判为待复核的自制图（图上写的是易混淆的“A1生成”）。SAIG 读作“AI生成”·右下·0.90，本地结论保持待复核。这也说明模型意见只能作复核参考。
- `review-note-browser.json`：复核说明正常生成。规则拦截误删了一句描述图像质量的话；规则已收窄，并把这句真实输出加为回归用例。
- `test-real-saig.json`、`ping-e2e.json` 与 `ping-e2e.png`：`scripts/test-real.sh` 的付费部分，次数见 [evidence/test-report.md](evidence/test-report.md)。

## 线上静态演示版（Netlify，只读）

线上地址只放**静态演示版**：页面顶部固定横幅“线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行”。它不连接任何后端或模型，线上不需要也不保存任何密钥。

- 开关：`VITE_STATIC_DEMO=1`（只在构建静态版时设置）。开了以后 `frontend/src/api.ts` 不发任何 API 请求，GET 改读 `/demo/manifest.json` 里的预置快照。上传、写入、复核、补标保存、元数据写入、导出、重测、SAIG 第二意见一律返回“演示版不可用，请本地运行”，不会假装成功。文件选择框不弹出，拖入的文件也被忽略，图片不会离开浏览器。本地默认构建和 `scripts/test-all.sh` 不受影响。
- 快照来源：`cd frontend && node static-demo/export.mjs`。脚本会起一套隔离的本地栈（临时数据目录、真实 OCR 和 ExifTool、不配置 SAIG），用系统 Chrome 走完评委流程：加载 blind-20、封存、隔离评分、授权补标、隐式标识写入与独立读回、来源登记、批量重测。期间页面发出的成功 GET 都被记录下来；会话令牌不记录。示例图来自仓库自带的公开测试卡 `docs/fixtures`。
- 构建与检查：
  - `bash frontend/static-demo/build.sh` 构建到 `frontend/dist-demo`（附 `_redirects` 和 `_headers`；CSP 设为 `connect-src 'self'`）。
  - `bash frontend/static-demo/scan.sh` 用各 `.env` 的实际值，以及 127.0.0.1、localhost、模型服务域名、常见密钥格式，逐一匹配全部产物，只输出命中数，必须为 0。
  - `node frontend/static-demo/verify-live.mjs <网址>` 在 1586 和 390 两个宽度下用系统 Chrome 实测，截图存到 `evidence/deploy/`。
- 部署：只用 Netlify CLI 上传本地已构建好的目录（`netlify deploy --prod --dir frontend/dist-demo --site <站点ID>`），不关联 GitHub、不让 Netlify 构建、不建 Functions、不设环境变量。`dist-demo/`、`static-demo/out/`、`.netlify/` 都不进仓库。

| 线上静态版可以看 | 只有本地运行才可以做 |
|---|---|
| 批量检查列表（blind-20 共 20 张的预置检测结果） | 上传新图片、批量检测、单张重试 |
| 显式标识定位：识别框、局部放大、识别文本、位置、置信度 | 人工确认 / 纠正复核 |
| 补标预览（只有默认设置这一张预置预览） | 调整补标参数、另存授权副本 |
| 读回比对表（预置的一次真实写入 + 独立读回：7/7、原图哈希不变） | 写入隐式标识、重新读回 |
| 作品档案与来源登记（联系方式已脱敏） | 新登记、上传证据、导出 CSV 并再导入 |
| 评委页：题面、评分表、冻结的盲测成绩（先封存后评分）、用例与最近一次执行结果、可打印报告 | 开演示空间、导入评委新图、封存与评分、单题实测与批量重测、下载报告 |
| 帮助中心（流程、边界、依据） | SAIG 第二意见、复核说明、来源摘要（计费，需本地配置） |

检测与登记不是法律意见，也不构成版权确权。

## 设计交接（原材料，保留）

[画框、尺寸与跳转关系 JSON](figma-map.json) 仅包含本题节点。精修设计图在 `docs/design/01.png`–`05.png`（AI 生成的视觉参考，不是程序截图）；真实应用截图另存于 `evidence/`。离线评审页 `docs/index.html` 保留可用，它不是产品。

| 主画面 | 设计图 | 产品路由 |
| --- | --- | --- |
| 01 批量检查 | [01.png](docs/design/01.png) | `/` |
| 02 显式标识定位 | [02.png](docs/design/02.png) | `/works/:id/locate` |
| 03 授权补标预览 | [03.png](docs/design/03.png) | `/works/:id/label` |
| 04 隐式标识读回比对 | [04.png](docs/design/04.png) | `/works/:id/readback` |
| 05 作品档案与导出 | [05.png](docs/design/05.png) | `/archive`（导出浮层） |

素材校验：`python3 tests/verify.py`。离线评审页预览：`python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8080/ ，或直接打开 docs/index.html；页面不收集评审数据。

公开仓库请勿提交环境密钥、真实报名记录、私有文档或评委上传的样本。测试样例仅作演示。

## 开发入口

[本题 Claude 独立任务](CLAUDE.md) · [四项目总调度提示词](COORDINATOR.md)
