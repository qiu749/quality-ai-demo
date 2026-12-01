from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import SCENARIO_LED, SCENARIO_PULL_FORCE, SCENARIO_SMT, normalize_scenario
from app.core.providers.base import get_provider
from app.core.quality.loader import load_records

router = APIRouter(tags=["samples"])


@router.get("/samples")
def list_samples(
    scenario: str = Query(SCENARIO_PULL_FORCE, description="pull_force / led / smt"),
    process_type: int | None = Query(None, description="1=WB 焊线，2=PB 固晶"),
    wo_no: str | None = None,
    barcode: str | None = None,
    test_type: int | None = Query(None, description="1管芯推力 2金线拉力 3金球推力"),
    current: int = 1,
    size: int = 20,
):
    scenario = normalize_scenario(scenario, default=SCENARIO_PULL_FORCE)
    if scenario in {SCENARIO_LED, SCENARIO_SMT}:
        loaded = load_records(scenario, start_time=None, end_time=None, filters={
            k: v for k, v in {"process": process_type, "wo_no": wo_no, "barcode": barcode}.items() if v is not None
        })
        if not loaded.connected:
            return fail(loaded.message or "数据未接入", status_code=503, gaps=loaded.gaps, data={"records": [], "total": 0})
        start = max(current - 1, 0) * size
        page = (loaded.records or [])[start:start + size]
        return ok(
            {"records": page, "total": loaded.total or len(loaded.records or []), "current": current, "size": size},
            message=loaded.message,
            gaps=loaded.gaps,
            extra={
                "sample_source": loaded.source,
                "sample_source_label": loaded.source_label,
                "data_source": loaded.source,
                "data_source_label": loaded.source_label,
            },
        )
    if scenario != SCENARIO_PULL_FORCE:
        return fail(f"未知场景 {scenario}。质量分析请使用 led 或 smt，拉力预测请使用 pull_force。", status_code=400)
    settings = get_settings()
    provider = get_provider(settings)
    result = provider.list_pull_force(
        process_type=process_type,
        wo_no=wo_no,
        barcode=barcode,
        test_type=test_type,
        current=current,
        size=size,
    )
    if not result.connected:
        return fail(result.message or "真实接口未接入", status_code=503, gaps=result.gaps, data={"records": [], "total": 0})
    extra = {
        "sample_source": result.source,
        "sample_source_label": result.source_label,
        "cached": bool(result.extras.get("cached", False)),
        "cache_ttl_sec": result.extras.get("cache_ttl_sec"),
        "cached_at": result.extras.get("cached_at"),
    }
    return ok(
        {"records": result.records, "total": result.total, "current": current, "size": size},
        message=result.message,
        gaps=result.gaps,
        extra=extra,
    )
