# 印核 API v1 参考

- 前缀：除 `/judge` 页面外，所有接口以 `/api/v1` 开头；OpenAPI 原文：[openapi.json](openapi.json)，运行时 `GET http://127.0.0.1:8125/api/v1/openapi.json`，交互文档 `/api/v1/docs`。
- 认证：`POST /api/v1/sessions` 取得 Bearer 令牌（`role`: `operator` 产品工作区 / `judge` 隔离演示空间）；管理接口需环境变量 `YINHE_ADMIN_TOKEN` 对应的令牌。资源按工作区归属检查，不属于当前工作区一律 404。
- 每个响应带 `X-Request-Id`、`X-Response-Time-Ms`；下载带 `Content-Disposition`、`Content-Type`、`X-Content-SHA256`。
- 写操作支持 `Idempotency-Key`：同键同请求重放原响应（`Idempotent-Replay: true`），同键不同请求 409 IDEMPOTENCY_MISMATCH。
- 错误格式：`{"error": {"code", "message", "requestId", "details"}}`。

## 接口

| 方法 | 路径 | 说明 | 认证 |
|---|---|---|---|
| GET | `/api/v1/health` | 存活检查 | 公开 |
| GET | `/api/v1/ready` | 就绪检查（数据库迁移、存储、OCR 模型、独立读取器、worker） | 公开 |
| GET | `/api/v1/errors` | 错误码清单 | 公开 |
| POST | `/api/v1/sessions` | 创建会话（产品工作区或隔离的评委演示空间），令牌只返回一次 | 公开 |
| GET | `/api/v1/sessions/me` | 当前会话 | 会话 |
| POST | `/api/v1/admin/purge-temp` | 清理过期临时文件（管理令牌） | 管理 |
| GET | `/api/v1/admin/workspaces` | 工作区列表（管理令牌） | 管理 |
| GET | `/api/v1/batches` | List Batches | 会话 |
| POST | `/api/v1/batches` | 上传一张或多张作品，建批次并异步检测（按原文件 SHA-256 去重） | 会话 |
| POST | `/api/v1/works` | 上传单件作品（同 /batches，单文件） | 会话 |
| GET | `/api/v1/works` | 作品列表（含最新检测、复核、隐式标识、来源登记摘要） | 会话 |
| GET | `/api/v1/batches/{batch_id}` | 批次进度 | 会话 |
| POST | `/api/v1/batches/{batch_id}/cancel` | 取消批次中尚未完成的任务 | 会话 |
| GET | `/api/v1/works/{work_id}` | Get Work | 会话 |
| GET | `/api/v1/works/{work_id}/file` | 原图真实字节（只读） | 会话 |
| PUT | `/api/v1/works/{work_id}/file` | 拒绝：原图不可原地修改 | 会话 |
| GET | `/api/v1/jobs/{job_id}` | 任务状态 | 会话 |
| POST | `/api/v1/jobs/{job_id}/cancel` | Cancel Job | 会话 |
| POST | `/api/v1/jobs/{job_id}/retry` | 对失败或已取消的任务重试（新建任务） | 会话 |
| POST | `/api/v1/detections` | 重新检测（异步，返回任务） | 会话 |
| GET | `/api/v1/detections` | List Detections | 会话 |
| GET | `/api/v1/detections/{det_id}` | Get Detection | 会话 |
| POST | `/api/v1/reviews` | 人工复核：确认有/无显式标识，可纠正识别框 | 会话 |
| GET | `/api/v1/reviews` | List Reviews | 会话 |
| POST | `/api/v1/authorized-copies/preview` | 补标预览（不落盘，返回 PNG 预览字节） | 会话 |
| POST | `/api/v1/authorized-copies` | 确认授权后另存带显式标识的新副本（原图不变） | 会话 |
| GET | `/api/v1/artifacts` | 作品的副本列表 | 会话 |
| GET | `/api/v1/artifacts/{art_id}` | Get Artifact | 会话 |
| GET | `/api/v1/artifacts/{art_id}/download` | 下载副本真实字节（含正确文件名、类型与哈希头） | 会话 |
| POST | `/api/v1/metadata/read` | 读取文件元数据中的隐式标识（内部解析 + 独立 ExifTool 进程） | 会话 |
| POST | `/api/v1/metadata/write-copy` | 把隐式标识写入新副本（XMP TC260:AIGC），关闭后由独立进程读回比对 | 会话 |
| POST | `/api/v1/metadata/verify` | 重新读回：独立进程重新打开副本并逐字段比对 | 会话 |
| GET | `/api/v1/metadata/readbacks` | List Readbacks | 会话 |
| GET | `/api/v1/sources/options` | 来源类别与创作方式选项 | 会话 |
| POST | `/api/v1/sources` | 登记或更新作品的素材来源（每件作品一条，重复提交即更新） | 会话 |
| GET | `/api/v1/sources` | 来源登记列表 | 会话 |
| GET | `/api/v1/sources/{source_id}` | Get Source | 会话 |
| POST | `/api/v1/sources/{source_id}/evidence` | 上传凭据附件（PDF/PNG/JPEG，≤10MB） | 会话 |
| GET | `/api/v1/evidence/{evidence_id}/download` | Download Evidence | 会话 |
| GET | `/api/v1/exports` | 导出记录 | 会话 |
| POST | `/api/v1/exports` | 导出登记表 CSV（UTF-8 BOM、防公式注入、联系方式脱敏） | 会话 |
| GET | `/api/v1/exports/{export_id}/download` | Download Export | 会话 |
| POST | `/api/v1/exports/import` | 重新导入登记表 CSV 做校验：哈希对应、漏填定位（只校验不改库） | 会话 |
| GET | `/api/v1/judge/overview` | 评委首屏（公开，无需登录） | 公开 |
| GET | `/api/v1/judge/fixtures` | 测试材料列表（答案表需封存后在本演示空间下载） | 公开 |
| GET | `/api/v1/judge/fixtures/{name}` | 下载测试材料（真实字节） | 公开（answer-key.csv 需评委会话且已封存） |
| POST | `/api/v1/judge/demo/load` | 一键加载本次演示样本（blind-20 + authorized.png）到当前演示空间 | 评委演示 |
| POST | `/api/v1/judge/demo/reset` | 重置本次演示空间（只清本演示 ID 的数据，需输入确认短语） | 评委演示 |
| POST | `/api/v1/judge/blind/import` | 导入盲测图（zip 或多张图片），建盲测批次并异步检测 | 评委演示 |
| POST | `/api/v1/judge/blind/{batch_id}/seal` | 封存预测与原图哈希（之后才能打开答案） | 评委演示 |
| GET | `/api/v1/judge/seals` | 本演示空间的封存记录 | 评委演示 |
| POST | `/api/v1/judge/seals/{seal_id}/score` | 隔离评分：此时才打开答案表（默认 fixtures，或评委上传的答案 CSV） | 评委演示 |
| GET | `/api/v1/judge/scores` | 本演示空间的评分记录 | 评委演示 |
| GET | `/api/v1/judge/cases` | cases.json 全部用例 + 本演示空间的最近一次执行 | 评委演示 |
| POST | `/api/v1/judge/cases/{case_id}/run` | 单题实测：先真实执行，再与预期比对 | 评委演示 |
| POST | `/api/v1/judge/cases/run-all` | 批量重测全部可自动化用例 | 评委演示 |
| GET | `/api/v1/judge/runs` | 本演示空间的执行记录 | 评委演示 |
| GET | `/api/v1/judge/report` | 导出报告（JSON 或 CSV） | 评委演示 |

