"""真实 MOM 机器学习预测与机台漂移预警 API（WP100g / BS250G / BS5KG 独立建模）。不写 MOM。"""

from __future__ import annotations

import asyncio
from typing import Literal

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
from app.core.ml.powder_ml import (
    load_powder_ml_summary,
    recommend_powder_recipe,
    run_powder_ml_forecast,
    train_powder_ml_models,
)
from app.core.ml.process_ml import (
    load_ml_summary,
    run_live_ml_forecast,
    train_real_process_models,
)
from app.core.ml.real_dataset import sanitize_error_message

router = APIRouter(tags=["ml"])


class MLTrainRequest(BaseModel):
    refresh_snapshot: bool = True
    pages_per_process: int = Field(default=35, ge=5, le=80)


class MLFeedbackRequest(BaseModel):
    equip_id: str = Field(..., min_length=1, max_length=64)
    check_item: str = Field(..., min_length=1, max_length=32)
    verdict: Literal["confirmed", "false_positive", "resolved"] = "confirmed"
    note: str = Field(default="", max_length=500)
    part_model: str | None = None
    risk_score: float | None = None
    pred_fmin_p15: float | None = None
    spec_low: float | None = None
    sync_memory: bool = True


class MLRetrainScheduleRequest(BaseModel):
    enabled: bool = False
    frequency: Literal["daily", "weekly"] = "weekly"
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "sun"
    run_time: str = Field(default="03:00", min_length=4, max_length=8)
    pages_per_process: int = Field(default=35, ge=10, le=80)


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
    equip_id: str | None = Query(default=None, description="可选：定点查询单台机台（支持精确或子串匹配）"),
    top_k: int = Query(default=30, ge=1, le=100),
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    ensure_scenario_access(user, "led")
    try:
        data = await asyncio.to_thread(
            run_live_ml_forecast,
            check_item=check_item or None,
            equip_id=equip_id or None,
            top_k=top_k,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"运行机台预测与漂移预警失败：{sanitize_error_message(exc)}", status_code=500)
    msg = data.get("data_status_message") if data.get("data_status") != "fresh" else "已完成机台过程预测与漂移预警"
    return ok(data, message=msg or "已完成机台过程预测与漂移预警", disclaimer=COPILOT_DISCLAIMER)


