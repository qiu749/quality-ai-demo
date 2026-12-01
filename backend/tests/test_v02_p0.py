from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.core.agent.analyze import run_analysis
from app.core.agent.checkpoint import get_checkpointer
from app.db import copilot as store
from app.main import app


def test_conversation_crud_and_refresh_restore(prepared_env):
    client = TestClient(app)
    created = client.post("/api/conversations", json={"title": "新的分析", "scenario": "led"}).json()
    assert created["ok"] is True
    conv_id = created["data"]["id"]
    thread_id = created["data"]["thread_id"]
    assert thread_id

    renamed = client.patch(f"/api/conversations/{conv_id}", json={"title": "本周拉力巡检"}).json()
    assert renamed["data"]["title"] == "本周拉力巡检"

    listed = client.get("/api/conversations").json()
    ids = [r["id"] for r in listed["data"]["records"]]
    assert conv_id in ids

    # 写入消息后，再次获取应能恢复，不依赖前端内存
    store.add_message(conv_id, role="user", text="识别潜在质量风险")
    store.add_message(conv_id, role="assistant", text="检验合格率结论", status="completed", result={"diagnosis": "ok"})
    detail = client.get(f"/api/conversations/{conv_id}").json()["data"]
    assert len(detail["messages"]) == 2
    assert detail["messages"][0]["text"] == "识别潜在质量风险"
    assert detail["messages"][1]["result"]["diagnosis"] == "ok"

    deleted = client.delete(f"/api/conversations/{conv_id}").json()
    assert deleted["ok"] is True
    missing = client.get(f"/api/conversations/{conv_id}")
    assert missing.status_code == 404


def test_analyze_persists_to_conversation_and_checkpointer(prepared_env):
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "新的分析", "scenario": "smt"}).json()["data"]
    # 使用 SMT 模拟案例窗口，便于在测试环境稳定跑通
    from app.core.quality.cases import get_case

    case = get_case("smt-equipment-concentration")
    body = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "smt",
            "task": "分析近期生产质量",
            "start_time": case["start_time"],
            "end_time": case["end_time"],
            "case_id": case["id"],
            "conversation_id": conv["id"],
            "async_mode": False,
        },
    ).json()
    assert body["ok"] is True
    result = body["data"]
    assert result.get("thread_id") or conv["thread_id"]
    report = result.get("report") or {}
    assert "summary" in report
    assert "metrics" in report
    assert "findings" in report
    narrative = (report.get("summary") or {}).get("narrative") or result.get("diagnosis") or ""
    for banned in ("GetFGYieldRate", "fail_qty", "incomplete", "SYSTEM_PROMPT"):
        assert banned not in narrative
    assert "生产良率" not in (report.get("metrics") or {}).get("inspection_pass_rate_label", "")
    public = " ".join(
        [
            narrative,
            (report.get("summary") or {}).get("quality_status") or "",
        ]
    )
    assert "无风险" not in public or "不能" in public or "不是" in public or "暂无法判断" in public

    detail = client.get(f"/api/conversations/{conv['id']}").json()["data"]
    assert len(detail["messages"]) >= 2
    assert detail["messages"][0]["role"] == "user"
    assert any(m.get("role") == "assistant" and m.get("result") for m in detail["messages"])

    saver = get_checkpointer()
    cfg = {"configurable": {"thread_id": conv["thread_id"]}}
    snapped = saver.get(cfg)
    assert snapped is not None


