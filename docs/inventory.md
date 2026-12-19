# 控件 → 接口 → 存储 → 异常 → 测试 清单

测试编号：`P/J/E/R` = Playwright 端到端（frontend/e2e），`B-*` = 后端 pytest（backend/tests，见 docs/acceptance-matrix.md），`C25-xx` = 评委页 cases.json 实测。
所有请求经 `frontend/src/api.ts` 统一客户端（Bearer 令牌、30 s 超时、可取消、错误归一为 code/message/requestId）。

| 画面 | 控件 | 方法 + URL | 请求 → 响应 | 数据库 / 文件 | 主要异常 | 测试 |
|---|---|---|---|---|---|---|
| 全局 | 进入任一页（会话） | POST /sessions；GET /sessions/me | {role,name} → {token,workspaceId,demoCode} | workspaces, tokens(sha256) | 401 失效令牌自动换新；429 RATE_LIMITED | E02, B-auth |
| 01 批量检查 | 导入图片 / 拖放 | （本地暂存） | File[] | — | 前端提示类型 | P01 |
| 01 | 开始检查 | POST /batches（multipart files, Idempotency-Key） | → {batch, items[outcome created/duplicate/rejected]} | batches, batch_items, works(UNIQUE ws+sha256), jobs；files/<ws>/originals 0444 | 413 PAYLOAD_TOO_LARGE、415 UNSUPPORTED_TYPE、422 DECODE_FAILED/IMAGE_TOO_LARGE（逐项，不阻断其他）；429 QUOTA_EXCEEDED | P01, B-upload |
| 01 | 进度条 / 取消检测 | GET /batches/{id}（轮询，失败退避）；POST /batches/{id}/cancel | → progress, jobs | jobs.status=cancelled | 404 | B-jobs |
| 01 | 列表、页签、搜索、状态筛选 | GET /works?status&q&batchId | → items, counts | works+detections+reviews+jobs+sources | 网络错误 → “读取作品失败 + 重试” | E01, P01 |
| 01 | 行内“重试” | POST /jobs/{id}/retry | → 新 job | jobs(new) | 409 JOB_NOT_RETRYABLE | B-jobs |
| 01 | 行内“取消” | POST /jobs/{id}/cancel | → job | jobs | 409 | B-jobs |
| 01 | 选中 → 重新检测 | POST /detections {workId} | → job（已有进行中任务则返回该任务） | jobs | 404 | B-detect |
| 01 | 缩略图 | GET /works/{id}/file | 原图字节，X-Content-SHA256 | 读 originals | 404 归属不符 | P08 |
| 02 定位 | 识别框点选 / 局部放大 / 全屏 | GET /works/{id}（detections, lines） | → candidates[bbox 归一化, conf] | detections | 404 → “作品不存在” | P08, E03 |
| 02 | 画框纠正 | （本地 pointer 事件） | bbox | — | — | 人工 |
| 02 | 确认有 / 无 / 存疑 | POST /reviews {workId, decision, bbox?, reviewer} | → review | reviews, audit | 422 present 无框；409 ALREADY_SEALED | P08, B-review |
| 02 | 重新检测 | POST /detections | → job | jobs | — | B-detect |
| 03 补标 | 位置 / 字号 / 对比 / 底板（实时预览） | POST /authorized-copies/preview | → PNG 字节 + X-Label-Geometry | 不落盘 | 422 字高 < 5% 或对比 < 4.5:1 | P05, B-label |
| 03 | 另存副本 | POST /authorized-copies（Idempotency-Key） | {workId, rightsConfirmed, authorizationBasis, operator, …} → artifact | artifacts(kind=authorized_copy, parent work)；files/<ws>/artifacts | 403 RIGHTS_NOT_CONFIRMED；409 EXISTING_LABEL_CONFLICT / REVIEW_REQUIRED / DETECTION_REQUIRED | P01, P05, P10, C25-21 |
| 03 | （无）原地改图 | PUT /works/{id}/file | — | — | 403 IN_PLACE_FORBIDDEN | P01, C25-21 |
| 04 读回 | 先读取来源现有元数据 | POST /metadata/read {workId|artifactId} | → 内部解析 + ExifTool 标签 | metadata_readbacks | 503 READER_UNAVAILABLE | B-meta |
| 04 | 写入副本并读回 | POST /metadata/write-copy | 7 字段 + 授权 → {artifact, readback} | artifacts(kind=metadata_copy)；metadata_readbacks | 403 RIGHTS_NOT_CONFIRMED；409 EXISTING_METADATA_LABEL；422 UNSUPPORTED_FORMAT / VALIDATION_ERROR（字符集） | P06, C25-22 |
| 04 | 重新读回 | POST /metadata/verify {artifactId} | → rows[field, expected, actual, status], checks | metadata_readbacks | 504 UPSTREAM_TIMEOUT | P06, B-meta |
| 04 | 下载副本 | GET /artifacts/{id}/download | 真实字节、文件名、类型、X-Content-SHA256 | 读 artifacts | 404 | P07（ExifTool 独立读下载文件） |
| 05 档案 | 选作品 | GET /works；GET /sources?workId | → source | sources | — | P11 |
| 05 | 保存登记 | POST /sources | {workId, sourceCategory, creationMethod, licenseScope, registrant, registeredOn, contact, linkedArtifactId, note} | sources（UNIQUE ws+work），audit | 422 缺必填（前端先标红） | P11, C25-23 |
| 05 | 添加凭据 | POST /sources/{id}/evidence | PDF/PNG/JPEG ≤ 10 MB | evidence；files/<ws>/evidence | 415、413 | P11 |
| 05 | 凭据查看 | GET /evidence/{id}/download | 真实字节 | — | 404 | B-sources |
| 05 导出浮层 | 打开即生成 | POST /exports {format:csv}（Idempotency-Key） | → {filename, rowCount, sha256, unregistered[]} | exports；files/<ws>/exports | 422 非 csv | P12 |
| 05 导出浮层 | 下载 CSV | GET /exports/{id}/download | text/csv; BOM | — | — | P12 |
| 05 导出浮层 | 重新导入校验 | POST /exports/import | CSV → {rowCount, matched, problems[row,column]} | 只读 | 413 | P12, C25-23 |
| 评委页 | 首屏 / 状态 | GET /judge/overview（公开） | → 题面、评分、红线、范围、组件状态 | 只读 | — | J01 |
| 评委页 | 下载测试材料 | GET /judge/fixtures/{name} | 真实字节；answer-key.csv 仅评委会话且已封存 | — | 403 NOT_SEALED | J02, J05 |
| 评委页 | 开始演示 / 创建演示空间 | POST /sessions {role: judge} | → demoCode | workspaces(kind=demo) | 429 | J03 |
| 评委页 | 一键加载样本 | POST /judge/demo/load | → blind 批次 + authorized | batches(kind=blind) | 429（每会话限次） | J03 |
| 评委页 | 导入评委图片或 ZIP | POST /judge/blind/import | zip / 多图 → 批次 | batches | 415/413 | B-judge |
| 评委页 | 封存预测与哈希 | POST /judge/blind/{id}/seal | → payload（机器+人工预测、原图哈希、引擎版本）+ SHA-256 | seals | 409 JOBS_PENDING / ALREADY_SEALED | J04, B-judge |
| 评委页 | 打开答案评分 / 用评委答案 CSV 评分 | POST /judge/seals/{id}/score | → machine / human 两套：TP/TN/FP/FN/待复核/失败/准确率 | scores | 409 NOT_SEALED；答案哈希与封存不符时标注 | J04, B-scoring |
| 评委页 | 单题实测 / 批量重测 | POST /judge/cases/{id}/run；POST /judge/cases/run-all | → verdict pass/fail/blocked/needs_review/untested + 请求日志 | case_runs | 上游失败记为 blocked 并写原因 | J07 |
| 评委页 | 导出 JSON / CSV / 打印报告 | GET /judge/report?format=json|csv；/judge/report 页面 | 真实字节 | 只读 | — | J07 |
| 评委页 | 重置本次演示 | POST /judge/demo/reset {confirm: "RESET D-XXXXXX"} | → 仅删本演示工作区 | 级联删除 + 文件目录 | 400 CONFIRMATION_REQUIRED | J08 |
| 运维 | 健康 / 就绪 | GET /health；GET /ready[?warm=true] | → 组件状态 | — | 503 未就绪 | B-system |