### SAIG 大模型（可选，计费；每个计费请求须带 `"consent": {"externalUpload": true, "cost": true}`）

| 方法 | 路径 | 用途 | 权限 |
|---|---|---|---|
| GET | `/api/v1/llm/status` | 真实可用 / 未配置 / 上游故障（登录后 `?probe=true` 做不计费的 GET /models 检查，60 秒缓存） | 公开（不含密钥） |
| POST | `/api/v1/llm/ping` | 联通测试：发送“只回复 SAIG OK”（计费 1 次） | 成员 |
| GET/PUT | `/api/v1/settings/second-opinion` | 本工作区第二意见开关（默认关闭） | 成员 |
| POST | `/api/v1/second-opinions` | 单张作品第二意见（只限待复核或本地置信度 < 0.85；只发重新编码的像素） | 成员 |
| GET | `/api/v1/second-opinions?workId=|batchId=` | 第二意见记录（与本地检测分开存）、是否可送及原因 | 成员 |
| POST | `/api/v1/judge/blind/{batch_id}/second-opinions` | 评委：封存前把盲测批次送第二意见（`scope` eligible/all，`dryRun` 只算张数） | 评委演示 |
| POST | `/api/v1/assist/review-note` | 复核说明（只发识别片段文字；可带 `threadId`+`question` 追问，最多 6 轮） | 成员 |
| POST | `/api/v1/assist/source-summary` | 来源摘要（只发脱敏登记字段） | 成员 |
| GET | `/api/v1/assist/threads?workId=` | 作品的模型说明记录 | 成员 |

