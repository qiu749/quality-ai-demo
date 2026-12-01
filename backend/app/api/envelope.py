"""统一响应包，始终带上来源标记。"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

from app.config import get_settings
from app.constants import DEMO_RULE_DISCLAIMER, MODEL_TRAINING_DISCLAIMER, PULL_FORCE_DISCLAIMER
from app.timeutil import to_shanghai_iso


def add_display_time(item: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(item, dict):
        return item
    if item.get("check_time") and not item.get("check_time_shanghai"):
        item["check_time_shanghai"] = to_shanghai_iso(item.get("check_time"))
    if item.get("inspect_time") and not item.get("inspect_time_shanghai"):
        item["inspect_time_shanghai"] = to_shanghai_iso(item.get("inspect_time"))
    if item.get("created_at") and not item.get("created_at_shanghai"):
        item["created_at_shanghai"] = to_shanghai_iso(item.get("created_at"))
    if item.get("aoi_time") and not item.get("aoi_time_shanghai"):
        item["aoi_time_shanghai"] = to_shanghai_iso(item.get("aoi_time"))
    return item


def ok(data: Any, *, message: str = "", gaps: list[str] | None = None, extra: dict[str, Any] | None = None, disclaimer: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    if isinstance(data, list):
        data = [add_display_time(x) if isinstance(x, dict) else x for x in data]
    elif isinstance(data, dict):
        data = add_display_time(data)
        if isinstance(data.get("records"), list):
            data["records"] = [add_display_time(x) if isinstance(x, dict) else x for x in data["records"]]
    body = {
        "ok": True,
        "data": data,
        "message": message,
        "data_source": settings.source_code,
        "data_source_label": settings.source_label,
        "gaps": gaps or [],
        "disclaimer": PULL_FORCE_DISCLAIMER,
        "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        "model_disclaimer": MODEL_TRAINING_DISCLAIMER,
    }
    if settings.is_real:
        body["disclaimer"] = PULL_FORCE_DISCLAIMER + MODEL_TRAINING_DISCLAIMER
    if disclaimer:
        body["disclaimer"] = disclaimer
    if extra:
        body.update(extra)
    return body


def fail(message: str, *, status_code: int = 400, gaps: list[str] | None = None, data: Any = None) -> JSONResponse:
    settings = get_settings()
    body = {
        "ok": False,
        "data": data,
        "message": message,
        "data_source": settings.source_code,
        "data_source_label": settings.source_label,
        "gaps": gaps or [],
        "disclaimer": PULL_FORCE_DISCLAIMER,
        "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        "model_disclaimer": MODEL_TRAINING_DISCLAIMER,
    }
    if settings.is_real:
        body["disclaimer"] = PULL_FORCE_DISCLAIMER + MODEL_TRAINING_DISCLAIMER
    return JSONResponse(status_code=status_code, content=body)
