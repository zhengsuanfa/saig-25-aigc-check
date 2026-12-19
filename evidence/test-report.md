# 印核 · 测试报告（脱敏）

> 本报告只记录本机实际运行的结果。导师现场的新图片是真正的盲测，本报告**不预报**其正确率。
> 脱敏：报告与截图不含令牌、密钥、真实个人信息；联系方式类字段在导出中已脱敏；测试使用的提供者编码均为明显的测试值（`TEST-UNREGISTERED-*`）。

## 环境

| 项 | 值 |
|---|---|
| 日期 | 2026-12-19（北京时间） |
| 分支 / 提交 | `feat/saig-25`，即包含本报告的提交（`git log -1 -- evidence/test-report.md`）；各项均在该提交的工作树上实跑 |
| 机器 | Apple M4，macOS 27.0（arm64） |
| Python / Node / Chrome | 3.9.6 / 22.23.5 / Google Chrome 159.0.8154.110（Playwright `channel: chrome`） |
| OCR | rapidocr-onnxruntime 1.4.4，PP-OCRv4 det+rec（ch），CPU 本地推理 |
| 独立读取器 | ExifTool 13.69（独立 Perl 进程） |
| 数据隔离 | dev：`backend/.data/dev`（5125/8125）；测试：pytest 每次新建 `backend/.test-data/pytest-*`，E2E 每次清空 `backend/.test-data/e2e`（6125/9125） |
| 外部服务 | SAIG 大模型（可选、计费、默认不调用）：`llm.markyin.com`，文本与视觉模型均为 qwen4-max；密钥只在 `backend/.env`（git 忽略），不进前端、日志、截图或本报告 |

## 分层结果（`scripts/test-all.sh`）

| 层 | 命令 | 通过 | 失败 | 跳过 | 阻塞 | 用时 |
|---|---|---|---|---|---|---|
| 素材校验 | `python3 tests/verify.py` | 1（5 屏、23 用例、素材哈希） | 0 | 0 | 0 | < 1 s |
| 后端 unit | `cd backend && .venv/bin/python -m pytest -m unit` | 255 | 0 | 0 | 0 | 1.3 s |
| 后端 integration（真实 SQLite + 文件 + worker + 本地 OCR + ExifTool 子进程） | `… -m integration` | 40 | 0 | 0 | 0 | 72.7 s |
| 后端 API 契约（TestClient） | `… -m api` | 133 | 0 | 0 | 0 | 74.2 s |
| 前端类型检查 + 构建 | `npx tsc --noEmit && npx vite build` | 通过 | 0 | — | — | — |
| Playwright 端到端（系统 Chrome，真实点击、上传、下载后解析） | `cd frontend && npx playwright test` | 25 | 0 | 0 | 0 | 2.0 min |
| API 示例脚本（新隔离栈上实跑） | `scripts/api-examples.sh` | 通过 | 0 | — | — | — |

后端合计 428 个用例（255 + 40 + 133），三层互不重叠；全部未跳过。其中 SAIG 相关 unit 29、api 13 用测试内的假网关（httpx MockTransport），默认测试从不调用付费 API。E2E 25 个 = 原 18 个 + S01–S02（SAIG 未配置的如实显示、确认弹窗未勾选或取消时不发送）+ M01–M04（动效：懒加载、WebGL 路径、减少动态效果与无 WebGL 兜底、隐藏暂停、点击与焦点不受影响、离开释放；M05 在 P05–P07 内）。E2E 每个用例自动记录浏览器 console error、pageerror、失败或 5xx 的 API 请求，出现非预期项即判失败；故意触发的 4xx（如未授权写入）在各用例内逐条声明。；另加 J06b（盲测包里 02.png 与 authorized.png 字节相同，评委页演示入口按上传条目而不是文件名定位作品）。2026-12-19 录评审视频时发现该入口落空并修复；机器满载（load ≈ 50）时一次全量 E2E 曾有 J03、S01 等待检测超时，负载回落后同一套用例全量重跑 25/25 通过，未放宽任何超时