## 错误码

| code | HTTP | 含义 |
|---|---|---|
| `VALIDATION_ERROR` | 422 | 请求字段不合法 |
| `UNAUTHENTICATED` | 401 | 缺少或无效的会话令牌 |
| `FORBIDDEN` | 403 | 当前角色无权执行此操作 |
| `NOT_FOUND` | 404 | 资源不存在或不属于当前工作区 |
| `CONFLICT` | 409 | 与现有状态冲突 |
| `RATE_LIMITED` | 429 | 请求过于频繁 |
| `QUOTA_EXCEEDED` | 429 | 超出本工作区限额 |
| `PAYLOAD_TOO_LARGE` | 413 | 文件超过大小上限 |
| `UNSUPPORTED_TYPE` | 415 | 不支持的文件类型（按实际字节判断） |
| `DECODE_FAILED` | 422 | 文件无法解码（损坏或截断） |
| `IMAGE_TOO_LARGE` | 422 | 图片像素数超过解码上限 |
| `RIGHTS_NOT_CONFIRMED` | 403 | 未确认权利与授权，拒绝写入 |
| `EXISTING_LABEL_CONFLICT` | 409 | 作品已有或可能有标识，需先人工复核，已停止写入 |
| `EXISTING_METADATA_LABEL` | 409 | 文件已含隐式标识元数据，不覆盖他人标识，已停止写入 |
| `DETECTION_REQUIRED` | 409 | 需先完成显式标识检测 |
| `REVIEW_REQUIRED` | 409 | 检测结果待复核，需先人工复核 |
| `IN_PLACE_FORBIDDEN` | 403 | 禁止修改原图，只能另存新副本 |
| `REMOVAL_FORBIDDEN` | 403 | 本工具不提供去除、遮挡或覆盖已有标识的功能 |
| `JOB_NOT_RETRYABLE` | 409 | 任务当前状态不可重试 |
| `NOT_SEALED` | 409 | 需先封存预测 |
| `ALREADY_SEALED` | 409 | 本批次已封存，预测不可再修改 |
| `JOBS_PENDING` | 409 | 仍有任务未结束 |
| `UPSTREAM_FAILED` | 502 | 本地依赖（OCR/读取器）执行失败 |
| `UPSTREAM_TIMEOUT` | 504 | 本地依赖执行超时 |
| `READER_UNAVAILABLE` | 503 | 独立读取器未安装或不可用 |
| `UNSUPPORTED_FORMAT` | 422 | 该格式不支持写入标准元数据载体 |
| `IDEMPOTENCY_MISMATCH` | 409 | 同一幂等键对应了不同的请求 |
| `CONFIRMATION_REQUIRED` | 400 | 此操作需要明确确认 |
| `INTERNAL_ERROR` | 500 | 服务内部错误 |
| `CONSENT_REQUIRED` | 403 | 外部上传与计费需要逐次明确确认 |
| `FEATURE_DISABLED` | 409 | 该功能在本工作区未开启（默认关闭） |
| `NOT_ELIGIBLE` | 409 | 该作品不在可送第二意见的范围（只限待复核或低置信度） |
| `LLM_NOT_CONFIGURED` | 503 | SAIG 大模型未配置（缺少 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL） |
| `LLM_AUTH` | 502 | SAIG 拒绝了凭据（401），请检查 SAIG_API_KEY；不重试 |
| `LLM_FORBIDDEN` | 502 | SAIG 拒绝访问该模型（403）；不重试 |
| `LLM_BAD_REQUEST` | 502 | SAIG 认为请求不合法（4xx）；不重试 |
| `LLM_RATE_LIMITED` | 429 | SAIG 限流（429），已按退避重试仍未成功 |
| `LLM_UPSTREAM` | 502 | SAIG 上游故障（5xx），已按退避重试仍未成功 |
| `LLM_TIMEOUT` | 504 | SAIG 调用超时，已按退避重试仍未成功 |
| `LLM_NETWORK` | 502 | 无法连接 SAIG 网关 |
| `LLM_BAD_RESPONSE` | 502 | SAIG 返回内容无法解析 |
| `LLM_SCHEMA_INVALID` | 502 | 模型输出多次修复后仍不符合要求的结构，已放弃（未使用任何未校验内容） |
| `LLM_LOCAL_RATE_LIMITED` | 429 | 本机对 SAIG 调用限流：每分钟次数已达上限 |
| `LLM_BUSY` | 503 | SAIG 并发调用已满，排队超时 |

