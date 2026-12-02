from __future__ import annotations

import json
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture
def memory_env(tmp_path, monkeypatch):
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
    sys.argv = ["init_mock_mom", "--pull-n", "60", "--seed", "7"]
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


def test_l1_codex_75_percent_threshold_compacts_incrementally(memory_env, monkeypatch):
    from app.core.agent.memory import load_conversation_memory
    from app.db import copilot as conv_store

    compact_calls: list[str] = []

    def fake_compact_llm(**kwargs):
        compact_calls.append(kwargs["messages"][-1]["content"])
        return (
            "- 已查范围：LED 封装近 7 天，重点涉及 BS250G 与 WB-01\n"
            "- 关键数值与风险：BS250G 裕量偏紧，WB-01 抽检合格率偏低\n"
            "- 人工确认与偏好：优先按机台横向对比\n"
            "- 待继续排查：复核 WB-01 焊线来料批次"
        )

    monkeypatch.setattr("app.core.agent.memory.chat_completion", fake_compact_llm)
    conv = conv_store.create_conversation(title="长会话压缩测试", scenario="led")

    # 写入 6 轮（12 条）较长对话
    for i in range(6):
        conv_store.add_message(
            conv["id"],
            role="user",
            text=f"第 {i + 1} 轮追问：请帮我查看 BS250G 和 WB-01 在近期窗口的推拉力过程能力与离群样本细节 " + ("分析细节 " * 25),
        )
        conv_store.add_message(
            conv["id"],
            role="assistant",
            status="completed",
            text=f"第 {i + 1} 轮回复：已核查 BS250G 与 WB-01，当前窗口抽检数据波动偏大，建议继续复核批次与机台差异 " + ("统计证据 " * 30),
        )

    # 1) 预算很大（未到 75%）-> 不触发压缩，保留全部 12 条原文
    summary_none, full_hist = load_conversation_memory(
        conv["id"],
        current_user_text="最新追问",
        budget_tokens=50000,
        trigger_ratio=0.75,
        min_tail_messages=4,
    )
    assert summary_none is None
    assert len(full_hist) == 12
    assert len(compact_calls) == 0

    # 2) 预算设为 1200（75% = 900 tokens，当前已超）-> 触发增量压缩并落库，保留尾窗原文
    summary, tail_hist = load_conversation_memory(
        conv["id"],
        current_user_text="最新追问",
        budget_tokens=1200,
        trigger_ratio=0.75,
        keep_tail_ratio=0.30,
        min_tail_messages=4,
    )
    assert summary and "BS250G" in summary and "WB-01" in summary
    assert 4 <= len(tail_hist) < 12
    assert len(compact_calls) == 1

    # 校验数据库已持久化 summary 与 summary_upto_message_id
    saved_conv = conv_store.get_conversation(conv["id"])
    assert saved_conv["summary"] == summary
    assert saved_conv["summary_upto_message_id"]

    # 3) 再次加载（未超新阈值）-> 直接复用已保存摘要，不再重复调 LLM 压缩
    summary2, tail_hist2 = load_conversation_memory(
        conv["id"],
        current_user_text="再看一眼",
        budget_tokens=4000,
        trigger_ratio=0.75,
        min_tail_messages=4,
    )
    assert summary2 == summary
    assert len(tail_hist2) == len(tail_hist)
    assert len(compact_calls) == 1


