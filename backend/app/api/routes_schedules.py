from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.envelope import fail, ok
from app.constants import COPILOT_DISCLAIMER, normalize_scenario
from app.core.auth import (
    PERM_SCHEDULE_MANAGE_ALL,
    PERM_SCHEDULE_READ,
    PERM_SCHEDULE_WRITE,
    AuthUser,
    ensure_scenario_access,
    record_audit,
    require_perm,
)
from app.core.schedule_policy import (
    TIMEZONE_NAME,
    format_run_time,
    interval_hours_of,
    notify_note,
    parse_weekdays,
    plan_summary,
    window_label,
)
from app.core.scheduler import (
    ConcurrentRunError,
    execute_task,
    public_task,
    start_scheduler,
    sync_task_job,
)
from app.db import copilot as store
from app.db.analyses import get_analysis

router = APIRouter(tags=["schedules"])


class ScheduleCreate(BaseModel):
    name: str = "质量巡检"
    scenario: str = "led"
    instruction: str = "识别潜在质量风险"
    start_time: str | None = None
    end_time: str | None = None
    window_spec: str = "24h"
    frequency: str = "daily"
    run_time: str = "08:00"
    weekdays: list[str] | str | None = None
    interval_hours: int | None = None
    timezone: str = TIMEZONE_NAME
    notify_policy: str = "new_or_worsened"
    webhook_url: str | None = None
    ml_radar_trigger: bool = False
    ml_min_risk_score: float = Field(default=55.0, ge=20.0, le=95.0)
    enabled: bool = True
    conversation_id: str | None = None


class ScheduleUpdate(BaseModel):
    name: str | None = None
    scenario: str | None = None
    instruction: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    window_spec: str | None = None
    frequency: str | None = None
    run_time: str | None = None
    weekdays: list[str] | str | None = None
    interval_hours: int | None = None
    timezone: str | None = None
    notify_policy: str | None = None
    webhook_url: str | None = None
    ml_radar_trigger: bool | None = None
    ml_min_risk_score: float | None = Field(default=None, ge=20.0, le=95.0)
    enabled: bool | None = None
    conversation_id: str | None = None


class WebhookTestRequest(BaseModel):
    webhook_url: str = Field(..., min_length=8)


class SchedulePreview(BaseModel):
    window_spec: str = "24h"
    frequency: str = "daily"
    run_time: str = "08:00"
    weekdays: list[str] | str | None = None
    interval_hours: int | None = 1
    timezone: str = TIMEZONE_NAME
    notify_policy: str = "new_or_worsened"
    enabled: bool = True


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    data = dict(payload)
    if data.get("scenario"):
        data["scenario"] = normalize_scenario(data["scenario"])
    if data.get("run_time"):
        data["run_time"] = format_run_time(data["run_time"])
    if data.get("weekdays") is not None:
        data["weekdays"] = parse_weekdays(data["weekdays"])
    if data.get("timezone") in (None, ""):
        data["timezone"] = TIMEZONE_NAME
    policy = data.get("notify_policy")
    if policy not in (None, "new_or_worsened", "none"):
        data["notify_policy"] = "new_or_worsened"
    freq = (data.get("frequency") or "").strip().lower()
    if freq == "hourly":
        data["frequency"] = "interval"
        data["interval_hours"] = data.get("interval_hours") or 1
    return data


def _validate(payload: dict[str, Any], *, partial: bool = False) -> str | None:
    if not partial or "name" in payload:
        if not (payload.get("name") or "").strip():
            return "请填写任务名称"
    if not partial or "instruction" in payload:
        if not (payload.get("instruction") or "").strip():
            return "请填写分析指令"
    freq = (payload.get("frequency") or "daily").strip().lower()
    if freq == "weekly" and "weekdays" in payload:
        if not parse_weekdays(payload.get("weekdays")):
            return "请选择至少一天作为每周执行日"
    if freq == "interval" and payload.get("interval_hours") is not None:
        try:
            if int(payload["interval_hours"]) < 1:
                return "间隔小时数至少为 1"
        except (TypeError, ValueError):
            return "间隔小时数无效"
    if "webhook_url" in payload and payload.get("webhook_url"):
        from app.core.notify import validate_webhook_url

        ok_url, err_msg = validate_webhook_url(str(payload.get("webhook_url") or ""))
        if not ok_url:
            return err_msg
    return None


def _filter_tasks(records: list[dict[str, Any]], status: str | None) -> list[dict[str, Any]]:
    key = (status or "all").strip().lower()
    if key in {"", "all", "全部", "全部任务"}:
        return records
    out = []
    for item in records:
        enabled = bool(item.get("enabled"))
        last = item.get("last_run_status") or (item.get("last_run") or {}).get("status")
        if key in {"enabled", "已启用"} and enabled:
            out.append(item)
        elif key in {"paused", "disabled", "已暂停"} and not enabled:
            out.append(item)
        elif key in {"failed", "异常", "执行异常"} and last in {"failed", "error"}:
            out.append(item)
    return out


