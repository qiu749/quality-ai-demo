from __future__ import annotations

import json
import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.agent.llm_client import LLMClientError, chat_completion_turn, parse_completion_turn
from app.main import app


@pytest.fixture
def tool_agent_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.setenv("MOCK_MOM_DB", str(data_dir / "mock_mom.sqlite"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(data_dir / "artifacts"))
    monkeypatch.setenv("LLM_API_KEY", "magpie-quality-ai-demo")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "workbuddy/hy4flash")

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
    sys.argv = ["init_mock_mom", "--pull-n", "80", "--seed", "42"]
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


def test_parse_sse_tool_calls_and_ignores_reasoning():
    sse = (
        'data: {"choices":[{"index":0,"delta":{"reasoning_content":"内部思考不可外露"}}]}\n\n'
        'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"tc-1","type":"function","function":{"name":"get_yield_summary","arguments":"{\\"machine\\":"}}]}}]}\n\n'
        'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"arguments":" \\"EQ-1\\"}"}}]}}]}\n\n'
        'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}]}\n\n'
        "data: [DONE]\n\n"
    )
    turn = parse_completion_turn(sse)
    assert turn["content"] == ""
    assert turn["finish_reason"] == "tool_calls"
    assert len(turn["tool_calls"]) == 1
    assert turn["tool_calls"][0]["id"] == "tc-1"
    assert turn["tool_calls"][0]["function"]["name"] == "get_yield_summary"
    assert json.loads(turn["tool_calls"][0]["function"]["arguments"]) == {"machine": "EQ-1"}


def test_chat_completion_turn_passes_tools_with_stream_true():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        sse = (
            'data: {"choices":[{"index":0,"delta":{"content":"你好，请问需要查什么质量问题？"},"finish_reason":"stop"}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    turn = chat_completion_turn(
        base_url="http://127.0.0.1:3425/v1",
        api_key="magpie-quality-ai-demo",
        model="workbuddy/hy4flash",
        messages=[{"role": "user", "content": "你好"}],
        tools=[{"type": "function", "function": {"name": "get_yield_summary", "parameters": {"type": "object"}}}],
        client=client,
    )
    assert captured["body"]["stream"] is True
    assert captured["body"]["tools"][0]["function"]["name"] == "get_yield_summary"
    assert turn["content"] == "你好，请问需要查什么质量问题？"
    assert turn["tool_calls"] == []


def test_tool_calling_agent_direct_chat_no_tools(tool_agent_env, monkeypatch):
    def fake_turn(**kwargs):
        assert kwargs.get("tools")
        return {"content": "你好！我是质量分析助手，有什么质量问题可以随时告诉我。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"scenario": "led", "task": "你好", "async_mode": False})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "chat"
    assert data["agent_mode"] == "llm_tool_calling"
    assert data["tool_calls"] == []
    assert data["report"] == {}
    assert data["llm_used"] is True
    assert "质量分析助手" in data["reply"]


def test_tool_calling_agent_knowledge_only_returns_chat_with_citations(tool_agent_env, monkeypatch):
    step = {"n": 0}

    def fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_kb_1",
                        "type": "function",
                        "function": {"name": "search_quality_knowledge", "arguments": json.dumps({"query": "金线拉力偏低"})},
                    }
                ],
                "finish_reason": "tool_calls",
            }
        # 第二轮应收到 tool 消息
        assert any(m.get("role") == "tool" and m.get("tool_call_id") == "call_kb_1" for m in kwargs["messages"])
        return {
            "content": "根据参考知识，金线拉力偏低可优先核查线材批次、劈刀状态与来料检验记录（仅供参考，非正式工艺标准）。",
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"scenario": "led", "task": "金线拉力偏低一般怎么排查？", "async_mode": False})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "chat"
    assert data["tool_names"] == ["search_quality_knowledge"]
    assert data["report"] == {}
    assert data["llm_used"] is True
    assert "金线拉力" in data["reply"]


def test_tool_calling_agent_data_tools_builds_structured_report(tool_agent_env, monkeypatch):
    step = {"n": 0}

    def fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_yield_summary", "arguments": "{}"},
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {"name": "analyze_measurement_process", "arguments": "{}"},
                    },
                ],
                "finish_reason": "tool_calls",
            }
        return {
            "content": "本窗口已核对检验合格率与拉力过程数据，建议优先关注距规格下限裕量较小的检验项并继续复核设备差异。",
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"scenario": "led", "task": "帮我看看近期拉力质量风险", "async_mode": False})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "report"
    assert data["agent_mode"] == "llm_tool_calling"
    assert data["analysis_id"] is not None
    assert "get_yield_summary" in data["tool_names"]
    assert "analyze_measurement_process" in data["tool_names"]
    assert data["report"].get("summary")
    assert data["report"].get("metrics")


