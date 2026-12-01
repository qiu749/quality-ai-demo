from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.schedule_policy import compute_window, next_run_iso, notify_note, plan_summary, schedule_label
from app.core.scheduler import ConcurrentRunError, execute_task, public_task, start_scheduler, stop_scheduler
from app.db import copilot as store
from app.main import app
from app.timeutil import SHANGHAI


def _enable_scheduler():
    import os

    os.environ["QUALITY_SCHEDULER"] = "1"
    start_scheduler()


def _disable_scheduler():
    import os

    stop_scheduler()
    os.environ.pop("QUALITY_SCHEDULER", None)


def test_relative_window_is_recomputed_each_time(prepared_env):
    task = {
        "window_spec": "24h",
        "start_time": "2020-01-01T00:00:00Z",
        "end_time": "2020-01-02T00:00:00Z",
    }
    first = compute_window(task, now=datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc))
    second = compute_window(task, now=datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc))
    assert first != second
    assert first[0] != "2020-01-01T00:00:00Z"
    assert first[1] == "2026-12-01T08:00:00Z"
    assert second[1] == "2026-12-02T10:30:00Z"


def test_plan_summary_and_no_push_channel(prepared_env):
    task = {
        "frequency": "daily",
        "run_time": "08:00",
        "window_spec": "24h",
        "notify_policy": "new_or_worsened",
        "enabled": True,
        "timezone": "Asia/Shanghai",
    }
    text = plan_summary(task, now=datetime(2026, 12, 1, 9, 0, tzinfo=SHANGHAI))
    assert "每天 08:00" in text
    assert "最近 24 小时" in text
    assert "尚未开通消息推送" in text
    assert "已推送" not in text
    assert "邮件" not in notify_note("new_or_worsened")
    public = public_task({
        "id": "preview",
        **task,
        "name": "巡检",
        "scenario": "led",
        "instruction": "识别潜在质量风险",
        "enabled": 1,
    })
    assert public["message_push_enabled"] is False
    assert public["notify_channel"] == "in_app_risk"


def test_weekly_and_interval_labels_and_next_run(prepared_env):
    weekly = {
        "frequency": "weekly",
        "weekdays": ["mon", "wed"],
        "run_time": "14:30",
        "enabled": True,
        "timezone": "Asia/Shanghai",
    }
    assert schedule_label(weekly) == "每周周一、周三 14:30"
    nxt = next_run_iso(weekly, now=datetime(2026, 12, 1, 9, 0, tzinfo=SHANGHAI))
    assert nxt == "2026-12-02T06:30:00Z"
    interval = {"frequency": "interval", "interval_hours": 4, "enabled": True, "timezone": "Asia/Shanghai"}
    assert schedule_label(interval) == "每隔 4 小时"
    nxt_i = next_run_iso(interval, now=datetime(2026, 12, 1, 8, 0, tzinfo=SHANGHAI))
    assert nxt_i == "2026-12-01T04:00:00Z"


def test_history_reports_not_overwritten(prepared_env):
    task = store.create_scheduled_task({"name": "历史隔离", "scenario": "led", "instruction": "识别潜在质量风险", "window_spec": "24h"})
    run1 = store.add_task_run(task["id"], status="running", trigger="manual")
    store.finish_task_run(
        run1["id"],
        status="succeeded",
        summary="第一次结论",
        report={"report": {"summary": {"headline": "第一次结论"}}, "analysis_id": 1},
        risk_result="no_new",
        new_risk_count=0,
    )
    run2 = store.add_task_run(task["id"], status="running", trigger="schedule")
    store.finish_task_run(
        run2["id"],
        status="succeeded",
        summary="第二次结论",
        report={"report": {"summary": {"headline": "第二次结论"}}, "analysis_id": 2},
        risk_result="new_found",
        new_risk_count=1,
    )
    first = store.get_task_run(run1["id"], include_report=True)
    second = store.get_task_run(run2["id"], include_report=True)
    assert first["summary"] == "第一次结论"
    assert first["report"]["report"]["summary"]["headline"] == "第一次结论"
    assert second["summary"] == "第二次结论"
    assert second["report"]["report"]["summary"]["headline"] == "第二次结论"
    assert first["id"] != second["id"]


def test_concurrent_run_lock(prepared_env, monkeypatch):
    task = store.create_scheduled_task({"name": "并发锁", "scenario": "smt", "instruction": "识别潜在质量风险", "window_spec": "24h"})

    def fake_start(request, runner=None, on_complete=None):
        return {"job_id": "job-lock", "status": "running"}

    monkeypatch.setattr("app.core.agent.jobs.start_job", fake_start)
    first = execute_task(task["id"], reason="manual")
    assert first["run"]["status"] == "running"
    with pytest.raises(ConcurrentRunError):
        execute_task(task["id"], reason="manual")
    client = TestClient(app)
    blocked = client.post(f"/api/schedules/{task['id']}/run")
    assert blocked.status_code == 409
    assert "正在执行" in blocked.json()["message"]


def test_overview_and_preview_endpoints(prepared_env):
    _enable_scheduler()
    try:
        client = TestClient(app)
        created = client.post(
            "/api/schedules",
            json={
                "name": "预览巡检",
                "scenario": "led",
                "instruction": "识别潜在质量风险",
                "window_spec": "24h",
                "frequency": "daily",
                "run_time": "08:00",
                "notify_policy": "new_or_worsened",
                "enabled": True,
            },
        ).json()
        assert created["ok"] is True
        assert created["data"]["schedule_label"] == "每天 08:00"
        assert created["data"]["message_push_enabled"] is False
        overview = client.get("/api/schedules/overview").json()["data"]
        assert overview["enabled_task_count"] >= 1
        assert "today_run_count" in overview
        assert "open_risk_count" in overview
        listed = client.get("/api/schedules", params={"status": "enabled"}).json()["data"]
        assert listed["overview"]["enabled_task_count"] == overview["enabled_task_count"]
        assert any(r["id"] == created["data"]["id"] for r in listed["records"])
        preview = client.post(
            "/api/schedules/preview",
            json={"frequency": "daily", "run_time": "09:15", "window_spec": "7d", "notify_policy": "new_or_worsened"},
        ).json()["data"]
        assert "每天 09:15" in preview["plan_summary"]
        assert "最近 7 天" in preview["plan_summary"]
        assert preview["message_push_enabled"] is False
        assert "尚未开通消息推送" in preview["notify_note"]
    finally:
        _disable_scheduler()


def test_create_validates_name(prepared_env):
    client = TestClient(app)
    res = client.post("/api/schedules", json={"name": "  ", "instruction": "识别潜在质量风险"})
    assert res.status_code == 400
    assert res.json()["ok"] is False


def test_stale_running_runs_marked_on_restart(prepared_env):
    import os

    task = store.create_scheduled_task({"name": "重启恢复", "instruction": "识别潜在质量风险", "enabled": True})
    run = store.add_task_run(task["id"], status="running", trigger="schedule")
    os.environ["QUALITY_SCHEDULER"] = "1"
    stop_scheduler()
    start_scheduler()
    try:
        latest = store.get_task_run(run["id"])
        assert latest["status"] == "failed"
        assert "重启" in (latest.get("error") or latest.get("error_label") or "")
        listed = store.list_scheduled_tasks()
        match = [t for t in listed if t["id"] == task["id"]]
        assert len(match) == 1
    finally:
        _disable_scheduler()
