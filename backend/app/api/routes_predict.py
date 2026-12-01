from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.config import get_settings
from app.constants import SCENARIO_LED, SCENARIO_PULL_FORCE, SCENARIO_SMT, normalize_scenario
from app.core.ml.predict import predict_records
from app.core.ml.registry import ModelNotFoundError, load_eval_report, load_model
from app.core.providers.base import get_provider
from app.db.predictions import get_prediction, list_predictions, save_predictions

router = APIRouter(tags=["predict"])


class PredictRequest(BaseModel):
    scenario: str = SCENARIO_PULL_FORCE
    ids: list[Any] | None = None
    process_type: int | None = Field(None, description="1=WB，2=PB")
    wo_no: str | None = None
    barcode: str | None = None
    test_type: int | None = None
    current: int = 1
    size: int = 20
    persist: bool = True


@router.post("/predict")
def predict(req: PredictRequest):
    settings = get_settings()
    scenario = normalize_scenario(req.scenario, default=SCENARIO_PULL_FORCE)
    if scenario in {SCENARIO_LED, SCENARIO_SMT}:
        return fail(
            "led / smt 场景请使用 /api/agent/analyze 做质量分析。机器学习预测仍只作为 pull_force 专项可选能力，本周不是每次分析的必要步骤。",
            status_code=409,
        )
    if scenario != SCENARIO_PULL_FORCE:
        return fail(f"未知预测场景 {scenario}。拉力回归请使用 pull_force。", status_code=400)
    provider = get_provider(settings)
    try:
        load_model(req.scenario)
    except ModelNotFoundError as exc:
        return fail(str(exc), status_code=409)

    records: list[dict[str, Any]] = []
    source = settings.source_code
    source_label = settings.source_label
    gaps: list[str] = []
    if req.ids:
        for rid in req.ids:
            rec = provider.get_pull_force(rid)
            if rec:
                records.append(rec)
        if settings.is_real and not records:
            page = provider.list_pull_force(
                process_type=req.process_type,
                wo_no=req.wo_no,
                barcode=req.barcode,
                test_type=req.test_type,
                current=req.current,
                size=max(req.size, 50),
            )
            if not page.connected:
                return fail(page.message, status_code=503, gaps=page.gaps)
            idset = {str(i) for i in req.ids}
            records = [r for r in page.records if str(r.get("id")) in idset]
            gaps.extend(page.gaps)
            if not records:
                return fail("真实列表中未找到指定检测记录", status_code=404, gaps=gaps)
    else:
        page = provider.list_pull_force(
            process_type=req.process_type,
            wo_no=req.wo_no,
            barcode=req.barcode,
            test_type=req.test_type,
            current=req.current,
            size=req.size,
        )
        if not page.connected:
            return fail(page.message, status_code=503, gaps=page.gaps)
        records = page.records
        gaps.extend(page.gaps)

    if not records:
        return fail("没有可预测的样本", status_code=404)

    preds = predict_records(req.scenario, records)
    saved = save_predictions(req.scenario, preds, source, source_label) if req.persist else [
        {"prediction_id": None, "source": source, "source_label": source_label, **p} for p in preds
    ]
    return ok({"records": saved, "total": len(saved)}, message=f"完成 {len(saved)} 条预测", gaps=gaps)


@router.get("/predictions")
def predictions(
    scenario: str | None = SCENARIO_PULL_FORCE,
    barcode: str | None = None,
    wo_no: str | None = None,
    limit: int = Query(100, le=500),
):
    rows = list_predictions(scenario=scenario, barcode=barcode, wo_no=wo_no, limit=limit)
    return ok({"records": rows, "total": len(rows)})


@router.get("/predictions/{prediction_id}")
def prediction_detail(prediction_id: int, include_evidence: bool = True):
    row = get_prediction(prediction_id, include_shap=True)
    if not row:
        return fail("预测不存在", status_code=404)
    extra = {}
    if include_evidence and row.get("barcode"):
        from app.core.evidence import collect_evidence
        from app.core.providers.base import get_provider

        provider = get_provider()
        # 详情证据来自当前数据源；真实失败不会改标成模拟
        source_record = provider.get_pull_force(row.get("id") or row.get("source_record_id") or "") or row
        extra["evidence"] = collect_evidence(provider, source_record)
        row = {**row, "evidence": extra["evidence"]}
    return ok(row)


@router.get("/predictions/{prediction_id}/shap")
def prediction_shap(prediction_id: int):
    row = get_prediction(prediction_id, include_shap=True)
    if not row:
        return fail("预测不存在", status_code=404)
    return ok({"prediction_id": prediction_id, "shap": row.get("shap"), "scenario": row.get("scenario")})


@router.get("/metrics")
def metrics(scenario: str = SCENARIO_PULL_FORCE):
    report = load_eval_report(scenario)
    if not report:
        return fail("尚未训练或缺少评估产物", status_code=404)
    return ok(report)
