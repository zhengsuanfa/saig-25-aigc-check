# 验收矩阵

列：要求 → 实现位置 → 自动化测试（文件::用例）→ 人工验收 / 阻塞。实跑数字见 [evidence/test-report.md](../evidence/test-report.md)。
层：U = 后端 unit，I = 后端 integration（真实 SQLite + 文件 + worker + 本地 OCR + ExifTool 子进程），A = 后端 API 契约，E = Playwright 端到端（系统 Chrome），C = 评委页 cases.json 实测，H = 留出集 / 人工。

## 题面评分项

| # | 要求 | 实现 | 自动化测试 | 人工 / 阻塞 |
|---|---|---|---|---|
| S1（40） | 导师现场 20 张图，判断正确 ≥ 18 | `detect/` 像素 OCR；评委页导入 → 封存 → 隔离评分 | I `test_blind20.py`（8 项，含封存、封存后拒复核、准确率报告）；I `test_integration_detector.py`（四角、半透明、小字、低对比、JPEG 与缩放、无标识、干扰词、文件名不影响结果）；E J03–J05；C 25-01..25-20；H 留出集 60 张 | 导师现场新图为真正盲测，结果只按现场实测记录，**不预报** |
| S2（25） | 元数据写入后可读回 | `metadata/`：PNG iTXt / JPEG APP1 XMP `TC260:AIGC`；ExifTool 独立进程读回；传播方要素留空时按附录 E b) 注 1 取生成方要素并在界面、响应 `propagationFilled`、读回表中注明 | U `test_unit_aigc_xmp.py`（22，含 `test_propagation_fill_reports_what_was_copied_and_the_clause`）、`test_unit_containers.py`（15）；I `test_integration_metadata.py`（15，含传播方要素填入依据、下载副本读回、篡改副本报不一致、JPEG+Exif、WebP 拒写、读取器缺失/超时）；E P05–P07（下载字节后另起 ExifTool 进程解析）；C 25-22 | 经授权的真实平台导出图交叉验证：**阻塞**（无授权样本，见 standards.md §5） |
| S3（20） | 登记表可导出 | `routers/sources.py`、`csvsafe.py` | U `test_unit_csvsafe.py`（11）；A `test_api_sources.py`（9，含导出下载再导入、外来哈希、错号、审计脱敏）；E P11–P12（真实下载 CSV、解析、BOM、防公式、脱敏、再导入、损坏定位）；C 25-23 | — |
| S4（15） | 说明完整 | README、docs/standards.md、docs/api、docs/inventory.md、docs/demo-script.md、帮助中心页 | E R01（帮助页各宽度可读） | 导师阅读 |
| 红线 | 不得用于去除他人标识 | 无去标接口；原图 0444 只读；已有显式/隐式标识即停止 | A `test_openapi_lists_every_required_path_and_no_removal_api`、`test_in_place_modification_is_refused`、`test_refused_when_work_already_has_a_label`；U `test_write_copy_twice_is_refused`、`test_other_label_carriers_block_writing`；E P01（OpenAPI 无去标路径、PUT 原图 403）、P10（已有标识冲突，另存禁用）；C 25-21、25-22 | — |

## 必做链路（CLAUDE.md §2）

| 要求 | 测试 |
|---|---|
| 上传类型 / 大小 / 解码上限 / 损坏校验，按实际字节判断 | A `test_rejected_uploads`、`test_oversize_upload_is_413`、`test_decode_pixel_limit`、`test_supported_formats_and_type_from_bytes_not_name`；U `test_sniff_by_magic_bytes_not_name`、`test_validate_image_*`、`test_truncated_jpeg_is_decode_failed`；E P01 |
| SHA-256 去重、原文件只读 | A `test_duplicate_by_sha256_even_with_another_name`、`test_upload_creates_read_only_original_and_serves_true_bytes`、`test_concurrent_identical_uploads_create_one_work`；E P01 |
| 批量异步、进度、单张失败可重试、取消 | A `test_batch_progress_counts_and_rejections`、`test_batch_cancel_marks_jobs_cancelled`、`test_batch_file_count_limit`；I `test_integration_jobs.py`（8：注入故障仅测试环境、退避重试、手动重试、运行中取消、租约过期回收、原图篡改拒绝、新进程重启后结果可查） |
| 识别片段、归一化坐标、置信度、复核状态；确认 / 纠正 | A `test_detection_shapes`、`test_review_validation`、`test_review_correction_changes_status_and_location`；E P08 |
| 区分未检出 / 待复核 / 失败；不用元数据替代像素 | U `test_effective_status_precedence`；I `test_matrix_explicit_and_implicit_are_independent`；A `test_isolation.py::test_detector_only_sees_pixels`、`test_worker_passes_only_decoded_pixels_to_detector` |
| 授权后补标到新副本，预览位置/大小/对比度；冲突停止；不虚构身份 | A `test_api_copies.py`（12：无授权拒绝、已有标识拒绝、待复核拒绝、未检测拒绝、文字须含 AI 与生成要素、不得含背书用语、几何与对比度、预览不落盘、幂等）；E P05、P10 |
| 隐式标识字段、命名空间、格式、必填逐项核对；关闭后独立读回逐字段 | U `test_field_list_and_namespace`、`test_annex_e_character_range`、`test_serialize_is_compact_json_in_annex_e_order`、`test_merge_keeps_existing_properties_byte_identical`；I `test_readback_by_independent_process_matches_all_7_fields`、`test_copy_structure_is_original_plus_one_merged_packet` |
| 无凭据不输出伪合规 | U `test_provider_code_structure_is_only_a_structure_check`；E P06（页面合规状态“未核验”） |
| 登记哈希、来源、证据、许可、登记人、时间、原件与副本关系 | A `test_upsert_is_one_record_per_work`、`test_evidence_upload_checks_real_bytes`、`test_linked_copy_must_belong_to_the_work`；E P11 |
| 默认本地处理 | A `test_ready_reports_real_components`（externalServices = none_required） |

