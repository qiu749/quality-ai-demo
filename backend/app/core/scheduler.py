"""轻量定时分析调度。任务定义在 SQLite，进程启动时从库恢复，避免重复注册。"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.schedule_policy import (
    TIMEZONE_NAME,
    classify_risk_result,
    compute_window,
    humanize_error,
    next_run_iso,
    notify_note,
    notify_policy_of,
    plan_summary,
    scene_label,
    schedule_label,
    task_status_label,
    trigger_for,
    window_label,
)
from app.db import copilot as store
from app.timeutil import to_shanghai_iso

logger = logging.getLogger(__name__)

_SCHEDULER: BackgroundScheduler | None = None
_RUN_GUARD = threading.Lock()
_RUNNING_TASKS: set[str] = set()


class ConcurrentRunError(RuntimeError):
    """同一任务已有执行进行中。"""


def scheduler_enabled() -> bool:
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("QUALITY_SCHEDULER") != "1":
        return False
    return os.environ.get("QUALITY_SCHEDULER", "1") != "0"


def get_scheduler() -> BackgroundScheduler:
    global _SCHEDULER
    if _SCHEDULER is None:
        _SCHEDULER = BackgroundScheduler(timezone=TIMEZONE_NAME, daemon=True)
    return _SCHEDULER


def _window_for(task: dict[str, Any]) -> tuple[str | None, str | None]:
    return compute_window(task)


def _trigger_for(task: dict[str, Any] | str):
    if isinstance(task, str):
        return trigger_for({"frequency": task})
    return trigger_for(task)


def _ensure_task_conversation(task: dict[str, Any]) -> str:
    conv_id = task.get("conversation_id")
    if conv_id and store.get_conversation(conv_id):
        return conv_id
    title = f"{task.get('name') or '质量巡检'}（自动巡检）"
    conv = store.create_conversation(title=title, scenario=task.get("scenario") or "led")
    store.update_scheduled_task(task["id"], {"conversation_id": conv["id"]})
    task["conversation_id"] = conv["id"]
    return conv["id"]


def _risk_counts(saved: list[dict[str, Any]]) -> tuple[int, int]:
    new_count = sum(1 for row in saved if row.get("relation") == "new" or row.get("created"))
    worsened = sum(1 for row in saved if row.get("relation") == "worsened")
    return new_count, worsened


def execute_task(task_id: str, *, reason: str = "schedule") -> dict[str, Any]:
    """复用现有 Agent 工作流执行一次巡检。每次按相对范围重算分析窗口。"""
    from app.core.agent.jobs import start_job
    from app.core.quality.loader import provider_for

    task = store.get_scheduled_task(task_id)
    if not task:
        raise ValueError("定时任务不存在")

    if reason == "schedule":
        from app.core.redis_bus import acquire_lock

        if acquire_lock(f"sched_fire:{task_id}", ttl_sec=50) is None:
            logger.info("定时巡检 %s 已被其他节点抢占，跳过重复执行", task_id)
            return {"task_id": task_id, "skipped": True, "reason": "distributed_lock"}

    with _RUN_GUARD:
        existing = store.has_running_run(task_id)
        if existing or task_id in _RUNNING_TASKS:
            raise ConcurrentRunError("该任务正在执行，请等待本次结束后再试。")
        _RUNNING_TASKS.add(task_id)

    try:
        start_time, end_time = compute_window(task)
        conversation_id = _ensure_task_conversation(task)
        trigger = "manual" if reason in {"manual", "retry"} else "schedule"
        run = store.add_task_run(
            task_id,
            status="running",
            trigger=trigger,
            window_start=start_time,
            window_end=end_time,
            conversation_id=conversation_id,
        )

        # 模式 1（业界标准）：ML 雷达前置扫描 -> 仅在检出活跃高风险漂移时唤醒 Agent 深度核查
        ml_radar_enabled = bool(task.get("ml_radar_trigger")) and (task.get("scenario") == "led")
        min_risk = float(task.get("ml_min_risk_score") or 55.0)
        ml_radar_meta: dict[str, Any] | None = None
        effective_instruction = str(task.get("instruction") or "")
        if ml_radar_enabled:
            try:
                from app.core.ml.process_ml import run_live_ml_forecast
                from app.core.ml.real_dataset import sanitize_error_message

                fc = run_live_ml_forecast(top_k=40)
                data_status = str(fc.get("data_status") or ("fresh" if int(fc.get("total_machines") or 0) > 0 else "no_valid_data"))
                total_machines = int(fc.get("total_machines") or 0)
                trained = bool(fc.get("trained"))
                model_available = bool(fc.get("model_available") if "model_available" in fc else trained)
                can_judge_calm = bool(
                    fc.get("can_judge_calm")
                    if "can_judge_calm" in fc
                    else (data_status == "fresh" and model_available and total_machines > 0)
                )
                recs = fc.get("records") or []
                triggered = (
                    [
                        r for r in recs
                        if not r.get("is_recent_dismissed") and float(r.get("risk_score") or 0.0) >= min_risk
                    ]
                    if can_judge_calm
                    else []
                )

                fallback_reason: str | None = None
                if not can_judge_calm:
                    if data_status != "fresh":
                        fallback_reason = f"data_{data_status}"
                    elif total_machines <= 0:
                        fallback_reason = "no_valid_machines"
                    elif not trained or not model_available:
                        fallback_reason = "model_unavailable"
                    else:
                        fallback_reason = "radar_not_ready"

                ml_radar_meta = {
                    "enabled": True,
                    "fallback": not can_judge_calm,
                    "fallback_reason": fallback_reason,
                    "can_judge_calm": can_judge_calm,
                    "data_status": data_status,
                    "data_status_label": fc.get("data_status_label"),
                    "data_status_message": fc.get("data_status_message"),
                    "snapshot_fetched_at": fc.get("snapshot_fetched_at"),
                    "latest_record_time": fc.get("latest_record_time"),
                    "trained": trained,
                    "model_available": model_available,
                    "min_risk_score": min_risk,
                    "total_machines": total_machines,
                    "dismissed_recent_count": int(fc.get("dismissed_recent_count") or 0),
                    "triggered_count": len(triggered),
                    "triggered_machines": [
                        {
                            "equip_id": r.get("equip_id"),
                            "check_item": r.get("check_item"),
                            "risk_score": r.get("risk_score"),
                            "pred_next_fmin_p15": r.get("pred_next_fmin_p15"),
                            "spec_low": r.get("spec_low"),
                            "cusum_lower": r.get("cusum_lower"),
                        }
                        for r in triggered[:6]
                    ],
                }
                if can_judge_calm and not triggered:
                    calm_summary = (
                        f"ML 雷达前置扫描平稳：共监控 {ml_radar_meta['total_machines']} 台次，"
                        f"无活跃高风险漂移（阈值 ≥ {min_risk:.0f}，近期已核查消警 {ml_radar_meta['dismissed_recent_count']} 台），"
                        "本次跳过 AI 深度分析以节省算力。"
                    )
                    store.finish_task_run(
                        run["id"],
                        status="succeeded",
                        summary=calm_summary,
                        risk_result="no_new",
                        new_risk_count=0,
                        worsened_count=0,
                        logs={"ml_radar": ml_radar_meta, "skipped_llm": True},
                        conversation_id=conversation_id,
                    )
                    with _RUN_GUARD:
                        _RUNNING_TASKS.discard(task_id)
                    return {
                        "run": {**run, "status": "succeeded", "summary": calm_summary, "risk_result": "no_new"},
                        "job": None,
                        "ml_radar": ml_radar_meta,
                    }

                if can_judge_calm and triggered:
                    radar_lines = []
                    for r in triggered[:5]:
                        sigs = "；".join((r.get("signals") or [])[:2])
                        fb = r.get("latest_feedback")
                        fb_txt = f"｜历史核查：{fb['verdict_label']}({fb['note']})" if fb and fb.get("note") else ""
                        p50_txt = f"{r['pred_next_fmin_p50']}" if r.get("pred_next_fmin_p50") is not None else "—"
                        p15_txt = f"{r['pred_next_fmin_p15']}" if r.get("pred_next_fmin_p15") is not None else "—"
                        radar_lines.append(
                            f"- 机台 {r['equip_id']}（{r['check_item']}，型号 {r['part_model']}）："
                            f"风险分 {r['risk_score']}，最新最弱点 {r['latest_f_min']}，预测下卡 P50={p50_txt} / "
                            f"P15={p15_txt}（下限 {r['spec_low']}），CUSUM {r['cusum_lower']}σ；信号：{sigs}{fb_txt}"
                        )
                    effective_instruction = (
                        f"{effective_instruction}\n\n"
                        f"【ML 雷达前置检出清单（阈值≥{min_risk:.0f}，共触发 {len(triggered)} 台次）】\n"
                        + "\n".join(radar_lines)
                        + "\n请重点围绕上述高风险机台，交叉核查真实 MOM 抽检明细（是否换料/换线/同批次并发）、"
                        "检索知识库对应 SOP，给出按优先级排序的根因判断与现场排查动作。"
                    )
                else:
                    logger.info(
                        "ML 雷达不满足平稳跳过条件（reason=%s, status=%s），降级执行常规巡检",
                        fallback_reason,
                        data_status,
                    )
            except Exception as exc:  # noqa: BLE001
                from app.core.ml.real_dataset import sanitize_error_message

                safe_err = sanitize_error_message(exc)
                logger.warning("ML 雷达前置扫描异常，降级为常规全量巡检：%s", safe_err)
                ml_radar_meta = {
                    "enabled": True,
                    "fallback": True,
                    "fallback_reason": "radar_exception",
                    "can_judge_calm": False,
                    "error": safe_err,
                }

        window_text = window_label(task)
        if start_time and end_time:
            window_text = f"{to_shanghai_iso(start_time) or start_time} 至 {to_shanghai_iso(end_time) or end_time}"
        store.add_message(
            conversation_id,
            role="user",
            text=f"（自动巡检）{effective_instruction}\n数据范围：{window_text}",
        )
        request = {
            "scenario": task["scenario"],
            "task": effective_instruction,
            "start_time": start_time,
            "end_time": end_time,
            "filters": {},
            "provider": provider_for(force_mock=(task["scenario"] == "smt")),
            "force_mock": task["scenario"] == "smt",
            "conversation_id": conversation_id,
            "schedule_task_id": task_id,
            "schedule_run_id": run["id"],
            "schedule_reason": reason,
            "ml_radar": ml_radar_meta,
        }

        def _done(job: Any) -> None:
            try:
                _finalize_run(task, run["id"], job, conversation_id=conversation_id, ml_radar=ml_radar_meta)
            finally:
                with _RUN_GUARD:
                    _RUNNING_TASKS.discard(task_id)

        job = start_job(request, on_complete=_done)
        store.finish_task_run(run["id"], status="running", job_id=job.get("job_id"), conversation_id=conversation_id)
        return {"run": {**run, "job_id": job.get("job_id"), "status": "running"}, "job": job, "ml_radar": ml_radar_meta}
    except Exception:
        with _RUN_GUARD:
            _RUNNING_TASKS.discard(task_id)
        raise


def _finalize_run(
    task: dict[str, Any],
    run_id: str,
    job: Any,
    *,
    conversation_id: str | None,
    ml_radar: dict[str, Any] | None = None,
) -> None:
    result = job.result or {}
    status = "succeeded" if job.status == "completed" else job.status
    if status == "completed":
        status = "succeeded"
    report = result.get("report") or {}
    summary = (report.get("summary") or {}).get("headline") or result.get("diagnosis") or job.error or job.status
    coverage = report.get("coverage") or result.get("coverage") or {}
    narrative = (report.get("summary") or {}).get("narrative") or ""
    insufficient = "暂无法判断" in (narrative or "") or "数据不足" in (narrative or "")
    saved: list[dict[str, Any]] = []
    if job.status == "completed" and result:
        saved = store.ingest_analysis_risks(
            result,
            conversation_id=conversation_id,
            schedule_task_id=task.get("id"),
            schedule_run_id=run_id,
            notify_policy=notify_policy_of(task),
        )
    new_count, worsened_count = _risk_counts(saved)
    risk_result = classify_risk_result(
        coverage=coverage if isinstance(coverage, dict) else {},
        new_count=new_count,
        worsened_count=worsened_count,
        insufficient=insufficient,
    )
    if status != "succeeded":
        risk_result = None
        summary = humanize_error(job.error) or summary
    logs = dict(job.progress or {})
    if ml_radar is not None:
        logs["ml_radar"] = ml_radar
    policy = notify_policy_of(task)
    webhook_url = (task.get("webhook_url") or "").strip()
    if (
        status == "succeeded"
        and policy != "none"
        and risk_result in {"new_found", "worsened"}
        and webhook_url
    ):
        from app.core.notify import send_webhook_notification

        top_risks = (result or {}).get("risks") or []
        risk_lines = [
            f"- [{r.get('severity', 'medium')}] {r.get('title') or r.get('object') or '未命名风险'}"
            for r in top_risks[:5]
        ]
        md_lines = [
            f"**巡检任务**：{task.get('name') or '质量巡检'}（{scene_label(task.get('scenario'))}）",
            f"**风险变化**：新增 {new_count} 项，恶化 {worsened_count} 项",
            f"**核心摘要**：{(summary or '见巡检详情')[:260]}",
        ]
        if risk_lines:
            md_lines.append("**重点风险**：\n" + "\n".join(risk_lines))
        delivery = send_webhook_notification(
            webhook_url,
            title=f"质量自动巡检告警：{task.get('name') or '质量巡检'}",
            markdown_text="\n".join(md_lines),
            metadata={
                "task_id": task.get("id"),
                "run_id": run_id,
                "scenario": task.get("scenario"),
                "risk_result": risk_result,
                "new_risk_count": new_count,
                "worsened_count": worsened_count,
            },
        )
        logs["webhook_delivery"] = delivery
    store.finish_task_run(
        run_id,
        status=status,
        job_id=job.id,
        analysis_id=job.analysis_id,
        error=humanize_error(job.error) if job.error else None,
        summary=(summary or "")[:500],
        risk_result=risk_result,
        new_risk_count=new_count if status == "succeeded" else 0,
        worsened_count=worsened_count if status == "succeeded" else 0,
        report=result or None,
        logs=logs,
        conversation_id=conversation_id,
    )


def _job_id(task_id: str) -> str:
    return f"quality-task-{task_id}"


def sync_task_job(task: dict[str, Any]) -> None:
    sched = get_scheduler()
    jid = _job_id(task["id"])
    if sched.get_job(jid):
        sched.remove_job(jid)
    if not task.get("enabled"):
        return
    if not sched.running:
        return
    sched.add_job(
        execute_task,
        trigger=_trigger_for(task),
        args=[task["id"]],
        id=jid,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )


def next_run_time(task: dict[str, Any] | str) -> str | None:
    if isinstance(task, str):
        item = store.get_scheduled_task(task)
        if not item:
            return None
        return next_run_iso(item)
    return next_run_iso(task)


def public_task(task: dict[str, Any], *, latest_run: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dict(task)
    enabled = bool(task.get("enabled"))
    data["enabled"] = enabled
    data["task_status"] = "enabled" if enabled else "paused"
    data["task_status_label"] = task_status_label(enabled)
    data["scenario_label"] = scene_label(task.get("scenario"))
    data["schedule_label"] = schedule_label(task)
    data["window_label"] = window_label(task)
    data["plan_summary"] = plan_summary(task)
    data["notify_policy"] = notify_policy_of(task)
    data["notify_policy_label"] = "仅在发现新增风险或已有风险恶化时提醒" if data["notify_policy"] == "new_or_worsened" else "不产生提醒"
    data["ml_radar_trigger"] = bool(task.get("ml_radar_trigger"))
    data["ml_min_risk_score"] = float(task.get("ml_min_risk_score") or 55.0)
    webhook_url = (task.get("webhook_url") or "").strip()
    data["webhook_url"] = webhook_url or None
    data["notify_channel"] = "webhook" if webhook_url else "in_app_risk"
    data["message_push_enabled"] = bool(webhook_url)
    data["notify_note"] = (
        "已配置外部 Webhook：发现新增或恶化风险时将同步推送至外部群机器人并记录到站内风险中心。"
        if webhook_url and data["notify_policy"] != "none"
        else notify_note(data["notify_policy"])
    )
    data["timezone"] = task.get("timezone") or TIMEZONE_NAME
    nxt = next_run_iso(task) if enabled else None
    data["next_run_time"] = nxt
    data["next_run_time_shanghai"] = to_shanghai_iso(nxt) if nxt else None
    run = latest_run
    if run is None:
        runs = store.list_task_runs(task["id"], limit=1, include_report=False)
        run = runs[0] if runs else None
    if run:
        data["last_run"] = {k: run.get(k) for k in (
            "id", "status", "status_label", "started_at", "started_at_shanghai", "finished_at",
            "finished_at_shanghai", "duration_label", "summary", "risk_result", "risk_result_label",
            "new_risk_count", "trigger", "trigger_label", "window_label", "error_label", "has_report",
            "conversation_id", "analysis_id", "job_id",
        )}
        data["last_run_status"] = run.get("status")
        data["last_run_status_label"] = run.get("status_label")
        data["last_run_summary"] = run.get("summary")
        data["last_risk_result"] = run.get("risk_result")
        data["last_risk_result_label"] = run.get("risk_result_label")
        data["last_new_risk_count"] = run.get("new_risk_count")
        data["last_run_at"] = run.get("started_at")
        data["last_run_at_shanghai"] = run.get("started_at_shanghai")
    else:
        data["last_run"] = None
        data["last_run_summary"] = None
        data["last_risk_result"] = None
        data["last_risk_result_label"] = None
        data["last_new_risk_count"] = None
        data["last_run_at_shanghai"] = to_shanghai_iso(task.get("last_run_at")) if task.get("last_run_at") else None
    return data


_ML_RETRAIN_JOB_ID = "ml-auto-retrain"
_ML_RETRAIN_LOCK = threading.Lock()


def _ml_retrain_schedule_dict(cfg: dict[str, Any]) -> dict[str, Any]:
    freq = str(cfg.get("frequency") or "weekly").lower()
    return {
        "frequency": freq if freq in {"daily", "weekly"} else "weekly",
        "weekdays": [str(cfg.get("weekday") or "sun").lower()],
        "run_time": str(cfg.get("run_time") or "03:00"),
        "timezone": TIMEZONE_NAME,
        "enabled": bool(cfg.get("enabled")),
    }


def public_ml_retrain_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dict(cfg or store.get_ml_retrain_config())
    sched_dict = _ml_retrain_schedule_dict(data)
    nxt = next_run_iso(sched_dict) if data.get("enabled") else None
    data["schedule_label"] = schedule_label(sched_dict)
    data["next_run_time"] = nxt
    data["next_run_time_shanghai"] = to_shanghai_iso(nxt) if nxt else None
    return data


def execute_ml_retrain(*, reason: str = "schedule", created_by: str | None = None) -> dict[str, Any]:
    """执行一次 ML 滚动重训（多实例下由 Redis 分布式锁防重入）。"""
    from app.core.ml.process_ml import MODEL_VERSION, train_real_process_models

    if reason == "schedule":
        from app.core.redis_bus import acquire_lock

        if acquire_lock("ml_retrain_fire", ttl_sec=180) is None:
            logger.info("ML 定时滚动重训已被其他节点抢占，跳过重复执行")
            return {"skipped": True, "reason": "distributed_lock"}

    if not _ML_RETRAIN_LOCK.acquire(blocking=False):
        return {"skipped": True, "reason": "already_running"}

    cfg = store.get_ml_retrain_config()
    pages = int(cfg.get("pages_per_process") or 35)
    try:
        summary = train_real_process_models(
            refresh_snapshot=True,
            pages_per_process=pages,
            trigger=reason,
            created_by=created_by or ("scheduler" if reason == "schedule" else "engineer"),
        )
        return {"ok": True, "summary": summary}
    except Exception as exc:  # noqa: BLE001
        from app.core.ml.real_dataset import sanitize_error_message

        safe_err = sanitize_error_message(exc)
        logger.warning("ML 定时滚动重训失败：%s", safe_err)
        try:
            store.record_ml_training_run(
                model_version=MODEL_VERSION,
                trigger=reason,
                valid_record_count=0,
                status="failed",
                error=safe_err,
                created_by=created_by or ("scheduler" if reason == "schedule" else "engineer"),
            )
        except Exception:
            pass
        return {"ok": False, "error": safe_err}
    finally:
        _ML_RETRAIN_LOCK.release()


def sync_ml_retrain_job(cfg: dict[str, Any] | None = None) -> None:
    if not scheduler_enabled():
        return
    sched = get_scheduler()
    if sched.get_job(_ML_RETRAIN_JOB_ID):
        sched.remove_job(_ML_RETRAIN_JOB_ID)
    data = cfg or store.get_ml_retrain_config()
    if not data.get("enabled") or not sched.running:
        return
    sched_dict = _ml_retrain_schedule_dict(data)
    sched.add_job(
        execute_ml_retrain,
        trigger=_trigger_for(sched_dict),
        kwargs={"reason": "schedule"},
        id=_ML_RETRAIN_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )


def restore_jobs() -> None:
    if not scheduler_enabled():
        return
    sched = get_scheduler()
    for job in list(sched.get_jobs()):
        if str(job.id).startswith("quality-task-") or str(job.id) == _ML_RETRAIN_JOB_ID:
            sched.remove_job(job.id)
    for task in store.list_scheduled_tasks():
        if task.get("enabled"):
            sync_task_job(task)
    try:
        sync_ml_retrain_job()
    except Exception:
        logger.exception("failed to restore ml auto-retrain job")


def start_scheduler() -> None:
    if not scheduler_enabled():
        return
    sched = get_scheduler()
    if not sched.running:
        sched.start()
        try:
            store.mark_stale_runs()
        except Exception:
            logger.exception("failed to mark stale schedule runs")
    restore_jobs()


def stop_scheduler() -> None:
    global _SCHEDULER
    if _SCHEDULER is not None and _SCHEDULER.running:
        _SCHEDULER.shutdown(wait=False)
    _SCHEDULER = None