def test_structured_report_keeps_tools_and_groups_findings(prepared_env, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.core.providers.base import ProviderResult
    from app.core.providers.mock_mom import MockMOMProvider

    start = datetime(2026, 11, 20, tzinfo=timezone.utc)

    def fake_list(self, **kwargs):
        recs = []
        for i in range(24):
            ts = start + timedelta(hours=i)
            recs.append(
                {
                    "id": 80000 + i,
                    "check_time": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "result": "OK",
                    "force": 8.2 if i % 2 == 0 else 55.0,
                    "min_ok_value": 6 if i % 2 == 0 else 30,
                    "process_type": 1,
                    "test_type": 2 if i % 2 == 0 else 1,
                    "check_item": "WP100g" if i % 2 == 0 else "BS250G",
                    "machine_name": "EQ-A",
                    "part_model": "LED-X",
                    "batch_no": "LOT-A",
                }
            )
        return ProviderResult(records=recs, source="mock", source_label="模拟 MOM", connected=True, total=24)

    monkeypatch.setattr(MockMOMProvider, "list_pull_force", fake_list)
    result = run_analysis(
        scenario="led",
        task="识别潜在质量风险",
        start_time="2026-11-20T00:00:00Z",
        end_time="2026-11-22T00:00:00Z",
        provider=MockMOMProvider(),
        thread_id="thread-struct-1",
    )
    report = result["report"]
    assert set(report) >= {"summary", "metrics", "findings", "charts", "evidence", "recommendations", "limitations"}
    assert "analyze_measurement_process" in result["tool_names"]
    charts = report.get("charts") or []
    # 不同测量项目不得混在同一分布图中
    dist = [c for c in charts if c.get("type") == "measurement_distribution"]
    labels = [c.get("title") or c.get("check_item") or "" for c in dist]
    if len(dist) >= 2:
        joined = " ".join(labels)
        assert "WP100g" in joined and "BS250G" in joined
    narrative = report["summary"]["narrative"]
    assert "GetFGYieldRate" not in narrative
    assert "234863" not in narrative
    assert len(report.get("findings") or []) <= 5
    details = report.get("details") or {}
    assert "GetFGYieldRate" in (details.get("yield_note") or "")


def test_insufficient_data_is_unknown_not_risk_event(prepared_env):
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "空窗口", "scenario": "led"}).json()["data"]
    body = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "led",
            "task": "分析近期生产质量",
            "start_time": "2020-01-01T00:00:00Z",
            "end_time": "2020-01-02T00:00:00Z",
            "conversation_id": conv["id"],
            "async_mode": False,
        },
    ).json()
    assert body["ok"] is True
    result = body["data"]
    text = (result.get("report") or {}).get("summary", {}).get("narrative") or result.get("diagnosis") or ""
    assert "暂无法判断" in text
    assert "无风险" not in text or "不能" in text
    risks = client.get("/api/risk-events").json()["data"]["records"]
    # 该空窗口不得落下确定性质量风险
    assert all(not (r.get("conversation_id") == conv["id"] and r.get("kind") in {"已发生异常", "潜在风险"}) for r in risks)


def test_schedule_create_run_now_and_restore(prepared_env):
    import os

    os.environ["QUALITY_SCHEDULER"] = "1"
    from app.core.scheduler import restore_jobs, start_scheduler, stop_scheduler, public_task

    start_scheduler()
    client = TestClient(app)
    from app.core.quality.cases import get_case

    case = get_case("smt-equipment-concentration")
    created = client.post(
        "/api/schedules",
        json={
            "name": "每日 SMT 巡检",
            "scenario": "smt",
            "instruction": "识别潜在质量风险",
            "start_time": case["start_time"],
            "end_time": case["end_time"],
            "window_spec": "custom",
            "frequency": "daily",
            "enabled": True,
        },
    ).json()
    assert created["ok"] is True
    task_id = created["data"]["id"]
    assert created["data"].get("next_run_time") or created["data"]["enabled"]

    ran = client.post(f"/api/schedules/{task_id}/run").json()
    assert ran["ok"] is True
    job_id = ran["data"]["job"]["job_id"]
    # 等待异步 job 完成
    deadline = time.time() + 60
    status = None
    while time.time() < deadline:
        job = client.get(f"/api/agent/jobs/{job_id}").json()
        status = job["data"]["status"]
        if status in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.4)
    assert status == "completed"
    runs = client.get(f"/api/schedules/{task_id}/runs").json()["data"]["records"]
    assert runs
    assert any(r["status"] in {"succeeded", "completed", "running"} for r in runs)

    # 模拟进程重启：关闭调度器再恢复，任务仍在且不会重复注册
    stop_scheduler()
    start_scheduler()
    restore_jobs()
    listed = client.get("/api/schedules").json()["data"]["records"]
    match = [t for t in listed if t["id"] == task_id]
    assert len(match) == 1
    assert match[0]["enabled"] is True
    os.environ.pop("QUALITY_SCHEDULER", None)
    stop_scheduler()


def test_risk_events_dedup_and_status(prepared_env):
    finding = {
        "title": "BS250G均值接近规格下限",
        "object": "BS250G",
        "kind": "潜在风险",
        "level": "medium",
        "risk_type": "near_lsl",
        "check_item": "BS250G",
        "evidence": "均值接近下限",
        "phenomenon": "均值接近下限",
    }
    first = store.upsert_risk_from_finding(finding, scenario="led", analysis_id=1)
    second = store.upsert_risk_from_finding(finding, scenario="led", analysis_id=2)
    assert first is not None and second is not None
    assert first["id"] == second["id"]
    assert second["occurrence_count"] == 2
    # 数据不足不得落库
    assert store.upsert_risk_from_finding(
        {"title": "当前窗口质量风险", "object": "窗口", "kind": "暂无法判断", "risk_type": "insufficient_evidence"},
        scenario="led",
    ) is None
    client = TestClient(app)
    updated = client.patch(f"/api/risk-events/{first['id']}", json={"status": "跟踪中"}).json()
    assert updated["data"]["status"] == "tracking"
    assert updated["data"]["status_label"] == "跟踪中"