自动化与人工的分界：上表全部为自动执行。视觉与设计稿比对、导师现场盲测、真实平台样本交叉验证属于人工或阻塞项，见 [docs/acceptance-matrix.md](../docs/acceptance-matrix.md)。

## 显式标识检测

| 数据集 | 用途 | 数量 | 正确 | TP | TN | FP | FN | 待复核 | 失败 | 位置正确 |
|---|---|---|---|---|---|---|---|---|---|---|
| blind-20（题方盲测包，经评委页导入 → 封存 → 隔离评分，E2E J03–J05） | 题面验收 | 20 | **20/20** | 10 | 10 | 0 | 0 | 0 | 0 | 10/10 |
| blind-20（pytest `test_blind20.py`，同一路径） | 回归 | 20 | 20/20 | 10 | 10 | 0 | 0 | 0 | 0 | 10/10 |
| 开发合成集（`tools/synth.py dev`，种子 1000+） | 开发期自查 | 60 | 56/60 | 25 | 31 | 0 | 4 | 0 | 0 | 25/25 |
| 独立留出集（`scripts/eval-detector.sh`：不同字体、种子 9000+、不同措辞；只跑一次，未据此调参） | 独立评测 | 60 | **55/60** | 28 | 27 | 0 | 5 | 0 | 0 | 28/28 |

- 待复核与失败一律计入分母。
- 留出集 5 张漏检：文字框高约为最短边的 3.9%–6.1%（其中 4 张低于 GB 45438-2025 5.2 规定的 5% 下限），样式为半透明、低对比或细字。两套合成集都没有误报。
- 盲测过程：开发初期只目视过 01.png、03.png 两张以确认 OCR 可运行；阈值、词表与多轮策略在开发合成集上确定，之后没有按盲测结果调整任何参数。文件名、哈希、答案表不进入检测代码（`tests/test_isolation.py` 静态检查 + 子进程导入检查）。
- 机器预测与人工复核分开封存、分开报告；本次盲测运行中没有人工纠正，所以两份报告相同。
- 位置比对：评委手写答案表的位置写法（居中、中间、正中、中心、center、middle、左上角、top-left、顶部居中 等）在评分端按九宫格归一后再比对；封存的预测不变；无法识别或互相矛盾的写法（如“左右”）不归一，只与自身相同，不会被算作正确。读数和原文同时显示在评分表里（pytest `test_scorer_normalizes_hand_written_locations` 等 4 项，`test_uploaded_key_with_hand_written_locations_is_normalized` 用“居中”“左上角”答案表对真实检测结果评分）。

## 隐式标识写入与读回

- 7 个字段（Label、ContentProducer、ProduceID、ReservedCode1、ContentPropagator、PropagateID、ReservedCode2）写入 PNG iTXt / JPEG APP1 中的 XMP `TC260:AIGC`。关闭文件后由独立 ExifTool 进程重新打开读取，逐字段一致：pytest `test_readback_by_independent_process_matches_all_7_fields`、E2E P06（页面 7/7），E2E P07 再对**下载得到的文件**另起 ExifTool 进程解析。
- 原图哈希写入前后相同；副本像素与源一致；源文件其他元数据（tEXt、`dc:title`、Exif）保留；第二次写入被拒（409 EXISTING_METADATA_LABEL，UI 与 API 均覆盖）；篡改副本报告为逐字段不一致。
- 传播方要素：`ContentPropagator`、`PropagateID` 留空时按 GB 45438-2025 附录 E b) 注 1（生成方首次写入时传播方要素与生成方一致）取操作者填写的 `ContentProducer`、`ProduceID`；6.1 a) 要求 5 个要素齐全，所以不留空。写入前界面显示“将同时写为传播方”，响应与副本记录 `propagationFilled` 列出字段、来源与依据，读回表逐行注明；显式填写不同值时照写，并在合规说明中提示与注 1 不一致（pytest `test_empty_propagation_elements_are_filled_from_producer_and_reported`、`test_propagation_fill_reports_what_was_copied_and_the_clause`，E2E P05–P07）。
- 合规状态恒为“未核验”：没有真实提供者编码与登记查询途径。

## 登记表

