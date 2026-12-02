from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.envelope import ok
from app.config import get_settings
from app.constants import EVIDENCE_DISCLAIMER, MODEL_TRAINING_DISCLAIMER, NO_COLOR_TEMP_MODEL, SCENARIOS
from app.core.auth import (
    PERM_TRACES_READ_ALL,
    PERM_TRACES_READ_SELF,
    PERM_TRACES_READ_TEAM,
    AuthUser,
    require_perm,
)
from app.core.ml.registry import load_eval_report, model_dir
from app.core.providers.base import get_provider
from app.core.providers.http_cache import get_http_cache, get_token_cache

router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    settings = get_settings()
    provider = get_provider(settings)
    info = provider.health()
    from app.constants import SCENARIO_PULL_FORCE
    models = {}
    meta = SCENARIOS[SCENARIO_PULL_FORCE]
    report = load_eval_report(SCENARIO_PULL_FORCE, settings)
    models[SCENARIO_PULL_FORCE] = {
        "name": meta["name"],
        "trained": report is not None,
        "metrics": report,
        "path": str(model_dir(SCENARIO_PULL_FORCE, settings)),
        "optional": True,
        "note": "可选专项模型，不是质量分析主路径的必要步骤。当前为模拟数据训练产物。",
    }
    token_key = f"{settings.mom_login_account}@{settings.mom_portal}"
    cache_info = {
        "enabled": settings.is_real,
        "cache_ttl_sec": settings.cache_ttl_sec,
        "standards_cache_ttl_sec": settings.standards_cache_ttl_sec,
        "token_ttl_sec": settings.token_ttl_sec,
        "size": get_http_cache().size() if settings.is_real else 0,
        "token_cached": bool(settings.is_real and get_token_cache().has_valid(token_key)),
    }
    return ok(
        {
            "status": "ok",
            "provider": info,
            "models": models,
            "data_source": settings.source_code,
            "scope": "主路径为 LED/SMT 质量分析与风险预警；拉力/推力回归为可选专项。SMT 无真实接口时使用标注模拟数据。无色温模型。",
            "evidence_disclaimer": EVIDENCE_DISCLAIMER,
            "no_color_temp_model": NO_COLOR_TEMP_MODEL,
            "model_disclaimer": MODEL_TRAINING_DISCLAIMER,
            "cache": cache_info,
            "deployment": {
                "auth_mode": settings.auth_mode,
                "auth_enabled": settings.auth_enabled,
                "storage_backend": "postgres" if settings.is_postgres else "sqlite",
                "job_broker": settings.effective_broker,
                "scheduler_enabled": settings.run_scheduler,
            },
            "llm": {
                "configured": bool(settings.llm_api_key and settings.llm_base_url and settings.llm_model),
                "model": settings.llm_model or "",
                "context_window": settings.llm_context_window,
                "compact_trigger_ratio": settings.llm_compact_trigger_ratio,
                "compact_trigger_tokens": int(settings.llm_context_window * settings.llm_compact_trigger_ratio),
                "keep_tail_tokens": int(settings.llm_context_window * settings.llm_keep_tail_ratio),
                "max_output_tokens": settings.llm_max_output_tokens,
            },
        },
        message=info.get("message") or "ok",
    )


@router.get("/scenarios")
def scenarios():
    settings = get_settings()
    items = []
    for sid, meta in SCENARIOS.items():
        item = dict(meta)
        item["enabled"] = True
        if meta.get("uses_real_when_connected") and settings.is_real:
            item["data_mode"] = "real"
        elif not meta.get("uses_real_when_connected", True):
            item["data_mode"] = "mock"
            item["data_mode_label"] = "即使系统已接真实 MOM，本场景仍使用明确标注的模拟数据或显示数据不具备"
        else:
            item["data_mode"] = settings.source_code
        items.append(item)
    return ok({"scenarios": items, "mode": settings.source_code})


@router.get("/traces")
def agent_traces(
    limit: int = 50,
    scenario: str | None = None,
    user: AuthUser = Depends(require_perm(PERM_TRACES_READ_SELF)),
):
    from app.db import copilot as copilot_store

    records = copilot_store.list_agent_traces(limit=limit, scenario=scenario)
    if user.auth_enabled and not user.has_perm(PERM_TRACES_READ_ALL):
        if user.has_perm(PERM_TRACES_READ_TEAM):
            records = [r for r in records if user.can_access_scenario(r.get("scenario"))]
        else:
            records = [r for r in records if r.get("user_id") == user.id]
    return ok(
        {
            "records": records,
            "summary": copilot_store.agent_trace_summary(scenario=scenario),
        }
    )
