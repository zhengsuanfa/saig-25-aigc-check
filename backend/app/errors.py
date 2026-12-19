"""Error model. Every error response has the same JSON shape:

    {"error": {"code": "...", "message": "...", "requestId": "...", "details": {...}}}

The code list is documented in docs/api/errors.md and exposed at GET /api/v1/errors.
"""
from __future__ import annotations

from typing import Any

ERROR_CODES: dict[str, tuple[int, str]] = {
    "VALIDATION_ERROR": (422, "请求字段不合法"),
    "UNAUTHENTICATED": (401, "缺少或无效的会话令牌"),
    "FORBIDDEN": (403, "当前角色无权执行此操作"),
    "NOT_FOUND": (404, "资源不存在或不属于当前工作区"),
    "CONFLICT": (409, "与现有状态冲突"),
    "RATE_LIMITED": (429, "请求过于频繁"),
    "QUOTA_EXCEEDED": (429, "超出本工作区限额"),
    "PAYLOAD_TOO_LARGE": (413, "文件超过大小上限"),
    "UNSUPPORTED_TYPE": (415, "不支持的文件类型（按实际字节判断）"),
    "DECODE_FAILED": (422, "文件无法解码（损坏或截断）"),
    "IMAGE_TOO_LARGE": (422, "图片像素数超过解码上限"),
    "RIGHTS_NOT_CONFIRMED": (403, "未确认权利与授权，拒绝写入"),
    "EXISTING_LABEL_CONFLICT": (409, "作品已有或可能有标识，需先人工复核，已停止写入"),
    "EXISTING_METADATA_LABEL": (409, "文件已含隐式标识元数据，不覆盖他人标识，已停止写入"),
    "DETECTION_REQUIRED": (409, "需先完成显式标识检测"),
    "REVIEW_REQUIRED": (409, "检测结果待复核，需先人工复核"),
    "IN_PLACE_FORBIDDEN": (403, "禁止修改原图，只能另存新副本"),
    "REMOVAL_FORBIDDEN": (403, "本工具不提供去除、遮挡或覆盖已有标识的功能"),
    "JOB_NOT_RETRYABLE": (409, "任务当前状态不可重试"),
    "NOT_SEALED": (409, "需先封存预测"),
    "ALREADY_SEALED": (409, "本批次已封存，预测不可再修改"),
    "JOBS_PENDING": (409, "仍有任务未结束"),
    "UPSTREAM_FAILED": (502, "本地依赖（OCR/读取器）执行失败"),
    "UPSTREAM_TIMEOUT": (504, "本地依赖执行超时"),
    "READER_UNAVAILABLE": (503, "独立读取器未安装或不可用"),
    "UNSUPPORTED_FORMAT": (422, "该格式不支持写入标准元数据载体"),
    "IDEMPOTENCY_MISMATCH": (409, "同一幂等键对应了不同的请求"),
    "CONFIRMATION_REQUIRED": (400, "此操作需要明确确认"),
    "INTERNAL_ERROR": (500, "服务内部错误"),
    "CONSENT_REQUIRED": (403, "外部上传与计费需要逐次明确确认"),
    "FEATURE_DISABLED": (409, "该功能在本工作区未开启（默认关闭）"),
    "NOT_ELIGIBLE": (409, "该作品不在可送第二意见的范围（只限待复核或低置信度）"),
}

from .llm.client import LLM_ERRORS  # noqa: E402  (SAIG gateway errors share the same envelope)

ERROR_CODES.update({code: (status, msg) for code, (status, msg, _retry) in LLM_ERRORS.items()})


class ApiError(Exception):
    def __init__(self, code: str, message: str | None = None, details: dict[str, Any] | None = None, status: int | None = None):
        default_status, default_msg = ERROR_CODES.get(code, (500, "错误"))
        self.code = code
        self.status = status or default_status
        self.message = message or default_msg
        self.details = details or {}
        super().__init__(f"{code}: {self.message}")
