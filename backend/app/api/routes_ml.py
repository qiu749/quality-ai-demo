"""真实 MOM 机器学习预测与机台漂移预警 API（WP100g / BS250G / BS5KG 独立建模）。不写 MOM。"""

from __future__ import annotations

import asyncio
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER
from app.core.auth import (
    PERM_ANALYSIS_RUN,
    PERM_SCHEDULE_WRITE,
    AuthUser,
    ensure_scenario_access,
    record_audit,
    require_perm,
)
from app.core.ml.process_ml import (
    load_ml_summary,
    run_live_ml_forecast,
    train_real_process_models,
)

router = APIRouter(tags=["ml"])


class MLTrainRequest(BaseModel):
    refresh_snapshot: bool = True
    pages_per_process: int = Field(default=35, ge=5, le=80)


@router.get("/ml/status")
def ml_status(user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN))):
    ensure_scenario_access(user, "led")
    summary = load_ml_summary()
    return ok(
        {
            "trained": summary is not None,
            "summary": summary,
        },
        message="已加载真实 MOM 过程预测模型评估报告" if summary else "尚未训练真实 MOM 过程预测模型",
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/ml/forecast")
async def ml_forecast(
    check_item: str | None = Query(default=None, description="WP100g | BS250G | BS5KG，留空返回全部"),
    top_k: int = Query(default=30, ge=1, le=100),
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    ensure_scenario_access(user, "led")
    try:
        data = await asyncio.to_thread(
            run_live_ml_forecast,
            check_item=check_item or None,
            top_k=top_k,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"运行机台预测与漂移预警失败：{exc}", status_code=500)
    return ok(data, message="已完成机台过程预测与漂移预警", disclaimer=COPILOT_DISCLAIMER)


@router.post("/ml/train")
async def ml_train(
    req: MLTrainRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    ensure_scenario_access(user, "led")
    try:
        summary = await asyncio.to_thread(
            train_real_process_models,
            refresh_snapshot=req.refresh_snapshot,
            pages_per_process=req.pages_per_process,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"真实 MOM 模型训练失败：{exc}", status_code=400)
    if user.auth_enabled:
        record_audit(
            user,
            action="ml.train_real_models",
            resource_type="ml_model",
            resource_id=summary.get("model_version"),
            detail={"valid_record_count": summary.get("valid_record_count"), "pages": req.pages_per_process},
            request=request,
        )
    return ok(summary, message=f"已完成真实 MOM 三项独立模型训练（有效样本 {summary.get('valid_record_count')} 条）", disclaimer=COPILOT_DISCLAIMER)