def test_tool_calling_agent_falls_back_gracefully_on_llm_error(tool_agent_env, monkeypatch):
    def boom(**kwargs):
        raise LLMClientError("网关不可达")

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", boom)
    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"scenario": "led", "task": "你好", "async_mode": False})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "chat"
    assert data["degraded"] is True
    assert "网关不可达" in (data.get("degrade_reason") or "")


def test_collect_signals_localizes_rule_codes_and_verify_items():
    from app.core.agent.report_quality import collect_signals

    state = {
        "results": {
            "get_yield_summary": {
                "data": {"qty": 100, "pass_qty": 80, "fail_qty": 20, "yield_rate": 0.8, "target_yield": 0.92},
                "time_range": {"start_shanghai": "2026-11-25 00:00", "end_shanghai": "2026-12-02 00:00"},
                "coverage_label": "模拟数据",
            },
            "evaluate_quality_rules": {
                "data": {
                    "hits": [
                        {
                            "id": "DEMO-QY-001",
                            "name": "检验合格率低于演示目标",
                            "category": "yield_drop",
                            "risk_type": "良率下降风险",
                            "level": "high",
                            "kind": "已发生异常",
                            "message": "当前窗口检验合格率低于目标。",
                            "investigate": ["get_yield_trend", "detect_trend_anomaly", "group_quality_metrics"],
                        }
                    ]
                }
            },
        }
    }
    sigs = collect_signals(state)
    rule_sig = next(s for s in sigs if s["source"] == "rule")
    assert rule_sig["check_item"] != "yield_drop"
    assert rule_sig["rule_label"] == "良率下降风险"
    assert all("get_yield_trend" not in x and "detect_trend_anomaly" not in x for x in rule_sig["to_verify"])


def test_conversation_title_summarized_by_llm_and_respects_manual_rename(tool_agent_env, monkeypatch):
    from app.core.agent.intent import maybe_update_conversation_title
    from app.db import copilot as conv_store

    monkeypatch.setattr("app.core.agent.intent.chat_completion", lambda **kwargs: "LED金线推拉力过程风险分析")
    conv = conv_store.create_conversation(title="你好", scenario="led")
    updated = maybe_update_conversation_title(
        conv["id"],
        user_text="看看金线推拉力",
        assistant_text="当前窗口管芯推力靠近下限，金线拉力存在设备差异。",
        scenario="led",
        response_type="report",
        background=False,
    )
    assert updated == "LED金线推拉力过程风险分析"
    assert conv_store.get_conversation(conv["id"])["title"] == "LED金线推拉力过程风险分析"

    # 手动重命名后，不再被自动覆盖
    conv_store.rename_conversation(conv["id"], "我的自定义巡检标题")
    skipped = maybe_update_conversation_title(
        conv["id"],
        user_text="再看下产品型号对比",
        assistant_text="已完成产品对比。",
        scenario="led",
        response_type="report",
        background=False,
    )
    assert skipped is None
    assert conv_store.get_conversation(conv["id"])["title"] == "我的自定义巡检标题"


def test_mixed_spec_measurements_do_not_compare_different_spec_products():
    from app.core.quality.compute import analyze_measurements

    rows = []
    for i in range(12):
        rows.append(
            {
                "check_item": "管芯推力",
                "part_model": "LED-2835-A",
                "machine_name": "PB-01",
                "force": 50.0 + (i % 3),
                "min_ok_value": 40.0,
                "max_ok_value": 90.0,
                "check_time": f"2026-11-28T{i:02d}:00:00Z",
            }
        )
        rows.append(
            {
                "check_item": "管芯推力",
                "part_model": "LED-5050-C",
                "machine_name": "PB-01",
                "force": 92.0 + (i % 3),
                "min_ok_value": 70.0,
                "max_ok_value": 140.0,
                "check_time": f"2026-11-28T{i:02d}:30:00Z",
            }
        )
    res = analyze_measurements(rows)
    assert res["available"] is True
    s = res["series"][0]
    assert s["mixed_specs"] is True
    # 不同规格的产品（2835 LSL=40 vs 5050 LSL=70）不得误报 part_model_difference
    assert not any(f.get("type") == "part_model_difference" for f in s["findings"])


