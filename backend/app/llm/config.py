"""Central SAIG settings, read from environment variables (backend/.env is loaded by app.config).

Variable names only are documented in .env.example; values (above all SAIG_API_KEY) are never
logged, returned by the API, or written to reports.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse

from ..config import _load_dotenv


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class LlmSettings:
    base_url: str
    api_key: str = ""
    text_model: str = ""
    vision_model: str = ""
    timeout_s: float = 45.0
    vision_timeout_s: float = 90.0
    max_concurrency: int = 2
    rate_per_min: int = 20
    max_retries: int = 2
    max_repairs: int = 2
    max_image_side: int = 2048
    queue_wait_s: float = 20.0

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.text_model)

    @property
    def host(self) -> str:
        return urlparse(self.base_url).netloc if self.base_url else ""

    def public(self) -> dict:
        """What may be shown to users: never the key."""
        return {"provider": "SAIG", "host": self.host or None, "textModel": self.text_model or None,
                "visionModel": self.vision_model or None, "timeoutSeconds": self.timeout_s,
                "visionTimeoutSeconds": self.vision_timeout_s, "maxConcurrency": self.max_concurrency,
                "ratePerMinute": self.rate_per_min, "maxRetries": self.max_retries, "maxRepairs": self.max_repairs,
                "keyConfigured": bool(self.api_key)}


def load_llm_settings() -> LlmSettings:
    _load_dotenv()
    text_model = os.environ.get("SAIG_MODEL", "").strip()
    return LlmSettings(
        base_url=os.environ.get("SAIG_BASE_URL", "").strip().rstrip("/"),
        api_key=os.environ.get("SAIG_API_KEY", "").strip(),
        text_model=text_model,
        # qwen4-max, qwen3.8-max, qwen3.7-plus, qwen3.8-flash, kimi-k3.1-pro and glm-5.4 all read image
        # content on this gateway (probe 2026-12-19, see README); default to the text model.
        vision_model=os.environ.get("SAIG_VISION_MODEL", "").strip() or text_model,
        timeout_s=_float("SAIG_TIMEOUT_SECONDS", 45.0),
        vision_timeout_s=_float("SAIG_VISION_TIMEOUT_SECONDS", 90.0),
        max_concurrency=max(1, _int("SAIG_MAX_CONCURRENCY", 2)),
        rate_per_min=max(1, _int("SAIG_RATE_PER_MIN", 20)),
        max_retries=max(0, min(5, _int("SAIG_MAX_RETRIES", 2))),
        max_repairs=max(0, min(3, _int("SAIG_MAX_REPAIRS", 2))),
        max_image_side=max(256, _int("SAIG_MAX_IMAGE_SIDE", 2048)),
        queue_wait_s=_float("SAIG_QUEUE_WAIT_SECONDS", 20.0),
    )