E2E P11–P12：在页面登记来源、上传凭据 PDF，导出 CSV 并下载真实文件后解析：UTF-8 BOM；`=HYPERLINK(...)` 被加前缀 `'`；手机号不出现在文件中；凭据文件名与 SHA-256 在列内。重新导入 n 行全部按哈希对应；把“登记人”清空后再导入，问题定位到行与列。

## 真实引擎补测（`scripts/test-real.sh`）

隔离测试栈（API 9125 + worker，`YINHE_ENV=test`，新数据目录），真实 OCR 模型与真实 ExifTool，新建评委演示空间后：

- cases.json 全部 23 个可自动化用例真实执行：**通过 23、未通过 0、阻塞 0、待人工 0、未测 0**（43.4 s）。25-01..25-20 每题单独上传、异步检测、再与预期比对；25-21 授权补标与红线；25-22 写入、独立读回、二次写入与损坏文件拒绝；25-23 登记导出与再导入。
- blind-20 一键加载 → 检测 → 封存（预测与原图哈希）→ 隔离评分：机器预测 **20/20**（TP 10、TN 10、FP 0、FN 0、待复核 0、失败 0，位置 10/10）；人工纠正后 20/20（本次无人工纠正）。
- 盲测封存只用本地检测（未请求 SAIG），接入 SAIG 后成绩不回退。
- 退出码 0。命令：`scripts/test-real.sh`，输出存 `.run/test-real.txt`。

## SAIG 大模型真实联调（计费）

真实、测试、未配置三种状态严格区分：

- **默认测试**：`test-all` 不加载密钥，SAIG 在 API 中显示为“未配置”，行为用假网关测试。
- **真实联调**：只在 `scripts/test-real.sh`（`SAIG_REAL=1`）中进行，经本后端调用真实网关。
- **沙箱**：网关没有提供沙箱环境，所以真实联调就是计费调用，调用次数逐项列在下面。

| 项 | 路径 | 结果 | 计费调用 |
|---|---|---|---|
| 不计费检查 | 后端 `GET /models` | 真实可用，qwen4-max 在列表中 | 0 |
| 联通测试 | `tools/saig_real.py` → `POST /api/v1/llm/ping` | 回复 “SAIG OK”，2099 ms，1 次尝试 | 1 |
| 视觉第二意见 | `POST /api/v1/second-opinions`（自制图，右下“A1生成”，本地判为待复核，置信度 0.5493） | ok：SAIG 读作“AI生成”·右下·0.97，3346 ms；本地状态仍为待复核 | 1 |
| 复核说明 | `POST /api/v1/assist/review-note` | ok：结构化输出一次通过，附免责声明 | 1 |
| 浏览器真实链路 | Playwright 系统 Chrome：评委页 → 勾选两项确认 → `/api/v1/llm/ping` → SAIG | 回复 “SAIG OK”，页面状态“真实可用”，控制台零错误，页面不含密钥 | 1 |

`scripts/test-real.sh` 每次运行计 4 次计费调用和 1 次不计费调用，证据在 [saig/test-real-saig.json](saig/test-real-saig.json)、[saig/ping-e2e.json](saig/ping-e2e.json)、[saig/ping-e2e.png](saig/ping-e2e.png)。

另外在 dev 栈的浏览器里手动实测了 3 次（[ping-browser.json](saig/ping-browser.json)、[second-opinion-browser.json](saig/second-opinion-browser.json)、[review-note-browser.json](saig/review-note-browser.json)），开发时还为确认哪些模型能读图做了 6 次计费探测。本日累计计费调用 21 次：6 + 3 + 三次 test-real 各 4。

实测发现并已处理的问题：输出拦截规则把一句只描述图像质量的话（含“遮挡或水印叠加”）当成去除标识的建议删掉了。规则已收窄为“以标识为宾语的去除/遮挡动作”，这句真实输出加为回归用例；去除、遮挡、淡化标识的建议仍会被删除。

## 动效（three.js 0.187.0，MIT）

