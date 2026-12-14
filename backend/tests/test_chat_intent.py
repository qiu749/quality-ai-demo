from __future__ import annotations

import sys
import time

import pytest
from fastapi.testclient import TestClient

from app.core.agent.intent import classify_user_intent
from app.main import app


@pytest.fixture
def chat_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.setenv("AUTH_MODE", "off")
    monkeypatch.setenv("MOCK_MOM_DB", str(data_dir / "mock_mom.sqlite"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(data_dir / "artifacts"))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")

    from app.config import get_settings
    from app.core.agent.analyze import reset_analyze_graph
    from app.core.agent.checkpoint import reset_checkpointer
    from app.core.providers.base import reset_provider
    from app.core.providers.http_cache import reset_caches

    get_settings.cache_clear()
    reset_provider()
    reset_caches()
    reset_analyze_graph()
    reset_checkpointer()

    from scripts.init_mock_mom import main as init_main

    argv = sys.argv
    sys.argv = ["init_mock_mom", "--pull-n", "60", "--seed", "42"]
    try:
        init_main()
    finally:
        sys.argv = argv

    yield get_settings()

    get_settings.cache_clear()
    reset_provider()
    reset_caches()
    reset_analyze_graph()
    reset_checkpointer()


def test_classify_user_intent_distinguishes_chat_and_analysis():
    assert classify_user_intent("你好") == ("chat", "greeting")
    assert classify_user_intent("你好！") == ("chat", "greeting")
    assert classify_user_intent("Hello") == ("chat", "greeting")
    assert classify_user_intent("在吗？") == ("chat", "greeting")
    assert classify_user_intent("你是谁") == ("chat", "help")
    assert classify_user_intent("你能做什么？") == ("chat", "help")
    assert classify_user_intent("谢谢") == ("chat", "thanks")
    assert classify_user_intent("好的，明白了") == ("chat", "thanks")
    assert classify_user_intent("讲个笑话") == ("chat", "general")

    # 打招呼但附带明确质量分析请求时，仍进入分析
    assert classify_user_intent("你好，帮我分析近一周的拉力趋势")[0] == "analysis"
    assert classify_user_intent("分析近期生产质量")[0] == "analysis"
    assert classify_user_intent("对比不同设备质量表现")[0] == "analysis"
    assert classify_user_intent("识别潜在质量风险")[0] == "analysis"

    # 带 case_id、筛选条件或 force_analysis（定时巡检）强制走分析
    assert classify_user_intent("你好", case_id="smt-equipment-concentration")[0] == "analysis"
    assert classify_user_intent("你好", filters={"machine": "EQ-1"})[0] == "analysis"
    assert classify_user_intent("你好", force_analysis=True)[0] == "analysis"


def test_greeting_returns_chat_reply_without_report_or_risks(chat_env):
    client = TestClient(app)
    before_analyses = len(client.get("/api/analyses").json()["data"]["records"])
    before_risks = len(client.get("/api/risk-events").json()["data"]["records"])

    conv = client.post("/api/conversations", json={"title": "新的分析", "scenario": "led"}).json()["data"]
    resp = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "led",
            "task": "你好",
            "conversation_id": conv["id"],
            "async_mode": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    data = body["data"]
    assert data["response_type"] == "chat"
    assert data["tool_calls"] == []
    assert data["tool_names"] == []
    assert data["report"] == {}
    assert data["risks"] == []
    assert data.get("analysis_id") is None
    assert "你好" in data["reply"]
    assert data["suggestions"]

    # 不污染分析报告历史与风险事件库
    after_analyses = len(client.get("/api/analyses").json()["data"]["records"])
    after_risks = len(client.get("/api/risk-events").json()["data"]["records"])
    assert after_analyses == before_analyses
    assert after_risks == before_risks

    # 会话历史正确保存并可恢复
    detail = client.get(f"/api/conversations/{conv['id']}").json()["data"]
    assert len(detail["messages"]) == 2
    assert detail["messages"][0]["role"] == "user"
    assert detail["messages"][0]["text"] == "你好"
    assert detail["messages"][1]["role"] == "assistant"
    assert detail["messages"][1]["status"] == "completed"
    assert detail["messages"][1]["result"]["response_type"] == "chat"
    assert detail["messages"][1]["text"] == data["reply"]


def test_greeting_async_job_completes_as_chat(chat_env):
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "新的分析", "scenario": "led"}).json()["data"]
    started = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "led",
            "task": "你能做什么？",
            "conversation_id": conv["id"],
            "async_mode": True,
        },
    )
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]
    job = None
    for _ in range(40):
        polled = client.get(f"/api/agent/jobs/{job_id}").json()["data"]
        if polled["status"] in {"completed", "failed", "cancelled"}:
            job = polled
            break
        time.sleep(0.05)
    assert job is not None
    assert job["status"] == "completed"
    assert job["analysis_id"] is None
    assert job["result"]["response_type"] == "chat"
    assert job["result"]["report"] == {}
    assert job["result"]["tool_calls"] == []


def test_greeting_plus_quality_request_still_runs_report(chat_env):
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "新的分析", "scenario": "led"}).json()["data"]
    resp = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "led",
            "task": "你好，帮我分析近期生产质量",
            "conversation_id": conv["id"],
            "async_mode": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "report"
    assert data["analysis_id"] is not None
    assert "get_yield_summary" in data["tool_names"]
    assert data["report"].get("summary")
