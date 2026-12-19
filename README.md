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

真实引擎补测：起一套隔离测试栈，用真实 OCR 与 ExifTool 跑评委页全部可自动化用例（cases.json 23 题）、盲测封存评分，并打印每题判定。本题没有付费或外部服务；如需与经授权的真实平台导出图交叉验证，见 docs/standards.md §5。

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
| `frontend/e2e` | Playwright 端到端 |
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

Python 虚拟环境共约 250 MB。没有调用任何付费 API、没有外部上传；OCR 与读回全部在本机完成。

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
