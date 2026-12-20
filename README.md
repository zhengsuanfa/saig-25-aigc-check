<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.jpg">
  <img src="docs/readme/banner-light.jpg" width="880" alt="印核 · AIGC 作品标识和版权自查工具（界面为真实截图，样图为程序合成的测试卡）">
</picture>

# 印核 · AIGC 作品标识和版权自查工具

A local checker for AI-generated images: visible labels, labelled copies, XMP implicit labels read back by an independent process, and source records.<br>
发布 AI 生成图片前，先在本机查标识、写标识、登记来源 · SAIG 黑客松赛题 #25（T04 文化创意与内容，发单方：江岸区墨以文化）

[![SAIG](https://img.shields.io/badge/SAIG-%E7%9C%9F%E5%AE%9E%E6%8E%A5%E5%85%A5-2ea44f?style=flat-square)](#真实接入-api-声明) ![本机模型](https://img.shields.io/badge/%E6%9C%AC%E6%9C%BA%E6%A8%A1%E5%9E%8B-PP--OCRv4-1d5d9b?style=flat-square) ![SAIG 模型](https://img.shields.io/badge/SAIG%20%E6%A8%A1%E5%9E%8B-qwen4--max-1d5d9b?style=flat-square) [![测试](https://img.shields.io/badge/%E6%B5%8B%E8%AF%95-%E5%90%8E%E7%AB%AF%20428%20%C2%B7%20E2E%2025%20%E9%80%9A%E8%BF%87-brightgreen?style=flat-square)](#测试)
[![线上演示](https://img.shields.io/badge/%E7%BA%BF%E4%B8%8A%E6%BC%94%E7%A4%BA-saig--25--aigc--check.netlify.app-0f7448?style=flat-square)](https://saig-25-aigc-check.netlify.app) ![Python](https://img.shields.io/badge/Python-%E2%89%A5%203.9-3776ab?style=flat-square&logo=python&logoColor=white) ![Node.js](https://img.shields.io/badge/Node.js-%E2%89%A5%2018-339933?style=flat-square&logo=nodedotjs&logoColor=white) ![仓库](https://img.shields.io/badge/%E4%BB%93%E5%BA%93-%E4%B8%8D%E5%90%AB%E5%AF%86%E9%92%A5-lightgrey?style=flat-square)

[在线演示](https://saig-25-aigc-check.netlify.app) · [评委页面](https://saig-25-aigc-check.netlify.app/judge) · [演示视频](#赛题对应) · [界面预览](#界面预览) · [快速开始](#快速开始) · [真实接入声明](#真实接入-api-声明)

</div>

> [!IMPORTANT]
> **评委 3 分钟路线**
> 1. 打开线上[评委页](https://saig-25-aigc-check.netlify.app/judge)，翻到「盲测 20 图」：机器预测和原图哈希先封存，再打开答案评分，20/20，位置 10/10。这是本地真实运行后导出的冻结成绩。
> 2. 打开 [01.png 的显式标识定位页](https://saig-25-aigc-check.netlify.app/works/wk_5ea043547c1d7a2d/locate)（也可以在首页列表点 01.png 的「定位标识」），看识别框、400% 放大、识别文本、位置和置信度。
> 3. 想现场跑一遍（上传新图、补标、写入隐式标识并读回、导出 CSV、SAIG 第二意见），按[快速开始](#快速开始)在本机运行，打开 http://127.0.0.1:5125/judge ，点“开始 5 分钟演示”→“一键加载样本”。

> [!NOTE]
> - 线上站是静态快照：不连接后端，不调用任何模型（OCR 和 SAIG 都不调用）；上传、写入、导出等操作会提示“演示版不可用，请本地运行”。快照导出时没有配置 SAIG，所以线上 SAIG 显示“未配置”。
> - 本地运行时，显式标识检测用本机模型 PP-OCRv4，图片不出本机。SAIG qwen4-max 默认关闭，每次勾选“上传到外部服务”和“本次调用计费”后才调用。
> - 测试图是程序合成的几何测试卡，提供者编码是 `TEST-UNREGISTERED-*` 测试值，登记数据都是演示数据。`docs/design/` 的精修设计图是 AI 生成的视觉参考，不是程序截图。

## 一眼看懂

印核在本机运行，给要发布 AI 生成图片的文化内容团队用。它用本地 OCR 检查图片像素里有没有“AI 生成”类显式标识；确认授权后另存带显式标识的新副本；把隐式标识写进副本的 XMP，再用独立进程读回逐字段比对；最后登记每件作品的素材来源，导出 CSV 并可再导入。另有评委页 `/judge`，可做盲测封存评分、逐题实测和报告导出。

- **解决什么**：发布 AI 生成的图片前，自查画面上有没有显式标识、文件里有没有隐式标识，并登记素材来源。依据是《人工智能生成合成内容标识办法》和 GB 45438-2025。
- **给谁用**：要发布 AI 生成图片的文化内容团队。
- **AI 做了什么**：本机模型 PP-OCRv4（RapidOCR + ONNX Runtime）在本机读出图里的文字，找出“AI 生成”类标识并定位到九宫格；可选接入 SAIG qwen4-max，对拿不准的图给视觉第二意见，并写复核说明和来源摘要。SAIG 默认关闭，每次勾选确认后才发送。
- **最值得看的一处**：评委页的盲测。先封存机器预测和原图哈希，再由隔离的评分逻辑打开答案表：blind-20 机器预测 20/20，位置 10/10。线上能看冻结的成绩和识别框；本地运行后点“开始 5 分钟演示”→“一键加载样本”，可以现场完整跑一遍。
- **怎么保证可靠**：原图只读、哈希不变；隐式标识写进新副本后，由独立的 ExifTool 进程重新打开逐字段读回（7/7）；待复核和失败都计入分母；没有任何去除或遮挡标识的接口。

> 检测与登记不是法律意见，也不是版权确权；“未检出”不代表非 AI 生成。本工具**不提供**任何去除、遮挡或覆盖已有标识的功能。

| 评审入口 | 地址 |
|---|---|
| 在线演示 | https://saig-25-aigc-check.netlify.app （静态只读快照，不调用模型，见「线上演示版」） |
| 代码仓库 | https://github.com/zhengsuanfa/saig-25-aigc-check （默认分支 main；飞书表单里的 feat/saig-25 分支链接内容相同） |
| 演示视频 | 见下方「赛题对应」 |
| 评委页面 | 线上 https://saig-25-aigc-check.netlify.app/judge ；本地运行后 http://127.0.0.1:5125/judge ；评委手册 [JUDGE.md](JUDGE.md) |

## 界面预览

第一张是主卡：左边写这道题做什么、AI 用在哪，右边是本机定位屏（桌面）和线上静态版评委页（手机宽度）的真实截图。后两张是截图拼图：批量检查与盲测评分；授权补标、隐式读回与来源登记。截图里的作品都是程序合成的测试卡。

<p align="center"><img src="docs/readme/preview-25.jpg" width="880" alt="#25 标识自查：本机 OCR 找标识，写入后独立读回"></p>

<p align="center"><img src="docs/readme/preview-25-judge.jpg" width="880" alt="批量检查与盲测评分：评委页先封存、后评分，20/20"></p>

<p align="center"><img src="docs/readme/preview-25-readback.jpg" width="880" alt="授权补标、隐式读回与来源登记：ExifTool 独立读回 7/7"></p>

配图由 [docs/readme/make_art.py](docs/readme/make_art.py) 从 `evidence/` 的截图生成，字体是马善政楷书和思源黑体（不随仓库分发，生成时用 `--fonts` 指定目录）。

## 真实接入 API 声明

> 本项目接入了真实的 SAIG 大模型 API（OpenAI 兼容接口，后端调用 `POST {SAIG_BASE_URL}/chat/completions`；状态检查用不计费的 `GET /models`）。界面上标「SAIG」的第二意见、复核说明和来源摘要，都是本机后端用本地配置的密钥实时调用模型得到的，不是 mock，也不是预录。SAIG 未配置或出错时，相关按钮禁用或显示错误码，不会用规则或模板冒充模型结果。仓库里不含任何密钥，只在 `backend/.env.example` 里给出变量名。

| AI 能力 | 模型 | 调用入口 | 代码位置 | 模型不可用时 |
|---|---|---|---|---|
| 显式标识检测：读出图中文字，找“AI 生成”类措辞并定位到九宫格 | **本机模型** PP-OCRv4 det+rec（RapidOCR + ONNX Runtime，CPU 推理，图片不出本机） | 上传或重测后由 worker 自动执行 | [`detect/ocr.py`](backend/app/detect/ocr.py)、[`detect/detector.py`](backend/app/detect/detector.py)、[`worker.py`](backend/app/worker.py) | 该作品记为“失败”并附错误码，可单张重试；盲测中失败计入分母 |
| 视觉第二意见：对拿不准的图再看一遍，给出有无标识、文字和位置 | SAIG qwen4-max（`SAIG_VISION_MODEL`，留空则同文本模型） | 定位屏“发送到 SAIG 复核”→ `POST /api/v1/second-opinions`；评委页盲测批次 `POST /api/v1/judge/blind/{batchId}/second-opinions` | [`routers/llm.py`](backend/app/routers/llm.py#L132)、[`llm/service.py`](backend/app/llm/service.py#L158)、[`llm/client.py`](backend/app/llm/client.py#L107) | 按钮禁用，显示“未配置”或“上游故障”和错误码；本地结论不变 |
| 复核说明：解释本地识别结果和复核要点，可追问，最多 6 轮 | SAIG qwen4-max（`SAIG_MODEL`） | 定位屏 → `POST /api/v1/assist/review-note` | [`routers/llm.py`](backend/app/routers/llm.py#L322)、[`llm/service.py`](backend/app/llm/service.py#L234)、[`llm/prompts.py`](backend/app/llm/prompts.py) | 同上 |
| 来源摘要：把已脱敏的登记字段整理成摘要，可追问 | SAIG qwen4-max（`SAIG_MODEL`） | 档案屏 → `POST /api/v1/assist/source-summary` | [`routers/llm.py`](backend/app/routers/llm.py#L327)、[`llm/service.py`](backend/app/llm/service.py#L234) | 同上 |
| 联通测试：发送“只回复 SAIG OK” | SAIG qwen4-max（`SAIG_MODEL`） | 评委页“SAIG 联通测试”→ `POST /api/v1/llm/ping` | [`routers/llm.py`](backend/app/routers/llm.py#L62) | 同上 |

**SAIG 默认关闭，每次都要明确授权。** 任务书要求“默认本地处理，外部上传必须经明确授权”（[CLAUDE.md](CLAUDE.md)「必做链路」第 4 条），所以：

- 第二意见要先在本工作区打开开关（默认关闭，`PUT /api/v1/settings/second-opinion`；没开时返回 `FEATURE_DISABLED`），每次发送前还要在弹窗里勾选“上传到外部服务”和“本次调用计费”两项。
- 复核说明、来源摘要、联通测试也要每次勾选这两项。请求体缺少 `consent` 时后端直接返回 403 `CONSENT_REQUIRED`，不只靠前端把关。
- 只有“待复核”或本地置信度低于 0.85 的作品能送第二意见（[`eligibility`](backend/app/llm/service.py#L127)），“未检出”不送。发出去的只有重新编码的像素，不含文件名、元数据和登记信息。模型结果单独保存、单独标注来源，从不覆盖本地检测结论。

以下由代码确定性完成，不调用模型：词表判定（[`detect/lexicon.py`](backend/app/detect/lexicon.py)，把 OCR 读出的文字与“AI 生成”“人工智能合成”“AIGC”“AI-generated”等措辞比对）、九宫格定位、盲测封存与评分（[`judge/scoring.py`](backend/app/judge/scoring.py)，含手写位置归一）、授权补标的渲染（[`watermark.py`](backend/app/watermark.py)）、隐式标识 XMP 写入（[`metadata/`](backend/app/metadata)）、ExifTool 隐式标识独立读回与逐字段比对（[`metadata/exiftool.py`](backend/app/metadata/exiftool.py)）、登记表 CSV 导出导入与脱敏（[`csvsafe.py`](backend/app/csvsafe.py)）、模型输出的红线拦截（[`llm/guard.py`](backend/app/llm/guard.py)，规则）。

真实调用证据：[evidence/saig/](evidence/saig/) 下都是经浏览器 → 本机后端 → SAIG 的真实调用记录，已脱敏：联通测试 [ping-browser.json](evidence/saig/ping-browser.json)（回复 “SAIG OK”，qwen4-max，1783 ms）、第二意见 [second-opinion-browser.json](evidence/saig/second-opinion-browser.json)、复核说明 [review-note-browser.json](evidence/saig/review-note-browser.json)，以及 `scripts/test-real.sh` 的 [test-real-saig.json](evidence/saig/test-real-saig.json)、[ping-e2e.json](evidence/saig/ping-e2e.json)、[ping-e2e.png](evidence/saig/ping-e2e.png)。来源摘要和复核说明走同一条调用路径（`run_assist`），仓库里没有来源摘要单独的实测记录。

线上站当前状态：https://saig-25-aigc-check.netlify.app 是**静态快照**，不连接后端，**不调用任何模型**（OCR 和 SAIG 都不调用），页面顶部有横幅说明。快照由本地真实运行导出，导出时没有配置 SAIG，所以线上 SAIG 显示“未配置”、按钮禁用。想看真实的 OCR 检测和 SAIG 调用，请按「快速开始」在本地运行，并在 `backend/.env` 配好 `SAIG_API_KEY`。

## 赛题对应

| 赛题 | 做了什么 | 演示入口 | 演示视频 |
|---|---|---|---|
| #25 AIGC 作品标识和版权自查工具 | 本地 OCR 检查显式标识；授权后另存带标识的副本；副本写入隐式标识并独立读回；登记来源并导出 CSV；评委页盲测先封存后评分 | 线上 https://saig-25-aigc-check.netlify.app （评委页 `/judge`）；完整功能需本地 `scripts/start.sh` 后打开 http://127.0.0.1:5125/ | [观看](https://bcn0wztihsfk.feishu.cn/file/WZxXb6MuGor0lGx8AsfcW1Evneh) |

题面验收标准（见 [BRIEF.md](BRIEF.md)）和本项目的对应关系：

| 验收项（分值） | 对应功能 | 本机结果（2026-12-19，见 [测试报告](evidence/test-report.md)） |
|---|---|---|
| 导师现场给 20 张图片，判断正确 ≥18 张（40） | 批量检查 `/`、定位复核 `/works/:id/locate`、评委页盲测封存评分 | blind-20（仓库自带，开发前已入库）机器预测 20/20，位置 10/10；独立留出集 55/60；导师现场新图不预报 |
| 元数据写入后可读回（25） | 读回比对 `/works/:id/readback` | 7 个字段由独立 ExifTool 进程读回，7/7 一致，原图哈希不变 |
| 登记表可导出（20） | 作品档案 `/archive` 与导出浮层 | 导出 CSV 后再导入，n 行全部按哈希对应（E2E P11–P12） |
| 说明完整（15） | 帮助中心 `/help`、本 README、`docs/` | — |
| 红线：工具不得用于去除他人标识 | 没有去除、遮挡、覆盖标识的接口；已有标识即停止写入 | OpenAPI 中无此类路径（E2E P01） |

## 功能亮点

### 🔍 #25 AIGC 作品标识和版权自查工具

- 本地 OCR（PP-OCRv4）检测图中的“AI 生成”类显式标识，并给出九宫格位置；仓库自带的 20 张盲测图（开发前已入库）结果：TP 10、TN 10、FP 0、FN 0，位置 10/10；独立留出集 55/60（FP 0、FN 5）。
- 按 GB 45438-2025 把隐式标识要素（Label、ContentProducer、ProduceID 等）写入副本的 XMP，原图 SHA-256 不变；用独立解析器读回，各字段一致。
- 盲测先封存预测、后评分；评委手写的位置自动归一（如“居中”算作“中央”）；失败和待复核都计入分母。
- SAIG 视觉模型给第二意见：只对待复核或本地置信度低于 0.85 的图片，用户逐次确认后才上传；结果只作参考，不覆盖本地结论，并声明“检测和登记都不是法律意见”。
- 不提供任何去除或遮挡已有标识的能力。后端 unit 255、integration 40、API 133、浏览器 E2E 25 项通过；真实用例 23/23。

| | |
|---|---|
| <img src="evidence/01-batch-check.png" width="420" alt="批量检查"><br>01 批量检查：blind-20 检查完成 20/20 | <img src="evidence/03-authorized-label.png" width="420" alt="授权补标预览"><br>03 授权补标预览：字高 5.8% ≥ 5%、对比度 11.08:1 |
| <img src="evidence/04-implicit-readback.png" width="420" alt="隐式标识读回比对"><br>04 隐式标识读回：ExifTool 独立读回 7/7 | <img src="evidence/05-archive-export.png" width="420" alt="作品档案与导出"><br>05 作品档案与导出：CSV 已生成 |
| <img src="evidence/judge-blind-score.png" width="420" alt="评委页盲测封存评分"><br>评委页：先封存、后评分 | <img src="evidence/saig/ping-e2e.png" width="420" alt="SAIG 真实联通测试"><br>SAIG 真实联通测试（浏览器 → 本机后端 → SAIG） |

## 快速开始

### ⅰ. 环境要求

- macOS 或 Linux。
- Python 3.9+：`scripts/setup.sh` 用 `/usr/bin/python3` 建虚拟环境（测试报告里的版本是 3.9.6）。
- Node.js 18+：脚本会把 `$HOME/.local/node/bin` 加进 PATH，装在别处也可以。
- Perl 5：系统自带即可，ExifTool 要用。
- Google Chrome：只在端到端测试、证据截图和导出线上静态版时用。
- 首次安装要联网，用来下载 PyPI、npm 依赖和 ExifTool。之后检测、补标、写入、读回都在本机完成。

### ⅱ. 安装与启动

```bash
scripts/setup.sh    # 只需一次
scripts/start.sh
```

`setup.sh` 依次完成：

1. 建 `backend/.venv`，按 `backend/requirements.lock` 安装。
2. 下载 ExifTool 13.69 并校验 SHA-256（`scripts/fetch_exiftool.sh`）。
3. `npm ci`。
4. 没有 `backend/.env` 时从 `backend/.env.example` 复制一份。
5. 迁移 dev 数据库，预热 OCR 模型。

`start.sh` 在后台启动 API（8125）、任务 worker 和前端（5125），日志和 PID 在 `.run/`。启动后：

- 产品：<http://127.0.0.1:5125/>
- 评委页：<http://127.0.0.1:5125/judge>
- API：<http://127.0.0.1:8125/api/v1/health>、`/api/v1/ready`、`/api/v1/docs`（OpenAPI）

演示数据不需要预装。在评委页点“开始 5 分钟演示”→“一键加载样本”，会把 `docs/fixtures/blind-20.zip` 和 `authorized.png` 加载到一个隔离的演示空间（`D-XXXXXX`），产品作品库不受影响。现场演示步骤见 [docs/demo-script.md](docs/demo-script.md)。

### ⅲ. 配置模型密钥

后端变量见 `backend/.env.example`，前端变量见 `frontend/.env.example`。两个文件只有变量名和无敏感意义的示例值。要启用 SAIG，在 `backend/.env` 里填 `SAIG_BASE_URL`、`SAIG_API_KEY` 和模型名，然后重启 API。

<details>
<summary>全部 35 个环境变量</summary>

| 变量 | 用途 |
|---|---|
| `YINHE_ENV` | `dev` 或 `test`，各用独立的数据库、文件库和任务队列 |
| `YINHE_DATA_DIR`、`YINHE_DB_PATH` | 数据目录和 SQLite 文件位置（默认 `backend/.data/dev`） |
| `YINHE_FIXTURES_DIR` | 评委样本目录（默认 `docs/fixtures`） |
| `YINHE_EXIFTOOL`、`YINHE_PERL` | 独立读取器 ExifTool 和 Perl 的位置 |
| `YINHE_LABEL_FONT` | 补标用的中文字体；找不到可渲染中文的字体时需设置 |
| `YINHE_MAX_UPLOAD_BYTES`、`YINHE_MAX_PIXELS` | 单张大小上限（25 MB）和解码像素上限（4000 万） |
| `YINHE_MAX_FILES_PER_BATCH`、`YINHE_MAX_WORKS_PER_DEMO` | 每批文件数、每个演示空间作品数上限 |
| `YINHE_SESSION_RATE_PER_MIN` | 每分钟新建会话次数上限 |
| `YINHE_TEMP_TTL_SECONDS`、`YINHE_JOB_LEASE_SECONDS` | 临时文件保留时间、任务租约时长 |
| `YINHE_ALLOWED_ORIGINS` | 允许跨源访问 API 的前端地址 |
| `YINHE_ADMIN_TOKEN` | 维护接口令牌；默认为空，即关闭管理接口。令牌只以 SHA-256 存库，不写日志 |
| `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL`、`SAIG_VISION_MODEL` | SAIG 网关地址、密钥、文本模型、视觉模型（视觉模型可空，默认同文本模型） |
| `SAIG_TIMEOUT_SECONDS`、`SAIG_VISION_TIMEOUT_SECONDS` | 文本、视觉调用超时 |
| `SAIG_MAX_CONCURRENCY`、`SAIG_RATE_PER_MIN`、`SAIG_QUEUE_WAIT_SECONDS` | 并发上限、本地每分钟调用上限、并发排队等待时间 |
| `SAIG_MAX_RETRIES`、`SAIG_MAX_REPAIRS`、`SAIG_MAX_IMAGE_SIDE` | 重试次数、结构化输出修复次数、送出图片的最长边 |
| `SAIG_KEYCHAIN_SERVICE`、`SAIG_KEYCHAIN_ACCOUNT` | 只给 `scripts/start.sh` 用，从 shell 环境读取：macOS 钥匙串条目的服务名和账户名。两个都设置时才会去钥匙串取密钥，否则跳过 |
| `VITE_PORT`、`VITE_API_PROXY_TARGET`、`VITE_API_BASE` | 前端端口、开发代理的后端地址、可选的 API 绝对地址 |
| `API_PORT`、`WEB_PORT` | 只给 `scripts/start.sh` 用：API 和前端端口，默认 8125、5125 |

另有只在测试或构建时用的变量：`SAIG_REAL`（见「测试」）、`VITE_STATIC_DEMO`（见「线上演示版」）、`YINHE_ENV_FILE`、`YINHE_TEST_FAULTS`、`TEST_API_PORT`、`TEST_WEB_PORT`。

</details>

密钥只放本地 `backend/.env`。`.gitignore` 忽略所有 `.env*`（`.env.example` 除外），所以它不进 Git。密钥不进前端、日志、截图或提交；前端只调本后端，由后端调 SAIG。

如果 `backend/.env` 和环境变量里都没有 `SAIG_API_KEY`，并且同时设置了 `SAIG_KEYCHAIN_SERVICE` 和 `SAIG_KEYCHAIN_ACCOUNT`，`start.sh` 会静默读取 macOS 钥匙串里对应的一项（见 `scripts/start.sh`）。这两个变量有一个没设置，就跳过钥匙串。读不到就当作未配置，不创建钥匙串项，也不回显。SAIG 未配置时工具照常本地运行。

### ⅳ. 停止与重置

```bash
scripts/stop.sh          # 只停 start.sh 启动的进程（按 PID 文件）
scripts/reset-demo.sh    # 只删评委演示空间（kind=demo）的数据和文件；会要求输入 yes，或加 --yes
```

- 只想清本次演示空间：在评委页输入 `RESET D-XXXXXX`，再“一键加载样本”。
- 清理隔离测试数据：`rm -rf backend/.test-data frontend/test-results frontend/playwright-report`

## 测试

```bash
scripts/test-all.sh
```

依次运行：素材校验 `tests/verify.py` → 后端 pytest（unit / integration / api 三层，隔离数据目录）→ 前端类型检查与构建 → Playwright 端到端（系统 Chrome，隔离测试栈 API 9125 + worker + 前端 6125，每次清空 `backend/.test-data/e2e`）→ API 示例脚本实跑。汇总写到 `.run/test-all-summary.txt`。

最近一次结果（2026-12-19，摘自 [evidence/test-report.md](evidence/test-report.md)）：

| 层 | 通过 | 失败 | 跳过 |
|---|---|---|---|
| 素材校验 `tests/verify.py` | 1（5 屏、23 用例、素材哈希） | 0 | 0 |
| 后端 unit | 255 | 0 | 0 |
| 后端 integration（真实 SQLite、文件、worker、本地 OCR、ExifTool 子进程） | 40 | 0 | 0 |
| 后端 API 契约 | 133 | 0 | 0 |
| 前端类型检查 + 构建 | 通过 | 0 | — |
| Playwright 端到端 | 25 | 0 | 0 |
| API 示例脚本 | 通过 | 0 | — |

- 后端合计 428 个用例，三层互不重叠。
- 机器满载（load ≈ 50）时，一次全量 E2E 曾有 J03、S01 等待检测超时；负载回落后同一套用例全量重跑 25/25 通过，没有放宽任何超时。
- 默认测试从不调用 SAIG：pytest 启动时清掉所有 `SAIG_*` 变量且不读 `backend/.env`，SAIG 行为用测试内的假网关（httpx MockTransport）验证；E2E 测试栈 `scripts/test-stack.sh` 只在 `SAIG_REAL=1` 时读 `backend/.env`。

其他测试命令：

| 命令 | 做什么 | 最近结果（2026-12-19） |
|---|---|---|
| `scripts/test-real.sh` | 隔离测试栈 + 真实 OCR 和 ExifTool，跑评委页全部可自动化用例（`cases.json` 23 题）和盲测封存评分（只用本地检测）。若 `backend/.env` 配了 SAIG，再经本后端真实调用 SAIG（每次 4 次计费调用）；`SAIG_REAL=0 scripts/test-real.sh` 跳过付费部分 | 23/23；盲测 20/20 |
| `scripts/eval-detector.sh` | 独立留出集评测：用不同字体、种子和措辞合成 60 张图（`backend/tools/synth.py holdout`），只跑一次检测并输出混淆表；待复核和失败都计入分母 | 55/60（FP 0、FN 5） |
| `cd frontend && npx playwright test -c playwright.evidence.config.ts` | 重新生成 `evidence/` 里的真实应用截图 | — |

关于盲测包：`docs/fixtures/blind-20.zip` 和答案表随交接材料入库，早于全部检测代码。开发初期只目视过其中两张以确认 OCR 能运行；阈值、词表和多轮策略在开发合成集上确定，之后没有按盲测结果调参；文件名、哈希、答案表不进检测代码（`tests/test_isolation.py` 检查）。所以另做了只跑一次的独立留出集作为补充。

显式标识检测的完整数据（盲测、开发合成集、留出集）和隐式标识、登记表、SAIG 联调的细节见 [evidence/test-report.md](evidence/test-report.md)。自动化和人工验收的分界见 [docs/acceptance-matrix.md](docs/acceptance-matrix.md)。与经授权的真实平台导出图交叉验证的方法见 [docs/standards.md](docs/standards.md) §5。

## 架构与目录

前端是 React + TypeScript + Vite，只调本后端。后端是 FastAPI，只绑定 `127.0.0.1`。数据放在 SQLite（WAL）里，用编号 SQL 迁移建表；任务队列也在同一个数据库里（租约 + 心跳 + 指数退避 + 过期回收），由独立的 worker 进程执行，重启后能续跑，不需要 Redis 或 Postgres。显式标识检测在本机做 OCR；隐式标识写入新副本后，由独立的 ExifTool（Perl）进程重新打开读回。SAIG 大模型只由后端调用。

这是本地单机工具。需要多机时可换 Postgres：SQL 已避免 SQLite 专有语法以外的特性，但迁移需另写。

| | dev | test |
|---|---|---|
| 前端 | 5125 | 6125 |
| API | 8125 | 9125 |
| 数据目录（SQLite + 文件 + 任务队列） | `backend/.data/dev` | `backend/.test-data/<run>` |

```
backend/
  app/            FastAPI 应用
    routers/      接口
    detect/       OCR 检测与词表
    metadata/     PNG/JPEG 容器、XMP、ExifTool 读回
    judge/        盲测评分与用例执行
    llm/          SAIG 网关客户端、提示词、输出拦截
    worker.py     可恢复任务
  migrations/     编号 SQL 迁移（带校验和）
  tests/          pytest（-m unit / integration / api）
  tools/          合成测试集、检测评测、真实补测
frontend/
  src/            五个产品画面、导出浮层、评委页、打印报告
  e2e/            Playwright 端到端
  e2e-real/       只在 test-real 里跑的真实 SAIG 浏览器链路
  e2e-evidence/   重新生成证据截图
  static-demo/    线上静态版：导出快照、构建、扫描、线上实测
scripts/          setup / start / stop / reset-demo / test-all / test-real / test-stack /
                  eval-detector / api-examples / fetch_exiftool；video/q25.mjs 是评审视频录制脚本
docs/             依据、API、验收矩阵、清单、演示稿；原交接材料（design、fixtures、index.html）
evidence/         真实应用截图、脱敏测试报告；saig/、motion/、deploy/ 子目录
tests/verify.py   交接素材校验
netlify.toml      线上静态版的 SPA 回退与安全响应头
```

文档索引：

| 文件 | 内容 |
|---|---|
| [JUDGE.md](JUDGE.md) | 评委手册：5 分钟演示、测试素材、逐题预期、评分标准 |
| [BRIEF.md](BRIEF.md) | 题面与评分 |
| [docs/standards.md](docs/standards.md) | 标识依据、支持范围与差距 |
| [docs/api/README.md](docs/api/README.md) | API、错误码与可运行示例（OpenAPI：[docs/api/openapi.json](docs/api/openapi.json)） |
| [docs/acceptance-matrix.md](docs/acceptance-matrix.md) | 验收矩阵 |
| [docs/inventory.md](docs/inventory.md) | 控件 → 接口 → 存储 → 异常 → 测试清单 |
| [docs/demo-script.md](docs/demo-script.md) | 5 分钟现场演示稿与现场失败备用方案 |
| [docs/视频讲稿.md](docs/视频讲稿.md) | 评审视频讲稿 |
| [evidence/test-report.md](evidence/test-report.md) | 脱敏测试报告 |

## SAIG 大模型与外部服务

哪些能力调用模型、代码在哪，见上面的[真实接入 API 声明](#真实接入-api-声明)。这里补充配置、限流和出错时的细节。

**本地能力（不出本机）**：显式标识 OCR 用 rapidocr-onnxruntime 自带的 PP-OCRv4 中文检测和识别模型，CPU 推理；元数据读回用 ExifTool。补标、隐式标识写入与读回、登记导出都在本机完成。

**唯一的外部能力是可选的 SAIG 大模型**（OpenAI 兼容网关），计费，默认不调用。任务书原则不变：默认本地处理，外部上传必须经明确授权。SAIG 只做两件辅助的事，结果单独记录来源，从不覆盖本地 OCR 结论：

1. **视觉第二意见**：只对“待复核”或本地置信度低于 0.85 的作品，由用户在定位屏点“发送到 SAIG 复核”。弹窗写明会上传到外部网关、按调用计费，两项都勾选才发送。发出去的只有像素：服务端从解码后的像素重新编码，不含文件名、XMP/EXIF 等元数据和登记信息。第二意见默认关闭，按工作区开启。
2. **文字说明**：定位屏的“复核说明”只发识别片段文字、位置、置信度与状态；档案屏的“来源摘要”只发登记字段，权利人和登记人脱敏，不发联系方式和附件。支持追问，每个对话最多 6 轮。服务端会删除输出里的法律结论、服务提供者身份或编号、去除/遮挡/淡化标识类语句，并显示拦截了几句。每条说明都附“本说明由外部大模型生成，仅供人工复核参考；登记和检测不是法律意见，也不是版权确权。”

**盲测**默认只用本地检测，封存流程不变。评委在封存前明确开启并确认费用后，可以把批次（只送待复核/低置信度，或全部）送 SAIG：先用 `dryRun` 算出张数再确认；超过每分钟上限时排队等待，不当作失败。SAIG 结果作为第三套预测一起封存、单独计分；没送的按待复核计入分母，失败的按失败计入分母。本地两套成绩不受影响。

**状态**：`GET /api/v1/llm/status`、`/ready` 的 `components.llm` 和评委页都显示三种状态之一：

- 真实可用：不计费的 `GET /models` 检查（60 秒缓存，5 秒超时）或最近一次真实调用成功。配好但还没检查过时显示“已配置，尚未实测”。
- 未配置：相关按钮禁用，其余流程照常。
- 上游故障：最近一次检查或调用失败，附错误码。

**接口**：每个计费接口都要求请求体带 `"consent": {"externalUpload": true, "cost": true}`，缺了返回 403 `CONSENT_REQUIRED`。

| 接口 | 用途 | 计费 |
|---|---|---|
| `POST /api/v1/llm/ping` | 发送“只回复 SAIG OK”，返回回复、模型、耗时、上游与本机 requestId | 1 次 |
| `PUT /api/v1/settings/second-opinion` `{"enabled": true}` | 本工作区开启第二意见（默认关） | 否 |
| `POST /api/v1/second-opinions` `{"workId", "consent"}` | 单张第二意见（只限待复核/低置信度，否则 409 `NOT_ELIGIBLE`） | 1 次起（含 schema 修复） |
| `POST /api/v1/assist/review-note`、`/assist/source-summary` | 复核说明 / 来源摘要，可带 `threadId` 和 `question` 追问 | 每轮 1 次起 |
| `POST /api/v1/judge/blind/{batchId}/second-opinions` `{"scope", "dryRun"?, "consent"}` | 评委：盲测批次送第二意见（封存前，异步） | 每张 1 次起 |

**出错时**：上游 401、403 从不重试；429 按 Retry-After 重试，最多等 8 秒；5xx、超时、网络错误按退避重试。重试次数上限为 `SAIG_MAX_RETRIES`；结构化输出不合格时最多修复 `SAIG_MAX_REPAIRS` 次，仍不合格就放弃（`LLM_SCHEMA_INVALID`），不用任何未校验的内容。本地每分钟上限和并发排队超时分别返回 `LLM_LOCAL_RATE_LIMITED`、`LLM_BUSY`。SAIG 故障只影响第二意见和说明，本地检测、补标、读回、登记不受影响。每次调用都记入 `llm_calls` 表（用途、模型、状态、错误码、耗时、上游与本机 requestId），不存提示词和密钥。完整错误码见 [docs/api/README.md](docs/api/README.md)。

**切换模型**：改 `SAIG_MODEL`（文本）和 `SAIG_VISION_MODEL`（视觉）后重启 API。网关可用模型名用 `GET {SAIG_BASE_URL}/models` 查（不计费），评委页的不计费检查也会显示当前模型是否在列表里。实测时配置的是 qwen4-max（文本与视觉同用）。2026-12-19 用项目自制图（图上写“AI生成 4932”）对每个模型各调用 1 次，以下模型都能读图并准确读出文字，耗时依次为：qwen4-max 3393 ms、qwen3.8-max 2404 ms、qwen3.7-plus 3326 ms、qwen3.8-flash 3250 ms、kimi-k3.1-pro 2215 ms、glm-5.4 1639 ms。`qwen-image*`、`wan*` 是生图模型，不用于本工具。

**真实调用证据**：见 [evidence/saig/](evidence/saig/)，都是经浏览器 → 本后端 → SAIG 的真实调用，已脱敏，不含密钥。

- `ping-browser.json`：回复 “SAIG OK”，qwen4-max，1783 ms。
- `second-opinion-browser.json`：一张本地判为待复核的自制图（图上写的是易混淆的“A1生成”）。SAIG 读作“AI生成”·右下·0.90，本地结论保持待复核。这也说明模型意见只能作复核参考。
- `review-note-browser.json`：复核说明正常生成。规则拦截曾误删一句描述图像质量的话；规则已收窄，并把这句真实输出加为回归用例。
- `test-real-saig.json`、`ping-e2e.json`、`ping-e2e.png`：`scripts/test-real.sh` 的付费部分，次数见测试报告。

**代码位置**：后端 `backend/app/llm/`（`config.py` 配置、`client.py` 网关客户端、`structured.py` 结构校验与修复、`prompts.py` 提示词、`guard.py` 输出拦截、`service.py` 业务）和 `backend/app/routers/llm.py`，数据表在 `backend/migrations/0002_saig.sql`；前端 `frontend/src/components/Saig.tsx`（确认弹窗、第二意见面板、说明面板、评委页联通测试）。

**其他外部服务**：

- Netlify：只托管线上静态演示版，见下一节。
- 评审视频的旁白用豆包语音合成大模型 3.0 生成，只用于录制视频，不属于产品运行时（见 [docs/视频讲稿.md](docs/视频讲稿.md)）。

## 线上演示版

线上地址 https://saig-25-aigc-check.netlify.app 只放**静态演示版**。页面顶部固定横幅：“线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行”。它不连接任何后端或模型，线上不需要也不保存任何密钥。

- **开关**：`VITE_STATIC_DEMO=1`，只在构建静态版时设置。开了以后 `frontend/src/api.ts` 不发任何 API 请求，GET 改读 `/demo/manifest.json` 里的预置快照。上传、写入、复核、补标保存、元数据写入、导出、重测、SAIG 第二意见一律提示“演示版不可用，请本地运行”，不会假装成功。文件选择框不弹出，拖入的文件也被忽略，图片不会离开浏览器。快照导出时没有配置 SAIG，所以线上 SAIG 显示“未配置”，相关按钮禁用。本地默认构建和 `scripts/test-all.sh` 不受影响。
- **快照来源**：`cd frontend && node static-demo/export.mjs`。脚本起一套隔离的本地栈（临时数据目录、真实 OCR 和 ExifTool、不配置 SAIG），用系统 Chrome 走完评委流程：加载 blind-20、封存、隔离评分、授权补标、隐式标识写入与独立读回、来源登记、批量重测。期间页面发出的成功 GET 都被记录下来，会话令牌不记录。示例图来自仓库自带的测试卡 `docs/fixtures`。
- **快照时间**：线上快照在 2026-12-19 下午导出并部署（线上实测记录 [verify-live.json](evidence/deploy/verify-live.json)），早于之后检测词表新增“A 后接生成/合成”弱提示的那次提交（见测试报告末节）。blind-20 的成绩在这次改动前后相同，都是 20/20。
- **构建与检查**：
  - `bash frontend/static-demo/build.sh`：构建到 `frontend/dist-demo`，附 `_redirects` 和 `_headers`，CSP 设为 `connect-src 'self'`。
  - `bash frontend/static-demo/scan.sh`：用各 `.env` 的实际值，以及 127.0.0.1、localhost、模型服务域名、常见密钥格式，逐一匹配全部产物，只输出命中数，必须为 0。
  - `node frontend/static-demo/verify-live.mjs <网址>`：在 1586 和 390 两个宽度下用系统 Chrome 实测，截图存到 `evidence/deploy/`。2026-12-19 线上实测 28/28 通过（[verify-live.json](evidence/deploy/verify-live.json)）：横幅、20 张预置作品、识别框、冻结成绩 20/20、读回 7/7、写操作明确拒绝、控制台 0 报错、只请求本站。
- **部署**：只用 Netlify CLI 上传本地已构建好的目录（`netlify deploy --prod --dir frontend/dist-demo --site <站点ID>`）。不关联 GitHub、不让 Netlify 构建、不建 Functions、不设环境变量。`dist-demo/`、`static-demo/out/`、`.netlify/` 都不进仓库。

| 线上静态版可以看 | 只有本地运行才可以做 |
|---|---|
| 批量检查列表（blind-20 共 20 张的预置检测结果） | 上传新图片、批量检测、单张重试 |
| 显式标识定位：识别框、局部放大、识别文本、位置、置信度 | 人工确认 / 纠正复核 |
| 补标预览（只有默认设置这一张预置预览） | 调整补标参数、另存授权副本 |
| 读回比对表（预置的一次真实写入 + 独立读回：7/7、原图哈希不变） | 写入隐式标识、重新读回 |
| 作品档案与来源登记（联系方式已脱敏） | 新登记、上传证据、导出 CSV 并再导入 |
| 评委页：题面、评分表、冻结的盲测成绩（先封存后评分）、用例与最近一次执行结果、可打印报告 | 开演示空间、导入评委新图、封存与评分、单题实测与批量重测、下载报告 |
| 帮助中心（流程、边界、依据） | SAIG 第二意见、复核说明、来源摘要（计费，需本地配置） |

## 安全、隐私与红线

- **红线**：不提供、也没有任何接口去除、遮挡、冲掉、覆盖已有显式或隐式标识。OpenAPI 中不存在此类路径，E2E P01 会检查。补标页遇到已有标识显示“已有标识冲突”并禁用另存；源文件已有隐式标识时停止写入（409 `EXISTING_METADATA_LABEL`），不覆盖、不追加第二份。
- **原图永不修改**：原文件只读保存，补标和写入只生成新副本；原地改图接口 `PUT /api/v1/works/{id}/file` 返回 403 `IN_PLACE_FORBIDDEN`。补标和写入都要先确认权利与授权，否则返回 403 `RIGHTS_NOT_CONFIRMED`。
- **不虚构身份**：本工具不是生成合成服务提供者，没有接入编码登记系统。测试和演示用的提供者编码都是明显的测试值（`TEST-UNREGISTERED-*`），合规状态恒为“未核验”，不输出“已合规”。
- **密钥**：只在本地 `backend/.env`（Git 忽略），`.env.example` 里只有变量名；不进前端、日志、截图、报告或提交。管理令牌只以 SHA-256 存库。线上静态版不含任何密钥，构建产物经 `scan.sh` 扫描。`start.sh` 的钥匙串回退只在设置了 `SAIG_KEYCHAIN_SERVICE` 和 `SAIG_KEYCHAIN_ACCOUNT` 时才启用，脚本里不写任何账户名。
- **个人信息**：登记表里联系方式只存脱敏后的值；导出 CSV 不含手机号，带 UTF-8 BOM，以 `=`、`+`、`-`、`@` 等开头的单元格加前缀 `'` 防公式注入。送 SAIG 的图片只含重新编码的像素，登记字段先脱敏。
- **上传防护**：按文件魔数只接受 PNG、JPEG、WebP；单张 ≤ 25 MB、≤ 4000 万像素，解压炸弹按错误处理；所有解码只允许 Pillow 的 PNG、JPEG、WebP 三个解码器（`backend/app/imaging.py` 的 `open_image`）。
- **只在本机**：API 和开发服务器只绑定 `127.0.0.1`。完整版不部署，线上只有静态演示版。
- **演示数据**：`docs/fixtures` 里的几何卡是程序合成的测试数据，标识是测试变量，不是检测或合规结论。真实应用截图和测试报告已脱敏，不含令牌、密钥和真实个人信息。
- 公开仓库请勿提交环境密钥、真实报名记录、私有文档或评委上传的样本。

## 依赖与许可

全部免费、开源，本地运行。

| 依赖 | 版本 | 来源 | 许可 | 体积 | 用途 |
|---|---|---|---|---|---|
| rapidocr-onnxruntime（含 PP-OCRv4 中文检测/识别 ONNX 模型） | 1.4.4 | PyPI | Apache-2.0 | 16 MB（模型约 16 MB） | 显式标识 OCR |
| onnxruntime | 1.19.2 | PyPI | MIT | 60 MB | 模型推理（CPU） |
| opencv-python | 见 lock | PyPI | Apache-2.0 | 66 MB | 预处理（CLAHE 等） |
| Pillow / numpy | 11.3.0 / 2.0.2 | PyPI | MIT-CMU / BSD | 13 MB / 20 MB | 解码、像素比对 |
| FastAPI / uvicorn / pydantic / python-multipart | 见 lock | PyPI | MIT / BSD | < 5 MB | API |
| ExifTool | 13.69 | exiftool.org（失败时用 SourceForge），SHA-256 校验 | Perl Artistic / GPL | 解压后 21 MB | 独立元数据读取器（独立 Perl 进程） |
| React / react-router-dom / lucide-react / Vite / TypeScript | 见 package-lock.json | npm | MIT；lucide-react 为 ISC；TypeScript 为 Apache-2.0 | node_modules 129 MB | 前端 |
| `@playwright/test` | 1.66.1 | npm | Apache-2.0 | 随 node_modules | 端到端（用系统 Chrome，不另下浏览器） |
| three（+ `@types/three`，仅类型） | 0.187.0 | npm | MIT | node_modules 23 MB；按需加载块 `fx-three-*.js` 514.9 kB（gzip 128.0 kB），主包只增 5.3 kB（gzip 2.5 kB） | 识别扫描和读回流动的轻量动效（见附录） |

Python 虚拟环境共约 250 MB。精确版本见 `backend/requirements.lock` 和 `frontend/package-lock.json`。

### 依赖安全审计（2026-12-19）

审计方式：前端 `cd frontend && npm audit`；后端 `pip-audit --path backend/.venv/lib/python3.9/site-packages`（pip-audit 2.9.0 装在仓库外的临时虚拟环境里，不是本项目依赖）。

**结论：没有可用的兼容补丁或小版本升级，本次未升级任何依赖**。前端 vite 5.4.21、react-router / react-router-dom 6.30.6 已是各自主版本线的最新版，修复只在 vite ≥ 6.4.6 和 react-router ≥ 7.18.3。后端运行时依赖都已是 Python 3.9.6 能装的最新版，所有修复都要求 Python ≥ 3.10 并伴随主版本升级；升级 Python 属于系统级安装，需要另行授权。本次只做了兼容加固，即上面说的解码器白名单；单元测试 `test_only_png_jpeg_webp_decoders_are_reachable` 同时检查“其他格式被拒”和“应用代码里没有别处直接调用 `Image.open`”。

<details>
<summary>逐项公告与适用性分析</summary>

| 包 | 版本 | 级别 | 公告要点 | 为什么不影响本地演示 / 为什么暂不升级 |
|---|---|---|---|---|
| vite | 5.4.21 | 严重 | 开发服务器暴露到网络时远程代码执行（GHSA-p4f5）、`.map` 路径穿越、`server.fs.allow` 绕过；自定义中间件模式跨源执行脚本；launch-editor（仅 WSL）；另有两项只影响 Windows | 前三项都要求用 `--host` 或 `server.host` 把开发服务器暴露到网络；本项目 `vite.config.ts` 和 `scripts/start.sh` 只绑定 `127.0.0.1`，appType 为默认 spa，运行在 macOS。修复需 vite 6.4.6+（主版本） |
| esbuild（经 vite） | 0.21.5 | 中 | `esbuild serve` 开发服务器 CORS 放开 | Vite 只用 esbuild 转译和打包，不用它的 serve |
| react-router / react-router-dom | 6.30.6 | 高 / 中 | `<Link>`、`useNavigate` 反斜杠开放重定向；`redirect()` 制表符绕过；SSR 水合构造器注入；`matchPath` 正则拒绝服务 | 纯客户端 BrowserRouter，没有 SSR、数据路由或 `redirect()`；跳转目标都是常量或服务端生成的 ID，没有用户提供的路径；正则拒绝服务只影响打开构造链接的那个标签页。修复需 7.18.3+（主版本，API 变化） |
| Pillow | 11.3.0 | 59 条（多为内存安全、拒绝服务） | 绝大多数在本项目不用的解码器或接口：PSD、TIFF/libtiff、PDF、EPS、GIF、BMP、TGA、FITS、JPEG 2000、MSP、MIC、SPIDER、XBM、WMF、PCF/BDF 字体、ImageCms、秩滤波、ImageMorph、Arrow、TarIO、Windows 专属 | 只放行 PNG/JPEG/WebP 解码器。仍在路径上的是 EXIF 解析拒绝服务（PYSEC-2026-4342、GHSA-wqgw-9xfh-qf2g）和授权补标另存 JPEG 时带源 ICC 与注释可能触发的写缓冲溢出（GHSA-g7cr-3p24-7wf7），只能由操作者本人在本机导入的文件触发。修复需 Pillow 12.3/13.0（Python ≥ 3.10） |
| starlette（经 FastAPI 0.128.8） | 0.49.3 | 5 条 | Host 头重建 URL、请求路径校验、表单字段上限、StaticFiles（Windows）SSRF、HTTPEndpoint 方法分发 | API 只绑定 `127.0.0.1`；没有基于 `request.url` 的重定向（日志只记路径）；不用 StaticFiles 和 HTTPEndpoint。修复需 starlette 1.x（Python ≥ 3.10，并升级 FastAPI） |
| python-multipart | 0.0.20 | 6 条 | 非默认 `UPLOAD_DIR` 配合 `UPLOAD_KEEP_FILENAME` 时的路径穿越；解析拒绝服务；urlencoded 分隔符 | 不用那两个配置，上传有大小上限，只在本机。修复版本要求 Python ≥ 3.10 |
| anyio | 4.12.1 | 2 条 | `connect_tcp()` 国际化域名 TLS 校验；进程池 stderr 管道 | SAIG 主机名是 ASCII，httpx 同步客户端不走 anyio 的 `connect_tcp`；不用 anyio 进程池。修复版本要求 Python ≥ 3.10 |
| python-dotenv（经 uvicorn[standard]） | 1.2.1 | 1 条 | `set_key()` / `unset_key()` | 本项目用自己的读取函数，从不写 .env |
| pytest | 8.4.2 | 1 条 | `/tmp/pytest-of-{user}` 本机拒绝服务 | 只在测试中使用，单用户本机 |
| pip / setuptools | 26.0.1 / 58.0.4 | 4 / 5 条 | 安装期工具（下载、解包、索引页面） | 不是运行时依赖，只从 PyPI 安装 lock 中钉死的版本。setuptools 修复需 65–84（主版本） |

</details>

根本修复路径：把后端改到 Python 3.11 或 3.12（系统级安装，需授权），再升级 Pillow 13、FastAPI/starlette 1.x 等；前端另行升级 vite 6.4.6+ 和 react-router 7.18.3+。每一步都要跑完整回归。

## 已知限制

- 小字号、半透明、低对比或贴在高频纹理上的标识可能漏检，显示为“未检出”，可人工复核纠正。独立留出集 60 张漏检 5 张，文字框高约为最短边的 3.9%–6.1%（其中 4 张低于 GB 45438-2025 5.2 的 5% 下限）；两套合成集都没有误报。
- blind-20 盲测包和答案表在开发前就随交接材料入库，不是开发期间完全未见的数据；它的 20/20 应和只跑一次的独立留出集（55/60）一起看。导师现场新图才是真正的盲测。
- 只支持 PNG、JPEG 写入隐式标识；WebP 只检测不写入（`UNSUPPORTED_FORMAT`）。JPEG 的 XMP 包 ≤ 65 533 字节，需要扩展 XMP 时停止写入并说明。GIF、TIFF、HEIC 和音视频、文本不支持上传。
- 服务提供者编码真伪无法核验：没有公开登记查询接口，也没有真实提供者凭据，合规状态恒为“未核验”。
- 没有用经授权的真实平台导出图交叉验证（阻塞，需授权样本）；补测方法见 [docs/standards.md](docs/standards.md) §5。
- 数字水印、音视频、文本、虚拟场景标识超出本题范围，未实现。
- 单机 SQLite 任务队列；多机部署要换数据库。
- SAIG 是外部计费服务：网关故障、限流或模型变更时，第二意见与说明不可用（如实显示错误码）。模型意见可能出错（实测把易混淆的“A1生成”读成“AI生成”），只作复核参考。
- 第二意见只对“待复核”或低置信度作品开放，“未检出”不能送审。blind-20 本地 10 张高置信已检出、10 张未检出、待复核 0 张，所以演示集里没有能送第二意见的图；真实调用示例用的是一张易混淆的自制图（见 [second-opinion-browser.json](evidence/saig/second-opinion-browser.json)）。
- 已知依赖安全公告暂无兼容修复，见「依赖安全审计」。
- 线上静态版只能看预置数据，不能上传或写入，也不调用模型。
- 导师现场新图的正确率不预报；与设计稿的逐屏视觉比对是人工项，见 [docs/acceptance-matrix.md](docs/acceptance-matrix.md)。

### 有意不做

以下几项是刻意不做，不是遗漏：

- **去除、遮挡或覆盖已有标识**：没有这类接口，OpenAPI 里也没有（E2E P01 检查）；已有标识时停止补标和写入。
- **修改原图**：原图只读，补标和写入只生成新副本；原地改图接口返回 403 `IN_PLACE_FORBIDDEN`。
- **给出合规结论**：没有接入编码登记系统，提供者编码只用 `TEST-UNREGISTERED-*` 测试值，合规状态恒为“未核验”，不输出“已合规”。
- **默认把图片发到外部**：SAIG 默认关闭，“未检出”的作品不送审；送出去的只有重新编码的像素，不含文件名、元数据和登记信息。
- **部署完整版**：API 只绑定 `127.0.0.1`，线上只放不连后端的静态快照。

## 鸣谢

- [马善政毛笔楷书 Ma Shan Zheng](https://github.com/googlefonts/mashanzheng)：本页题图和预览卡标题用字，SIL Open Font License 1.1。
- [思源黑体 Noto Sans SC](https://github.com/notofonts/noto-cjk)：本页题图和预览卡正文用字，SIL Open Font License 1.1。
- [rapidocr-onnxruntime](https://pypi.org/project/rapidocr-onnxruntime/) 和它自带的 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) PP-OCRv4 模型：本机显式标识识别。
- [ExifTool](https://exiftool.org/)：独立读回隐式标识。
- 《人工智能生成合成内容标识办法》和 GB 45438-2025：标识依据，见 [docs/standards.md](docs/standards.md)。
- SAIG 黑客松提供的大模型接口（qwen4-max）。
- ONNX Runtime、OpenCV、Pillow、FastAPI、React、Vite、three.js、Playwright 等开源项目，见「依赖与许可」。

## 附录

### 设计交接（原材料，保留）

[画框、尺寸与跳转关系 JSON](figma-map.json) 只含本题节点；Figma 画布和交互原型链接见 [JUDGE.md](JUDGE.md) 顶部。精修设计图 `docs/design/01.png`–`05.png` 是 AI 生成的视觉参考，不是程序截图；真实应用截图在 `evidence/`。

| 主画面 | 设计图 | 产品路由 | 真实应用截图 |
|---|---|---|---|
| 01 批量检查 | [01.png](docs/design/01.png) | `/` | [01-batch-check.png](evidence/01-batch-check.png) |
| 02 显式标识定位 | [02.png](docs/design/02.png) | `/works/:id/locate` | [02-locate-label.png](evidence/02-locate-label.png) |
| 03 授权补标预览 | [03.png](docs/design/03.png) | `/works/:id/label` | [03-authorized-label.png](evidence/03-authorized-label.png) |
| 04 隐式标识读回比对 | [04.png](docs/design/04.png) | `/works/:id/readback` | [04-implicit-readback.png](evidence/04-implicit-readback.png) |
| 05 作品档案与导出 | [05.png](docs/design/05.png) | `/archive`（导出浮层） | [05-archive-export.png](evidence/05-archive-export.png) |
| 评委页 | — | `/judge`、`/judge/report` | [judge-blind-score.png](evidence/judge-blind-score.png) |

离线评审页 `docs/index.html` 保留可用，它不是产品，也不收集评审数据。预览：`python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8080/ ，或直接打开 `docs/index.html`。素材校验：`python3 tests/verify.py`。

### 动效（three.js 装饰层）

只在两处，轻量：

- 定位屏：图片载入、检测进行中时，原图上有一道翡翠绿扫描带扫过；选中别的识别框时，400% 放大框里也会扫一下。
- 读回屏：写入副本或重新读回进行中时，“写入副本 → 重新打开副本 → 读取元数据”之间的连线上有流动的小点。

识别框、表格和文字始终在最上层，不透明度很低，不做大屏式装饰，也不把检测包装成版权确权。

- 按需加载：只有这两个页面、浏览器支持 WebGL、且没开“减少动态效果”时，才动态 `import()` 一个只含 6 个 three 类的小块（`frontend/src/components/fx-three.ts`）。列表页、评委页不加载。
- 静态兜底：没有 WebGL、three 加载失败或系统设为减少动态效果时，换成静态描边（扫描）或虚线（流动），不下载 three。
- 不打扰操作：图层是 `pointer-events: none`、`aria-hidden`，没有 tabindex，识别框在它之上，点击与键盘焦点都不受影响。
- 省资源：页面隐藏或图层滚出视口时暂停渲染；动画结束后停掉循环；卸载时释放 geometry、material、renderer 并主动丢弃 WebGL 上下文。
- 不进成果：动效只是界面上的兄弟 DOM 层，不进入任何副本、导出、报告或元数据；补标与写入都在服务端对原始像素完成，打印样式也隐藏它。
- 测试：E2E M01–M04、P05–P07 内的 M05，以及 R01（1440/1280/390/375/320 零横向溢出、零控制台错误）。截图：[locate-scan.png](evidence/motion/locate-scan.png)、[locate-reduced-motion.png](evidence/motion/locate-reduced-motion.png)、[readback-flow.png](evidence/motion/readback-flow.png)。

### 评审视频与开发入口

- 评审视频由 `scripts/video/q25.mjs` 录制（真实后端 + 本地 OCR + 真实 ExifTool + 真实 Chrome），讲稿见 [docs/视频讲稿.md](docs/视频讲稿.md)。成片不进仓库，在线观看见「赛题对应」。
- 开发任务书：[CLAUDE.md](CLAUDE.md)（本题独立任务）、[COORDINATOR.md](COORDINATOR.md)（四项目总调度提示词）。