def test_rule_signals_do_not_create_empty_process_margin_shell_risk():
    from app.core.agent.report_quality import collect_signals, fallback_recommendations, merge_signals

    state = {
        "results": {
            "get_yield_summary": {
                "data": {"qty": 100, "pass_qty": 75, "fail_qty": 25, "yield_rate": 0.75, "target_yield": 0.92},
                "time_range": {"start_shanghai": "2026-11-25 00:00", "end_shanghai": "2026-12-02 00:00"},
                "coverage_label": "模拟数据",
            },
            "evaluate_quality_rules": {
                "data": {
                    "hits": [
                        {
                            "id": "DEMO-EQ-001",
                            "name": "单台设备合格率明显低于同类",
                            "category": "equipment",
                            "risk_type": "设备质量异常风险",
                            "level": "high",
                            "kind": "已发生异常",
                            "message": "同一窗口内某设备检验合格率明显低于同类设备。",
                            "recommendation": "优先对比偏低设备与同类设备的不良类型。",
                        },
                        {
                            "id": "DEMO-DF-001",
                            "name": "单一不良类型占比过高",
                            "category": "defect_concentration",
                            "risk_type": "不良集中风险",
                            "level": "medium",
                            "kind": "已发生异常",
                            "message": "不良主要集中在少数类型。",
                            "recommendation": "结合设备分组确认不良集中对象。",
                        },
                    ]
                }
            },
        }
    }
    risks = merge_signals(collect_signals(state), state["results"]["get_yield_summary"]["data"])
    assert not any("过程统计信号" in (r.get("title") or "") for r in risks)
    recs = fallback_recommendations(risks)
    assert len(recs["priority"]) <= 2
    assert not any("当前分析窗口 的规格下限" in m for m in recs["methods"])


def test_tool_agent_light_lookup_returns_chat_and_report_uses_llm_title_and_recs(tool_agent_env, monkeypatch):
    # 1. 单点轻量查数 -> 返回 chat
    step = {"n": 0}

    def light_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "get_yield_summary", "arguments": "{}"}}
                ],
                "finish_reason": "tool_calls",
            }
        return {"content": "近一周共抽检 80 条，检验合格率 90.0%。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", light_turn)
    client = TestClient(app)
    r1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "近一周一共抽检了多少条？", "async_mode": False})
    assert r1.status_code == 200
    d1 = r1.json()["data"]
    assert d1["response_type"] == "chat"
    assert d1["report"] == {}
    assert "80" in d1["reply"]

    # 2. 完整质量分析 -> 解析正式标题 + 针对性建议
    step2 = {"n": 0}

    def report_turn(**kwargs):
        step2["n"] += 1
        if step2["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "r1", "type": "function", "function": {"name": "get_yield_summary", "arguments": "{}"}},
                    {"id": "r2", "type": "function", "function": {"name": "analyze_measurement_process", "arguments": "{}"}},
                ],
                "finish_reason": "tool_calls",
            }
        return {
            "content": (
                "报告标题：LED 金线推拉力质量分析\n\n"
                "当前窗口抽检合格率偏低，优先核查 WB-01 机台与管芯推力近限样本。\n\n"
                "建议措施：\n"
                "- 优先复核 WB-01 机台近 48 小时金线拉力抽检记录与焊线来料批次。\n"
                "- 按产品型号分别核对管芯推力规格下限与近限样本分布。"
            ),
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", report_turn)
    r2 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "看看金线推拉力", "async_mode": False})
    assert r2.status_code == 200
    d2 = r2.json()["data"]
    assert d2["response_type"] == "report"
    assert d2["report"]["header"]["name"] == "LED 金线推拉力质量分析"
    assert any("WB-01" in m for m in d2["report"]["recommendation_groups"]["methods"])


def test_job_sse_stream_emits_tool_events_tokens_and_done(tool_agent_env, monkeypatch):
    step = {"n": 0}

    def fake_turn(**kwargs):
        step["n"] += 1
        on_delta = kwargs.get("on_delta")
        if step["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "sse_c1", "type": "function", "function": {"name": "get_yield_summary", "arguments": "{}"}}
                ],
                "finish_reason": "tool_calls",
            }
        if callable(on_delta):
            on_delta("近一周共抽检 ")
            on_delta("80 条。")
        return {"content": "近一周共抽检 80 条。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    started = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "近一周抽检了多少条？", "async_mode": True},
    )
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]
    with client.stream("GET", f"/api/agent/jobs/{job_id}/stream") as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        raw = "".join(resp.iter_text())
    assert "event: tool_start" in raw
    assert "event: tool_end" in raw
    assert "event: token" in raw
    assert "event: done" in raw
    assert "获取检验合格率概览" in raw
    assert "近一周共抽检 " in raw