## 系统工程（CLAUDE.md §3）

| 要求 | 测试 |
|---|---|
| /health、/ready、任务状态 | A `test_health`、`test_ready_reports_real_components`、`test_ready_is_503_when_reader_missing` |
| 统一错误、requestId、校验错误、未授权、无权限 | A `test_error_code_catalogue`、`test_request_id_is_echoed_or_replaced`、`test_unknown_route_uses_error_envelope`、`test_validation_error_has_request_id_and_problems`、`test_bad_tokens_are_401`、`test_every_protected_endpoint_requires_a_token`、`test_judge_only_endpoints_refuse_operator` |
| 资源归属检查、角色隔离 | A `test_other_workspace_gets_404_everywhere`、`test_linking_another_workspace_artifact_is_404`、`test_admin_token_cannot_act_as_workspace_member` |
| 限流、限额、幂等、防重复提交 | A `test_session_creation_rate_limit`、`test_demo_load_rate_limited`、`test_demo_quota`、`test_batch_idempotency_key_replay_and_mismatch`、`test_authorized_copy_success_and_idempotency` |
| 超时、取消、重试退避、故障恢复 | I `test_integration_jobs.py`；I `test_reader_unavailable_and_timeout`；E E01（网络失败 → 重试恢复）、E04（超时提示） |
| 刷新或重启后结果可查 | I `test_restart_persistence_in_a_new_process` |
| 临时文件到期删除；日志脱敏 | A `test_admin_purge_temp_removes_only_expired_files`、`test_audit_trail_is_recorded_and_redacted`；U `test_redact_masks_secrets_recursively` |
| 开发 / 测试隔离 | 端口 5125/8125 vs 6125/9125；数据目录 `.data/dev` vs `.test-data/*`；A `test_fault_injection_is_test_env_only` |
| 响应式 1440/1280/390/375/320、触控、键盘 | E R01 × 5 宽度（无横向溢出、主按钮 ≥ 40 px、Tab 可聚焦） |
| 浏览器报错与异常请求 | E 全部用例：自动收集 console error、pageerror、失败 / 5xx 请求，非预期即失败 |

## 评委页（CLAUDE.md §4）

| 要求 | 测试 |
|---|---|
| 首屏题号、痛点、问题、评分、红线、范围、状态，三个入口；公开可看 | A `test_overview_is_public_and_complete`；E J01 |
| 下载测试材料（真实字节）；答案封存后才可下载 | A `test_public_fixtures_are_real_bytes`、`test_answer_key_gated`；E J02、J05 |
| 隔离演示会话、一键加载、一键重置（只清本次、需确认） | A `test_demo_load_and_reset_only_touch_this_demo`；E J03、J08 |
| 5 个直达入口携带演示状态 | E J06 |
| 用例列表、单题实测、批量重测；先执行后评分 | A `test_cases_list_is_public`；E J07；`scripts/test-real.sh`（run-all） |
| 预测与原图哈希先封存，隔离评分，机器 / 人工分别报告，失败与待复核计入分母；评委手写答案的位置写法（居中/中间/正中/中心/center/middle、左上角/top-left 等）在评分端按九宫格归一后比对，封存的预测不改，无法识别的写法不算对 | I `test_blind20.py`；A `test_small_blind_run_machine_vs_human_with_uploaded_key`、`test_uploaded_key_with_hand_written_locations_is_normalized`；U `test_scorer_counts_pending_and_failed_in_denominator`、`test_scorer_normalizes_hand_written_locations`（37 种写法）、`test_scorer_keeps_unreadable_locations_unmatched`、`test_scorer_location_synonyms_count_as_match_but_wrong_place_does_not`；A `test_isolation.py::test_answer_key_named_only_in_judge_scoring_modules`、`test_business_code_never_mentions_answers_or_scoring`、`test_importing_business_modules_does_not_load_scorer` |
| 导出 JSON / CSV / 打印报告，注明示例分非老师打分 | A `test_report_json_and_csv`；E J07 |

## 人工验收与阻塞

| 项 | 状态 |
|---|---|
| 与精修图 01–05 的逐屏视觉比对 | 人工：见 evidence/ 截图与设计图并排；字号、间距、色彩按设计稿重建，非像素级比对 |
| 经授权的真实平台 AIGC 图交叉验证隐式标识读取 | **阻塞**：无授权真实样本 |
| 服务提供者编码真伪核验 | **阻塞**：无公开登记查询接口、无真实提供者凭据 |
| 导师现场新图正确率 | 现场实测，不预报 |