@router.get("/ml/feedback")
def ml_feedback_list(
    equip_id: str | None = Query(default=None),
    check_item: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    ensure_scenario_access(user, "led")
    from app.db import copilot as conv_store

    rows = conv_store.list_ml_feedback(equip_id=equip_id, check_item=check_item, limit=limit)
    return ok({"records": rows, "total": len(rows)}, disclaimer=COPILOT_DISCLAIMER)


@router.post("/ml/feedback")
def ml_feedback_submit(
    req: MLFeedbackRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    """现场工程师对 ML 预警进行确认/误报/已处置回流，并自动沉淀到团队长期记忆供 Agent 后续参考。"""
    ensure_scenario_access(user, "led")
    from app.core.agent.memory import save_long_term_memory
    from app.db import copilot as conv_store

    verdict_zh = conv_store.ML_FEEDBACK_LABELS.get(req.verdict, req.verdict)
    actor = user.username if user.auth_enabled else "engineer"
    memory_id: str | None = None
    memory_action: str | None = None

    if req.sync_memory:
        note_part = f"；现场说明：{req.note.strip()}" if req.note.strip() else ""
        model_part = f"（型号 {req.part_model}）" if req.part_model else ""
        mem_text = (
            f"机台 {req.equip_id.strip()} 在 {req.check_item.strip()}{model_part} 的 ML 漂移预警经现场核查结论为「{verdict_zh}」"
            f"{note_part}。后续巡检与分析请结合该现场核查背景判断，避免重复误报。"
        )
        ttl = 14 if req.verdict in {"false_positive", "resolved"} else 30
        try:
            mem_res = save_long_term_memory(
                content=mem_text,
                category="verified_note",
                scenario="led",
                source="ml_feedback",
                ttl_days=ttl,
                scope="team",
                created_by=actor,
            )
            memory_action = mem_res.get("action")
            memory_id = (mem_res.get("memory") or {}).get("id")
        except Exception:
            memory_id = None

    saved = conv_store.create_ml_feedback(
        equip_id=req.equip_id,
        check_item=req.check_item,
        verdict=req.verdict,
        note=req.note,
        part_model=req.part_model,
        risk_score=req.risk_score,
        pred_fmin_p15=req.pred_fmin_p15,
        spec_low=req.spec_low,
        memory_id=memory_id,
        created_by=actor,
    )
    if user.auth_enabled:
        record_audit(
            user,
            action="ml.feedback_submit",
            resource_type="ml_feedback",
            resource_id=saved["id"],
            detail={
                "equip_id": req.equip_id,
                "check_item": req.check_item,
                "verdict": req.verdict,
                "memory_id": memory_id,
            },
            request=request,
        )
    return ok(
        {"feedback": saved, "memory_id": memory_id, "memory_action": memory_action},
        message=f"已记录机台 {req.equip_id} 核查结果「{verdict_zh}」" + ("并同步到团队长期记忆" if memory_id else ""),
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.post("/ml/train")
async def ml_train(
    req: MLTrainRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    ensure_scenario_access(user, "led")
    actor = user.username if user.auth_enabled else "engineer"
    try:
        summary = await asyncio.to_thread(
            train_real_process_models,
            refresh_snapshot=req.refresh_snapshot,
            pages_per_process=req.pages_per_process,
            trigger="manual",
            created_by=actor,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"真实 MOM 模型训练失败：{sanitize_error_message(exc)}", status_code=400)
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


@router.get("/ml/roi")
def ml_roi_overview(
    days: int = Query(default=30, ge=1, le=365),
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    """返回近 N 天 ML 预警成效、现场核查有效率、雷达巡检省算力统计、自动重训计划与训练历史。"""
    ensure_scenario_access(user, "led")
    from app.core.scheduler import public_ml_retrain_config
    from app.db import copilot as conv_store

    roi = conv_store.get_ml_roi_summary(days=days)
    runs = conv_store.list_ml_training_runs(limit=12)
    retrain_cfg = public_ml_retrain_config()
    return ok(
        {
            "roi": roi,
            "training_runs": runs,
            "retrain_schedule": retrain_cfg,
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/ml/retrain-schedule")
def ml_retrain_schedule_get(user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN))):
    ensure_scenario_access(user, "led")
    from app.core.scheduler import public_ml_retrain_config
    from app.db import copilot as conv_store

    return ok(
        {
            "config": public_ml_retrain_config(),
            "training_runs": conv_store.list_ml_training_runs(limit=12),
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.put("/ml/retrain-schedule")
def ml_retrain_schedule_put(
    req: MLRetrainScheduleRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    ensure_scenario_access(user, "led")
    from app.core.schedule_policy import format_run_time
    from app.core.scheduler import public_ml_retrain_config, start_scheduler, sync_ml_retrain_job
    from app.db import copilot as conv_store

    actor = user.username if user.auth_enabled else "engineer"
    saved = conv_store.save_ml_retrain_config(
        {
            "enabled": req.enabled,
            "frequency": req.frequency,
            "weekday": req.weekday,
            "run_time": format_run_time(req.run_time),
            "pages_per_process": req.pages_per_process,
        },
        updated_by=actor,
    )
    start_scheduler()
    sync_ml_retrain_job(saved)
    pub = public_ml_retrain_config(saved)
    if user.auth_enabled:
        record_audit(
            user,
            action="ml.update_retrain_schedule",
            resource_type="ml_retrain_config",
            resource_id="default",
            detail={"enabled": pub["enabled"], "schedule": pub["schedule_label"], "pages": pub["pages_per_process"]},
            request=request,
        )
    return ok(
        {"config": pub},
        message=("已开启自动滚动重训：" + pub["schedule_label"]) if pub["enabled"] else "已关闭自动滚动重训",
        disclaimer=COPILOT_DISCLAIMER,
    )


class PowderMLTrainRequest(BaseModel):
    refresh_snapshot: bool = True
    days: int = Field(default=35, ge=7, le=1500)


class PowderRecommendRequest(BaseModel):
    product_type: str = Field(..., min_length=2, max_length=120)
    holder_size: str = Field(default="", max_length=160)
    glue_family: str = Field(default="", max_length=32)
    chip_spec: str = Field(default="", max_length=120)
    plan_qty: float | None = Field(default=100000.0, ge=1000.0)


@router.get("/ml/powder/status")
def powder_ml_status(user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN))):
    ensure_scenario_access(user, "led")
    summary = load_powder_ml_summary()
    return ok(
        {"trained": summary is not None, "summary": summary},
        message="已加载真实配粉异常与配方参考模型" if summary else "尚未训练配粉模型",
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/ml/powder/forecast")
async def powder_ml_forecast(
    order_no: str | None = Query(default=None),
    product_type: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    top_k: int = Query(default=60, ge=1, le=200),
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    ensure_scenario_access(user, "led")
    try:
        data = await asyncio.to_thread(
            run_powder_ml_forecast,
            order_no=order_no or None,
            product_type=product_type or None,
            risk_level=risk_level or None,
            top_k=top_k,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"运行配粉配比异常预警失败：{sanitize_error_message(exc)}", status_code=500)
    return ok(data, message="已完成配粉配比异常与物料漂移扫描", disclaimer=COPILOT_DISCLAIMER)


@router.post("/ml/powder/train")
async def powder_ml_train(
    req: PowderMLTrainRequest,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    ensure_scenario_access(user, "led")
    try:
        summary = await asyncio.to_thread(
            train_powder_ml_models,
            refresh_snapshot=req.refresh_snapshot,
            days=req.days,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"配粉模型训练失败：{sanitize_error_message(exc)}", status_code=400)
    if user.auth_enabled:
        record_audit(
            user,
            action="ml.train_powder_models",
            resource_type="powder_ml_model",
            resource_id=summary.get("model_version"),
            detail={"order_count": summary.get("order_count"), "days": req.days},
            request=request,
        )
    return ok(summary, message=f"已完成真实配粉模型训练（有效工单 {summary.get('order_count')} 单）", disclaimer=COPILOT_DISCLAIMER)


@router.post("/ml/powder/recommend")
async def powder_ml_recommend(
    req: PowderRecommendRequest,
    user: AuthUser = Depends(require_perm(PERM_ANALYSIS_RUN)),
):
    ensure_scenario_access(user, "led")
    try:
        data = await asyncio.to_thread(
            recommend_powder_recipe,
            product_type=req.product_type,
            holder_size=req.holder_size,
            glue_family=req.glue_family,
            chip_spec=req.chip_spec,
            plan_qty=req.plan_qty,
        )
    except Exception as exc:  # noqa: BLE001
        return fail(f"配粉参考配方推荐失败：{sanitize_error_message(exc)}", status_code=400)
    source = data.get("recommendation_source")
    if source == "history_exact":
        msg = f"已精确匹配历史同款 {data.get('exact_match_count', 0)} 单并输出中位配比"
    elif source == "insufficient_info":
        msg = "当前型号未命中完整历史配方且缺少必要 BOM 资料，未输出估算数值"
    else:
        msg = "已基于 BOM 特征生成 ML 估算配比与相似历史参考"
    return ok(data, message=msg, disclaimer=COPILOT_DISCLAIMER)