def _wait_for_job_status(client: TestClient, job_id: str, targets: set[str], timeout_sec: float = 5.0) -> dict:
    import time

    deadline = time.monotonic() + timeout_sec
    last = {}
    while time.monotonic() < deadline:
        r = client.get(f"/api/agent/jobs/{job_id}")
        assert r.status_code == 200
        last = r.json()["data"]
        if last["status"] in targets:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not reach {targets}, last={last.get('status')}")


def test_hitl_clarification_pause_and_resume(tool_agent_env, monkeypatch):
    step = {"n": 0}
    seen_tool_payloads: list[dict] = []

    def fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            # 确认交互模式下已暴露 HITL 工具
            tool_names = [t["function"]["name"] for t in (kwargs.get("tools") or [])]
            assert "ask_user_clarification" in tool_names
            assert "propose_scheduled_patrol" in tool_names
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "hitl_c1",
                        "type": "function",
                        "function": {
                            "name": "ask_user_clarification",
                            "arguments": json.dumps(
                                {
                                    "title": "请确认重点排查维度",
                                    "question": "当前你想优先排查哪一个方向？",
                                    "options": [
                                        {"id": "equip", "label": "按设备机台对比", "description": "找出偏低机台"},
                                        {"id": "force", "label": "按推拉力裕量分析", "description": "检查近限波动"},
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
                "finish_reason": "tool_calls",
            }
        for m in kwargs["messages"]:
            if m.get("role") == "tool" and m.get("tool_call_id") == "hitl_c1":
                seen_tool_payloads.append(json.loads(m["content"]))
        return {
            "content": "已按你选择的「按设备机台对比」方向整理说明。",
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "HITL测试", "scenario": "led"}).json()["data"]
    started = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "帮我查一下", "conversation_id": conv["id"], "async_mode": True},
    )
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]

    waiting = _wait_for_job_status(client, job_id, {"waiting_input"})
    inter = waiting["pending_interaction"]
    assert inter["kind"] == "clarification"
    assert inter["title"] == "请确认重点排查维度"
    assert len(inter["options"]) == 2

    # 刷新会话接口也应携带 pending_interaction，保证刷新不丢 HITL 卡片
    conv_detail = client.get(f"/api/conversations/{conv['id']}").json()["data"]
    asst_msg = [m for m in conv_detail["messages"] if m["role"] == "assistant"][-1]
    assert asst_msg["status"] == "waiting_input"
    assert asst_msg["pending_interaction"]["id"] == inter["id"]

    resp = client.post(
        f"/api/agent/jobs/{job_id}/respond",
        json={"interaction_id": inter["id"], "decision": "reply", "selected_option": "按设备机台对比"},
    )
    assert resp.status_code == 200

    done = _wait_for_job_status(client, job_id, {"completed"})
    assert seen_tool_payloads and seen_tool_payloads[-1]["selected_option"] == "按设备机台对比"
    assert "按设备机台对比" in (done["result"].get("reply") or "")

    # SSE 重放历史事件应包含 hitl_request、hitl_resolved、done
    with client.stream("GET", f"/api/agent/jobs/{job_id}/stream") as stream_resp:
        raw = "".join(stream_resp.iter_text())
    assert "event: hitl_request" in raw
    assert "event: hitl_resolved" in raw
    assert "event: done" in raw