def _assert_task_manage(task: dict[str, Any] | None, user: AuthUser) -> dict[str, Any]:
    if not task:
        raise HTTPException(status_code=404, detail="巡检任务不存在")
    ensure_scenario_access(user, task.get("scenario"))
    if user.auth_enabled and not user.has_perm(PERM_SCHEDULE_MANAGE_ALL):
        creator = task.get("created_by")
        if creator and creator != user.username:
            raise HTTPException(status_code=403, detail="仅创建人或质量主管及以上可修改/删除该巡检任务")
    return task


@router.get("/schedules/overview")
def schedules_overview(_user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ))):
    start_scheduler()
    return ok(store.schedule_overview(), disclaimer=COPILOT_DISCLAIMER)


@router.post("/schedules/test-webhook")
def test_schedule_webhook(
    req: WebhookTestRequest,
    _user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    from app.core.notify import send_webhook_notification, validate_webhook_url

    ok_url, err_msg = validate_webhook_url(req.webhook_url)
    if not ok_url:
        return fail(err_msg, status_code=400)
    res = send_webhook_notification(
        req.webhook_url,
        title="Quality AI Copilot 巡检 Webhook 测试",
        markdown_text="**状态**：连通性测试成功。\n后续巡检发现新增风险或已有风险恶化时，将自动推送摘要到此渠道。",
    )
    if not res.get("ok"):
        return fail(res.get("message") or "Webhook 推送失败", status_code=502, data=res)
    return ok(res, message=res.get("message") or "测试推送成功", disclaimer=COPILOT_DISCLAIMER)


@router.post("/schedules/preview")
def schedules_preview(
    req: SchedulePreview,
    _user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ)),
):
    payload = _normalize_payload(req.model_dump())
    payload["enabled"] = True
    summary = plan_summary(payload)
    from app.core.schedule_policy import next_run_iso, schedule_label
    from app.timeutil import to_shanghai_iso

    nxt = next_run_iso(payload)
    return ok(
        {
            "plan_summary": summary,
            "schedule_label": schedule_label(payload),
            "window_label": window_label(payload),
            "next_run_time": nxt,
            "next_run_time_shanghai": to_shanghai_iso(nxt) if nxt else None,
            "timezone": payload.get("timezone") or TIMEZONE_NAME,
            "notify_note": notify_note(payload.get("notify_policy")),
            "message_push_enabled": False,
        },
        disclaimer=COPILOT_DISCLAIMER,
    )


@router.get("/schedules")
def list_schedules(
    status: str | None = Query(default=None),
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ)),
):
    start_scheduler()
    records = [public_task(item) for item in store.list_scheduled_tasks()]
    if user.auth_enabled and not user.is_admin:
        records = [r for r in records if user.can_access_scenario(r.get("scenario"))]
    records = _filter_tasks(records, status)
    overview = store.schedule_overview()
    return ok({"records": records, "overview": overview}, disclaimer=COPILOT_DISCLAIMER)


@router.post("/schedules")
def create_schedule(
    req: ScheduleCreate,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    start_scheduler()
    payload = _normalize_payload(req.model_dump())
    ensure_scenario_access(user, payload.get("scenario"))
    error = _validate(payload)
    if error:
        return fail(error, status_code=400)
    if user.auth_enabled:
        payload["created_by"] = user.username
    item = store.create_scheduled_task(payload)
    sync_task_job(item)
    if user.auth_enabled:
        record_audit(user, action="schedule.create", resource_type="scheduled_task", resource_id=item["id"], detail={"name": item.get("name")}, request=request)
    return ok(public_task(item or {}), message="已创建巡检任务", disclaimer=COPILOT_DISCLAIMER)


@router.get("/schedules/{task_id}")
def schedule_detail(task_id: str, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ))):
    start_scheduler()
    item = store.get_scheduled_task(task_id)
    if not item:
        return fail("巡检任务不存在", status_code=404)
    ensure_scenario_access(user, item.get("scenario"))
    runs = store.list_task_runs(task_id, limit=50, include_report=False)
    latest = None
    latest_report = None
    if runs:
        latest = store.get_task_run(runs[0]["id"], include_report=True)
        latest_report = (latest or {}).get("report")
        if latest_report is None and latest and latest.get("analysis_id"):
            latest_report = get_analysis(int(latest["analysis_id"]))
    data = public_task(item, latest_run=latest)
    data["runs"] = runs
    data["latest_run"] = latest
    data["latest_report"] = latest_report
    data["risks"] = store.list_task_risks(task_id, conversation_id=item.get("conversation_id"))
    return ok(data, disclaimer=COPILOT_DISCLAIMER)