- 构建：主包 299.4 kB → 304.7 kB（gzip 93.9 → 96.4 kB）。three 只在按需加载块 `fx-three-*.js` 里：514.9 kB，gzip 128.0 kB。只有定位页、读回页在支持 WebGL 且没开减少动态效果时才下载。
- 截图（1586×992，隔离测试栈）：[motion/locate-scan.png](motion/locate-scan.png)（扫描带扫过原图，识别框清晰可见）、[motion/locate-reduced-motion.png](motion/locate-reduced-motion.png)（减少动态效果：静态描边，不下载 three）、[motion/readback-flow.png](motion/readback-flow.png)（重新读回时步骤连线上的流动点）。

## 证据截图（真实应用，隔离测试栈，1586×992）

| 文件 | 画面 |
|---|---|
| [01-batch-check.png](01-batch-check.png) | 01 批量检查：评委演示空间，blind-20 检查完成 20/20 |
| [02-locate-label.png](02-locate-label.png) | 02 显式标识定位：识别框、局部放大 400%、置信度、复核 |
| [03-authorized-label.png](03-authorized-label.png) | 03 授权补标预览：字高 5.8% ≥ 5%、对比度 11.08:1、授权确认 |
| [04-implicit-readback.png](04-implicit-readback.png) | 04 隐式标识读回：7/7 字段由 ExifTool 独立读回一致、原图不变、合规状态未核验 |
| [05-archive-export.png](05-archive-export.png) | 05 作品档案与导出浮层：CSV 已生成、未登记作品提示 |
| [judge-blind-score.png](judge-blind-score.png) | 补充：评委页封存后评分 |

截图由 `cd frontend && npx playwright test -c playwright.evidence.config.ts` 重新生成；设计参考图仍在 `docs/design/`，未被覆盖。

## 已知限制与风险

- 小字号、半透明、低对比或贴在高频纹理上的标识可能漏检（显示为“未检出”，可人工复核纠正）。
- 只支持 PNG / JPEG 写入隐式标识；WebP 只检测不写入。
- 服务提供者编码无法核验；未用经授权的真实平台导出图交叉验证（阻塞，需授权样本）。
- 单机 SQLite 任务队列；多机部署需换数据库（本题不部署）。
- SAIG 是外部计费服务：网关故障、限流或模型变更时，第二意见与说明不可用（如实显示错误码）。本地检测、补标、读回、登记不受影响。模型意见可能出错（实测把易混淆的“A1生成”读成“AI生成”），只作复核参考。
- 依赖审计（`npm audit`、`pip-audit`）：
  - 前端 4 项：vite 严重、react-router 高、react-router-dom 与 esbuild 中。
  - 后端：Pillow 11.3.0 共 59 条；starlette、python-multipart、anyio、python-dotenv、pytest、pip、setuptools 另有若干条。
  - 这些都在接入 three 之前已存在。没有兼容的补丁或小版本可升级：前端修复需要主版本升级，后端修复需要 Python ≥ 3.10。逐项适用性分析见 README“依赖安全审计”。
  - 本次只做兼容加固：解码器白名单，只允许 PNG、JPEG、WebP。开发服务器和 API 只绑定 127.0.0.1，不部署。

### 2026-12-19 追加：现场新图发现的漏检与修复

- 现场用随机种子 226469102 新生成 4 张从未参与开发的图，在产品页上传检测。
  - 「AI-generated」（左上）、「人工智能合成」（左上）都检出，位置正确。
  - 文件名带「AI生成」但画面无标识的图判为未检出，说明判定不看文件名。
  - 「由AI生成」半透明白字压在亮窗格上的图被漏检：OCR 读成「申A生成」，细竖笔的 I 被吞掉。
- 修复：词表新增 `dropped_I` 弱提示。孤立大写 A 后面紧跟「生成 / 合成」时进入待复核，不会自动判为有标识。阈值不变，不针对任何具体图片。新增 2 个正例和 4 个反例单元测试（如「PLAN A生成」「DATA合成」不触发）。
- 修复后该图为「待复核 · 右下」，识别框落在标识上。
- 回归：test-all 全部层通过（unit 255、integration 40、api 133、构建、E2E 25/25、API 示例）。独立留出集 55/60，TP 28、TN 27、误报 0、漏检 5，与修复前一致。