def test_hitl_patrol_approval_creates_and_rejection_skips(tool_agent_env, monkeypatch):
    from app.db import copilot as conv_store

    monkeypatch.setattr("app.core.scheduler.sync_task_job", lambda task: None)

    def make_fake_turn():
        step = {"n": 0}

        def _turn(**kwargs):
            step["n"] += 1
            if step["n"] == 1:
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "patrol_1",
                            "type": "function",
                            "function": {
                                "name": "propose_scheduled_patrol",
                                "arguments": json.dumps(
                                    {
                                        "name": "每日 LED 推拉力巡检",
                                        "scenario": "led",
                                        "instruction": "分析近24小时LED推拉力过程风险",
                                        "frequency": "daily",
                                        "run_time": "08:30",
                                        "window_spec": "last_24h",
                                    },
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                    "finish_reason": "tool_calls",
                }
            tool_msg = next(m["content"] for m in kwargs["messages"] if m.get("role") == "tool")
            parsed = json.loads(tool_msg)
            return {"content": parsed.get("message") or "已处理", "tool_calls": [], "finish_reason": "stop"}

        return _turn

    client = TestClient(app)

    # 1) 拒绝：不得写入 scheduled_tasks
    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", make_fake_turn())
    j1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "每天8点半帮我巡检LED推拉力", "async_mode": True}).json()["data"]["job_id"]
    w1 = _wait_for_job_status(client, j1, {"waiting_input"})
    assert w1["pending_interaction"]["kind"] == "approval"
    r1 = client.post(
        f"/api/agent/jobs/{j1}/respond",
        json={"interaction_id": w1["pending_interaction"]["id"], "decision": "reject"},
    )
    assert r1.status_code == 200
    d1 = _wait_for_job_status(client, j1, {"completed"})
    assert "未批准" in (d1["result"].get("reply") or "")
    assert len(conv_store.list_scheduled_tasks()) == 0

    # 2) 批准：写入 scheduled_tasks
    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", make_fake_turn())
    j2 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "每天8点半帮我巡检LED推拉力", "async_mode": True}).json()["data"]["job_id"]
    w2 = _wait_for_job_status(client, j2, {"waiting_input"})
    r2 = client.post(
        f"/api/agent/jobs/{j2}/respond",
        json={"interaction_id": w2["pending_interaction"]["id"], "decision": "approve"},
    )
    assert r2.status_code == 200
    d2 = _wait_for_job_status(client, j2, {"completed"})
    assert "已获人工批准" in (d2["result"].get("reply") or "")
    tasks = conv_store.list_scheduled_tasks()
    assert len(tasks) == 1
    assert tasks[0]["name"] == "每日 LED 推拉力巡检"


def test_hitl_cancel_and_delete_conversation_wake_immediately(tool_agent_env, monkeypatch):
    def wait_turn(**kwargs):
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": "wait_1",
                    "type": "function",
                    "function": {
                        "name": "ask_user_clarification",
                        "arguments": json.dumps({"question": "请确认？", "options": [{"id": "a", "label": "选项A"}]}),
                    },
                }
            ],
            "finish_reason": "tool_calls",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", wait_turn)
    client = TestClient(app)

    # 1) 等待输入时点击取消 -> 立即退出为 cancelled
    j1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "查一下", "async_mode": True}).json()["data"]["job_id"]
    _wait_for_job_status(client, j1, {"waiting_input"})
    c1 = client.post(f"/api/agent/jobs/{j1}/cancel")
    assert c1.status_code == 200
    done1 = _wait_for_job_status(client, j1, {"cancelled"}, timeout_sec=3.0)
    assert done1["status"] == "cancelled"

    # 2) 删除会话 -> 自动取消该会话内等待中的任务
    conv = client.post("/api/conversations", json={"title": "待删除会话", "scenario": "led"}).json()["data"]
    j2 = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "查一下", "conversation_id": conv["id"], "async_mode": True},
    ).json()["data"]["job_id"]
    _wait_for_job_status(client, j2, {"waiting_input"})
    del_resp = client.delete(f"/api/conversations/{conv['id']}")
    assert del_resp.status_code == 200
    done2 = _wait_for_job_status(client, j2, {"cancelled"}, timeout_sec=3.0)
    assert done2["status"] == "cancelled"


def test_single_tool_exception_is_isolated_and_agent_recovers(tool_agent_env, monkeypatch):
    from app.core.quality import tools as quality_tools

    real_run_tool = quality_tools.run_tool

    def flaky_run_tool(name, **kwargs):
        if name == "get_defect_distribution":
            raise RuntimeError("模拟单工具异常")
        return real_run_tool(name, **kwargs)

    step = {"n": 0}

    def fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {"id": "e1", "type": "function", "function": {"name": "get_defect_distribution", "arguments": "{}"}},
                    {"id": "e2", "type": "function", "function": {"name": "get_yield_summary", "arguments": "{}"}},
                ],
                "finish_reason": "tool_calls",
            }
        # 校验异常工具已以 available=False 反馈给模型，未崩溃
        tool_msgs = [json.loads(m["content"]) for m in kwargs["messages"] if m.get("role") == "tool"]
        assert any(t.get("available") is False and "执行失败" in (t.get("message") or "") for t in tool_msgs)
        return {"content": "不良分布接口本次异常，已基于检验合格率汇总给出结果。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.run_tool", flaky_run_tool)
    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"scenario": "led", "task": "看看良率和不良分布", "async_mode": False})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "report"
    assert any(c["tool"] == "get_defect_distribution" and c["available"] is False for c in data["tool_calls"])