@router.patch("/schedules/{task_id}")
def schedule_update(
    task_id: str,
    req: ScheduleUpdate,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    start_scheduler()
    _assert_task_manage(store.get_scheduled_task(task_id), user)
    payload = {k: v for k, v in req.model_dump().items() if v is not None}
    payload = _normalize_payload(payload)
    if payload.get("scenario"):
        ensure_scenario_access(user, payload.get("scenario"))
    error = _validate(payload, partial=True)
    if error:
        return fail(error, status_code=400)
    item = store.update_scheduled_task(task_id, payload)
    sync_task_job(item or {})
    if user.auth_enabled:
        record_audit(user, action="schedule.update", resource_type="scheduled_task", resource_id=task_id, request=request)
    return ok(public_task(item or {}), message="已更新巡检任务", disclaimer=COPILOT_DISCLAIMER)


@router.delete("/schedules/{task_id}")
def schedule_delete(
    task_id: str,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    start_scheduler()
    _assert_task_manage(store.get_scheduled_task(task_id), user)
    store.update_scheduled_task(task_id, {"enabled": False})
    store.delete_scheduled_task(task_id)
    from app.core.scheduler import get_scheduler, _job_id

    sched = get_scheduler()
    jid = _job_id(task_id)
    if sched.get_job(jid):
        sched.remove_job(jid)
    if user.auth_enabled:
        record_audit(user, action="schedule.delete", resource_type="scheduled_task", resource_id=task_id, request=request)
    return ok({"id": task_id, "deleted": True}, message="已删除巡检任务", disclaimer=COPILOT_DISCLAIMER)


@router.post("/schedules/{task_id}/enable")
def schedule_enable(task_id: str, request: Request, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE))):
    return schedule_update(task_id, ScheduleUpdate(enabled=True), request, user)


@router.post("/schedules/{task_id}/disable")
def schedule_disable(task_id: str, request: Request, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE))):
    return schedule_update(task_id, ScheduleUpdate(enabled=False), request, user)


@router.post("/schedules/{task_id}/run")
def schedule_run_now(
    task_id: str,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    start_scheduler()
    _assert_task_manage(store.get_scheduled_task(task_id), user)
    try:
        data = execute_task(task_id, reason="manual")
    except ConcurrentRunError as exc:
        return fail(str(exc), status_code=409)
    except ValueError as exc:
        return fail(str(exc), status_code=400)
    if user.auth_enabled:
        record_audit(user, action="schedule.run_manual", resource_type="scheduled_task", resource_id=task_id, request=request)
    return ok(data, message="已开始立即执行", disclaimer=COPILOT_DISCLAIMER)


@router.get("/schedules/{task_id}/runs")
def schedule_runs(task_id: str, limit: int = 50, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ))):
    task = store.get_scheduled_task(task_id)
    if not task:
        return fail("巡检任务不存在", status_code=404)
    ensure_scenario_access(user, task.get("scenario"))
    return ok({"records": store.list_task_runs(task_id, limit=limit, include_report=False)}, disclaimer=COPILOT_DISCLAIMER)


@router.get("/schedules/{task_id}/runs/{run_id}")
def schedule_run_detail(task_id: str, run_id: str, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ))):
    task = store.get_scheduled_task(task_id)
    if not task:
        return fail("巡检任务不存在", status_code=404)
    ensure_scenario_access(user, task.get("scenario"))
    run = store.get_task_run(run_id, include_report=True)
    if not run or run.get("task_id") != task_id:
        return fail("执行记录不存在", status_code=404)
    report = run.get("report")
    if report is None and run.get("analysis_id"):
        report = get_analysis(int(run["analysis_id"]))
        run["report"] = report
        run["has_report"] = bool(report)
    return ok(run, disclaimer=COPILOT_DISCLAIMER)


@router.post("/schedules/{task_id}/runs/{run_id}/retry")
def schedule_run_retry(
    task_id: str,
    run_id: str,
    request: Request,
    user: AuthUser = Depends(require_perm(PERM_SCHEDULE_WRITE)),
):
    start_scheduler()
    _assert_task_manage(store.get_scheduled_task(task_id), user)
    run = store.get_task_run(run_id, include_report=False)
    if not run or run.get("task_id") != task_id:
        return fail("执行记录不存在", status_code=404)
    try:
        data = execute_task(task_id, reason="retry")
    except ConcurrentRunError as exc:
        return fail(str(exc), status_code=409)
    if user.auth_enabled:
        record_audit(user, action="schedule.run_retry", resource_type="scheduled_task", resource_id=task_id, request=request)
    return ok(data, message="已开始重新执行", disclaimer=COPILOT_DISCLAIMER)


@router.get("/schedules/{task_id}/risks")
def schedule_risks(task_id: str, user: AuthUser = Depends(require_perm(PERM_SCHEDULE_READ))):
    item = store.get_scheduled_task(task_id)
    if not item:
        return fail("巡检任务不存在", status_code=404)
    return ok({"records": store.list_task_risks(task_id, conversation_id=item.get("conversation_id"))}, disclaimer=COPILOT_DISCLAIMER)