def test_l2_memory_crud_dedup_ttl_and_entity_exact_recall(memory_env):
    from app.core.agent.memory import retrieve_long_term_memories, save_long_term_memory
    from app.db import copilot as conv_store

    # 写入两条不同机台的产线背景 + 一条偏好 + 一条已过期记忆
    m_pref = save_long_term_memory(content="平时分析 LED 推拉力时，默认按设备横向对比", category="preference", scenario="led")
    assert m_pref["action"] == "created"
    # 完全相同内容再次写入 -> 自动去重更新，不重复建条
    m_dup = save_long_term_memory(content="平时分析 LED 推拉力时，默认按设备横向对比", category="preference", scenario="led")
    assert m_dup["action"] == "updated"
    assert m_dup["memory"]["id"] == m_pref["memory"]["id"]

    save_long_term_memory(content="WB-01 机台本周正在停机检修，抽检波动可优先排除", category="line_context", scenario="led", ttl_days=7)
    save_long_term_memory(content="WB-02 机台刚更换焊线批次，需重点观察 BS250G", category="line_context", scenario="led", ttl_days=7)
    # 写入一条已过期的记忆（直接构造过期时间）
    conv_store.create_memory(
        content="WB-01 上个月已过期的旧备注",
        category="line_context",
        scenario="led",
        keywords=["WB-01"],
        expires_at="2020-01-01T00:00:00Z",
    )

    # 查询 WB-01：必须召回 WB-01 记忆与 preference，且不召回已过期记录，WB-01 排在 WB-02 之前
    recalled = retrieve_long_term_memories(query="帮我看下 WB-01 机台推力异常", scenario="led", limit=5)
    contents = [r["content"] for r in recalled]
    assert any("WB-01 机台本周正在停机检修" in c for c in contents)
    assert any("默认按设备横向对比" in c for c in contents)
    assert not any("已过期的旧备注" in c for c in contents)
    idx_wb1 = next(i for i, c in enumerate(contents) if "WB-01" in c)
    wb2_indices = [i for i, c in enumerate(contents) if "WB-02" in c]
    if wb2_indices:
        assert idx_wb1 < wb2_indices[0]

    # REST API 全套 CRUD 校验
    client = TestClient(app)
    r_list = client.get("/api/memories")
    assert r_list.status_code == 200
    assert r_list.json()["data"]["overview"]["active"] == 3
    assert r_list.json()["data"]["overview"]["expired"] == 1

    r_create = client.post("/api/memories", json={"content": "重点跟踪 WP100g 裕量", "category": "preference", "scenario": "led"})
    assert r_create.status_code == 200
    mid = r_create.json()["data"]["id"]

    r_patch = client.patch(f"/api/memories/{mid}", json={"enabled": False})
    assert r_patch.status_code == 200
    assert r_patch.json()["data"]["enabled"] is False

    # 停用后不再被召回
    recalled_after = retrieve_long_term_memories(query="看看 WP100g", scenario="led", limit=10)
    assert not any(r["id"] == mid for r in recalled_after)

    r_del = client.delete(f"/api/memories/{mid}")
    assert r_del.status_code == 200


def test_agent_save_memory_cross_session_recall_and_historical_risks(memory_env, monkeypatch):
    from app.db import copilot as conv_store

    # 预置一条历史风险事件用于 L3 联动验证
    conv_store.upsert_risk_from_finding(
        {
            "title": "BS250G 过程裕量偏紧，近限样本偏多",
            "object": "BS250G",
            "check_item": "BS250G",
            "kind": "潜在风险",
            "severity": "medium",
            "evidence": "近限样本占比 28%，过程能力偏低",
        },
        scenario="led",
        evidence_source="真实 MOM",
    )

    # Session 1：用户让 Agent 记住一条跨会话偏好
    step1 = {"n": 0}

    def turn_save(**kwargs):
        step1["n"] += 1
        if step1["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "mem_1",
                        "type": "function",
                        "function": {
                            "name": "save_memory",
                            "arguments": json.dumps(
                                {
                                    "content": "分析 LED 推拉力时优先核查 BS250G 规格裕量并按机台对比",
                                    "category": "preference",
                                    "scenario": "led",
                                },
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
                "finish_reason": "tool_calls",
            }
        return {
            "content": "已为你记住该分析偏好，后续新会话会自动参考，也可在左侧「长期记忆」随时修改或删除。",
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", turn_save)
    client = TestClient(app)
    r1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "记住以后分析LED推拉力优先看BS250G并按机台对比", "async_mode": False})
    assert r1.status_code == 200
    assert r1.json()["data"]["response_type"] == "chat"
    assert "save_memory" in r1.json()["data"]["tool_names"]

    # Session 2（全新会话）：校验系统提示词已自动注入 Session 1 的长期记忆 + L3 历史风险摘要，且可调用 search_historical_risks
    captured_sys: list[str] = []
    step2 = {"n": 0}

    def turn_recall(**kwargs):
        step2["n"] += 1
        if step2["n"] == 1:
            captured_sys.append(kwargs["messages"][0]["content"])
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "risk_1",
                        "type": "function",
                        "function": {
                            "name": "search_historical_risks",
                            "arguments": json.dumps({"query": "BS250G"}),
                        },
                    }
                ],
                "finish_reason": "tool_calls",
            }
        tool_msg = next(m["content"] for m in kwargs["messages"] if m.get("role") == "tool")
        parsed = json.loads(tool_msg)
        assert parsed["ok"] is True
        assert any("BS250G" in (r.get("title") or "") for r in parsed["records"])
        return {
            "content": "历史台账显示 BS250G 过程裕量偏紧已记录为待确认风险。",
            "tool_calls": [],
            "finish_reason": "stop",
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", turn_recall)
    r2 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "BS250G 之前有没有报过风险？", "async_mode": False})
    assert r2.status_code == 200
    d2 = r2.json()["data"]
    assert captured_sys
    assert "优先核查 BS250G 规格裕量并按机台对比" in captured_sys[0]
    assert "历史风险台账摘要" in captured_sys[0]
    assert any("BS250G" in m["content"] for m in d2.get("recalled_memories") or [])
    assert "search_historical_risks" in d2["tool_names"]