def test_inverted_time_range_returns_400_and_http_cache_evicts(tool_agent_env):
    from app.core.providers.http_cache import HttpTtlCache

    client = TestClient(app)
    bad = client.post(
        "/api/agent/analyze",
        json={
            "scenario": "led",
            "task": "分析近期生产质量",
            "start_time": "2026-12-05T00:00:00Z",
            "end_time": "2026-12-01T00:00:00Z",
            "async_mode": False,
        },
    )
    assert bad.status_code == 400
    assert "开始时间不能晚于结束时间" in bad.json()["message"]

    cache = HttpTtlCache(max_entries=2)
    cache.set("k1", {"v": 1}, ttl_sec=10)
    cache.set("k2", {"v": 2}, ttl_sec=30)
    cache.set("k3", {"v": 3}, ttl_sec=60)
    assert cache.get("k1") is None
    assert cache.get("k2") is not None
    assert cache.get("k3") is not None


def test_retry_job_updates_conversation_message_job_id(tool_agent_env, monkeypatch):
    from app.db import copilot as conv_store

    calls = {"n": 0}

    def fake_turn(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"content": "首次回复。", "tool_calls": [], "finish_reason": "stop"}
        return {"content": "重试后已成功回复。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    monkeypatch.setattr("app.core.agent.intent.chat_completion", lambda **kwargs: "重试测试标题")
    client = TestClient(app)
    conv = client.post("/api/conversations", json={"title": "重试闭环测试", "scenario": "led"}).json()["data"]
    j1 = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "你好", "conversation_id": conv["id"], "async_mode": True},
    ).json()["data"]["job_id"]
    _wait_for_job_status(client, j1, {"completed"})

    retried = client.post(f"/api/agent/jobs/{j1}/retry")
    assert retried.status_code == 200
    j2 = retried.json()["data"]["job_id"]
    assert j2 != j1
    _wait_for_job_status(client, j2, {"completed"})

    msgs = conv_store.get_conversation(conv["id"])["messages"]
    asst = [m for m in msgs if m["role"] == "assistant"][-1]
    assert asst["job_id"] == j2
    assert asst["status"] == "completed"
    assert asst["text"] == "重试后已成功回复。"


def test_inline_xml_tool_calls_parsed_and_stripped_from_reports():
    from app.core.agent.llm_client import extract_inline_xml_tool_calls, strip_leaked_tool_markup
    from app.core.agent.tool_agent import _clean_report_prose

    leaked = (
        "结论：属于单机波动放大。\n"
        "<tool_calls:6124c78e><tool_call:6124c78e>search_quality_knowledge"
        "<arg_key:6124c78e>query</arg_key:6124c78e>"
        "<arg_value:6124c78e>FM-4012WS-450U-G13Z-ELY5 同型号 金球推力偏低 线材 YF-G1-23 排查步骤</arg_value:6124c78e>"
        "<arg_key:6124c78e>keywords</arg_key:6124c78e>"
        '<arg_value:6124c78e>["FM-4012WS-450U-G13Z-ELY5", "YF-G1-23", "BS250G", "推力偏低"]</arg_value:6124c78e>'
        "</tool_call:6124c78e></tool_calls:6124c78e>\n"
        "建议优先核查该机台。"
    )
    clean_text, parsed = extract_inline_xml_tool_calls(leaked)
    assert "<tool_call" not in clean_text
    assert "arg_key" not in clean_text
    assert len(parsed) == 1
    assert parsed[0]["function"]["name"] == "search_quality_knowledge"
    args = json.loads(parsed[0]["function"]["arguments"])
    assert args["query"].startswith("FM-4012WS")
    assert args["keywords"] == ["FM-4012WS-450U-G13Z-ELY5", "YF-G1-23", "BS250G", "推力偏低"]

    assert strip_leaked_tool_markup(leaked) == "结论：属于单机波动放大。\n\n建议优先核查该机台。"
    assert "<tool_call" not in _clean_report_prose(leaked)
    # 未闭合的流式残留片段也必须彻底清除
    unclosed = "正文片段<tool_calls:abc123><tool_call:abc123>search_quality_knowledge<arg_key:abc123>query"
    assert strip_leaked_tool_markup(unclosed) == "正文片段"