## 可运行示例

以下命令可原样运行；建议对隔离的测试栈执行（`scripts/test-stack.sh` 起在 9125，把 API 改成 `http://127.0.0.1:9125/api/v1`），避免在 dev 库留下示例作品。`scripts/api-examples.sh` 为同一内容的脚本版本，测试中会实跑。

```bash
API=http://127.0.0.1:8125/api/v1
TOKEN=$(curl -s -X POST $API/sessions -H 'Content-Type: application/json' -d '{"role":"operator","name":"demo"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
# 上传并异步检测（按 SHA-256 去重）
curl -s -X POST $API/batches -H "Authorization: Bearer $TOKEN" -F files=@docs/fixtures/authorized.png | python3 -m json.tool
# 任务与作品状态
curl -s "$API/works" -H "Authorization: Bearer $TOKEN" | python3 -m json.tool | head -40
# 未确认授权的补标会被拒绝（403 RIGHTS_NOT_CONFIRMED）
WORK=$(curl -s "$API/works" -H "Authorization: Bearer $TOKEN" | python3 -c 'import sys,json;print(json.load(sys.stdin)["items"][0]["id"])')
curl -s -X POST $API/authorized-copies -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "{\"workId\":\"$WORK\",\"rightsConfirmed\":false}"
# 写入隐式标识到新副本并独立读回。ContentPropagator / PropagateID 未给出：按 GB 45438-2025 附录 E b) 注1
# 取 ContentProducer / ProduceID，响应 propagationFilled 列出被填入的字段、来源字段与依据（见 docs/standards.md §2）
curl -s -X POST $API/metadata/write-copy -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"workId\":\"$WORK\",\"Label\":\"1\",\"ContentProducer\":\"TEST-UNREGISTERED\",\"ProduceID\":\"J-01-demo\",\"rightsConfirmed\":true,\"authorizationBasis\":\"self-made test card\",\"operator\":\"demo\"}" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(json.dumps({"status": d["readback"]["status"], "rows": [[r["field"], r["expected"], r["actual"], r["status"]] for r in d["readback"]["rows"]], "propagationFilled": [[f["field"], f["from"], f["value"]] for f in d["propagationFilled"]], "compliance": d["compliance"]}, ensure_ascii=False, indent=2))'
# 导出登记表
curl -s -X POST $API/exports -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"format":"csv"}'
```