def test_1m_context_window_config_health_and_overflow_fallback(memory_env, monkeypatch):
    from app.core.agent.llm_client import LLMClientError
    from app.db import copilot as conv_store

    client = TestClient(app)
    health = client.get("/api/health").json()["data"]
    assert health["llm"]["context_window"] == 1_000_000
    assert health["llm"]["compact_trigger_tokens"] == 750_000
    assert health["llm"]["keep_tail_tokens"] == 250_000

    # 模拟上游模型实际窗口较小返回 maximum context length -> 自动紧急压缩并重试成功
    conv = conv_store.create_conversation(title="超窗兜底测试", scenario="led")
    for i in range(4):
        conv_store.add_message(conv["id"], role="user", text=f"第{i+1}轮：看 BS250G 数据")
        conv_store.add_message(conv["id"], role="assistant", status="completed", text=f"第{i+1}轮回复：BS250G 正常")

    calls = {"n": 0}

    def fake_turn(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMClientError("LLM 接口返回 HTTP 400：maximum context length exceeded")
        assert "上下文超限自动压缩摘要" in kwargs["messages"][0]["content"]
        return {"content": "已自动压缩早期历史并完成回复。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    monkeypatch.setattr("app.core.agent.memory.chat_completion", lambda **kw: "- 已查范围：BS250G\n- 关键数值与风险：无\n- 人工确认与偏好：无\n- 待继续排查：无")

    resp = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "继续聊一下 BS250G", "conversation_id": conv["id"], "async_mode": False},
    )
    assert resp.status_code == 200
    assert calls["n"] == 2
    assert "自动压缩" in (resp.json()["data"].get("reply") or "")


def test_post_turn_memory_extractor_captures_implicit_and_blocks_guesses(memory_env, monkeypatch):
    from app.core.agent.memory import _parse_extracted_items, extract_post_turn_memories
    from app.db import copilot as conv_store

    # 1) 防污染解析器测试：过滤问句和猜测口吻，为 line_context 自动补 7 天 TTL
    parsed = _parse_extracted_items(
        json.dumps(
            [
                {"category": "line_context", "scenario": "led", "content": "WB-04 机台本周停机检修，排查时排除", "ttl_days": None},
                {"category": "verified_note", "scenario": "led", "content": "可能是劈刀磨损导致推力偏低？", "ttl_days": None},
                {"category": "preference", "scenario": "led", "content": "怀疑是胶材过期引起波动", "ttl_days": None},
            ],
            ensure_ascii=False,
        )
    )
    assert len(parsed) == 1
    assert parsed[0]["category"] == "line_context"
    assert parsed[0]["ttl_days"] == 7

    # 2) 当轮未调用 save_memory 且包含隐式产线背景线索 -> Post-turn 自动提取落库，source=auto_extract
    monkeypatch.setattr(
        "app.core.agent.memory.chat_completion",
        lambda **kw: json.dumps(
            [{"category": "line_context", "scenario": "led", "content": "WB-04 机台本周停机维护，不参与设备对标", "ttl_days": 7}],
            ensure_ascii=False,
        ),
    )
    saved = extract_post_turn_memories(
        user_text="顺便说一下 WB-04 这周停机维护，帮我分析一下近期 LED 推拉力质量。",
        assistant_text="已完成分析。",
        scenario="led",
        tool_names=["get_yield_summary", "analyze_measurement_process"],
    )
    assert len(saved) == 1
    assert saved[0]["source"] == "auto_extract"
    assert saved[0]["source_label"] == "后台自动提取"
    assert saved[0]["expires_at"] is not None

    # 3) 若当轮 Agent 已主动调用 save_memory -> 跳过后台重复提取
    skipped = extract_post_turn_memories(
        user_text="记住以后优先看 BS250G",
        scenario="led",
        tool_names=["save_memory"],
    )
    assert skipped == []

    # 4) 纯查数提问无任何偏好/产线线索 -> 不触发提取 LLM
    called = {"n": 0}
    monkeypatch.setattr("app.core.agent.memory.chat_completion", lambda **kw: (called.__setitem__("n", called["n"] + 1) or "[]"))
    none_saved = extract_post_turn_memories(user_text="近7天抽检合格率是多少？", scenario="led", tool_names=["get_yield_summary"])
    assert none_saved == []
    assert called["n"] == 0
    assert len(conv_store.list_memories()) == 1


