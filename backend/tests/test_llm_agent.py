"""Agent LLM 客户端与降级行为。HTTP 全部打桩，不依赖本机 Magpie。"""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import get_settings
from app.core.agent.graph import run_agent
from app.core.agent.llm_client import LLMClientError, USER_AGENT, chat_completion, parse_completion_body


NEAR_LIMIT_PRED = {
    "prediction_id": 17,
    "barcode": "BC100717",
    "wo_no": "5101-261126024",
    "test_type_label": "管芯推力",
    "check_item": "管芯推力",
    "check_time": "2026-11-26T01:00:00Z",
    "predicted_force": 76.795,
    "predicted_status": "接近边界",
    "min_ok_value": 70,
    "max_ok_value": 200,
    "safe_point": 90,
    "pass_force": 70,
    "actual_force": 82.1,
    "shap": {
        "top": [
            {"name": "min_ok_value", "raw": 70, "shap": -1.234},
            {"name": "powder_max_rel_dev", "raw": 0.08, "shap": 0.456},
        ]
    },
}

NEAR_LIMIT_EVIDENCE = {
    "powder": {
        "matched": True,
        "message": "配粉已按工单对齐（演示）。",
        "features": {"has_powder": 1, "powder_max_rel_dev": 0.08},
    },
    "tracking": {
        "steps": [{"step_code": "PB", "step_name": "固晶"}, {"step_code": "PC", "step_name": "点胶"}],
        "missing_steps": [],
        "message": "过站齐全（演示）。",
    },
    "adhesive": {"items": [{"step_name": "点胶", "material_name": "演示胶材"}]},
    "spc": {"records": [{"spc_value": 12.0, "lcl": 1.0, "ucl": 10.0, "result": "超控制限"}]},
}

MODEL_TEXT = "【模型诊断】请对照规格下限与 DEMO 规则，这不是工厂正式 SOP，也不能当成已证实根因。"


@pytest.fixture
def no_llm_env(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def llm_env(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "magpie-quality-ai-demo")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "workbuddy/hy4flash")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_parse_sse_and_json_bodies():
    sse = (
        'data: {"choices":[{"delta":{"content":"诊断"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"文本"}}]}\n\n'
        "data: [DONE]\n\n"
    )
    assert parse_completion_body(sse) == "诊断文本"
    raw = json.dumps({"choices": [{"message": {"content": "非流式正文"}}]}, ensure_ascii=False)
    assert parse_completion_body(raw) == "非流式正文"


def test_chat_completion_streams_and_sends_expected_headers():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("Authorization")
        captured["user_agent"] = request.headers.get("User-Agent")
        captured["body"] = json.loads(request.content)
        sse = (
            'data: {"choices":[{"delta":{"content":"你好"}}]}\n'
            'data: {"choices":[{"delta":{"content":"，世界"}}]}\n'
            "data: [DONE]\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    text = chat_completion(
        base_url="http://127.0.0.1:3425/v1",
        api_key="magpie-quality-ai-demo",
        model="workbuddy/hy4flash",
        messages=[{"role": "user", "content": "ping"}],
        client=client,
    )
    assert text == "你好，世界"
    assert captured["url"] == "http://127.0.0.1:3425/v1/chat/completions"
    assert captured["authorization"] == "Bearer magpie-quality-ai-demo"
    assert captured["user_agent"] == USER_AGENT
    assert captured["body"]["stream"] is True
    assert captured["body"]["model"] == "workbuddy/hy4flash"


def test_chat_completion_http_error_is_redacted():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized key=magpie-quality-ai-demo")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LLMClientError) as exc:
        chat_completion(
            base_url="http://127.0.0.1:3425/v1",
            api_key="magpie-quality-ai-demo",
            model="workbuddy/hy4flash",
            messages=[{"role": "user", "content": "ping"}],
            client=client,
        )
    msg = str(exc.value)
    assert "401" in msg
    assert "magpie-quality-ai-demo" not in msg
    assert "[redacted]" in msg


def test_missing_key_degrades(no_llm_env):
    result = run_agent("pull_force", dict(NEAR_LIMIT_PRED), evidence=NEAR_LIMIT_EVIDENCE)
    assert result["llm_used"] is False
    assert result["degraded"] is True
    assert "未配置 LLM_API_KEY" in (result["degrade_reason"] or "")
    assert result["diagnosis"]
    assert "未配置 LLM_API_KEY" in result["diagnosis"]
    assert "DEMO" in (result["diagnosis"] or "")


def test_llm_success_includes_model_text_and_citations(llm_env, monkeypatch):
    def fake_chat(**kwargs):
        assert kwargs["base_url"] == "http://127.0.0.1:3425/v1"
        assert kwargs["model"] == "workbuddy/hy4flash"
        assert kwargs["api_key"] == "magpie-quality-ai-demo"
        assert kwargs["messages"][0]["role"] == "system"
        assert "不要发明数字" in kwargs["messages"][1]["content"] or "不得编造" in kwargs["messages"][0]["content"]
        return MODEL_TEXT

    monkeypatch.setattr("app.core.agent.graph.chat_completion", fake_chat)
    result = run_agent("pull_force", dict(NEAR_LIMIT_PRED), evidence=NEAR_LIMIT_EVIDENCE)
    assert result["llm_used"] is True
    assert result["degraded"] is False
    assert not result.get("degrade_reason")
    diagnosis = result["diagnosis"] or ""
    assert MODEL_TEXT in diagnosis
    assert "76.795" in diagnosis
    assert "触发的 DEMO 规则" in diagnosis
    assert "引用的 DEMO 知识" in diagnosis
    assert result.get("knowledge")
    assert all(k.get("chunk_id") and k.get("snippet") is not None for k in result["knowledge"])
    assert "DEMO" in (result["rules"]["disclaimer"] or "")
    assert "不是工厂正式" in diagnosis or "不是工厂正式 SOP" in diagnosis


def test_llm_error_degrades_without_fake_success(llm_env, monkeypatch):
    def boom(**kwargs):
        raise LLMClientError("LLM 接口返回 HTTP 503")

    monkeypatch.setattr("app.core.agent.graph.chat_completion", boom)
    result = run_agent("pull_force", dict(NEAR_LIMIT_PRED), evidence=NEAR_LIMIT_EVIDENCE)
    assert result["llm_used"] is False
    assert result["degraded"] is True
    reason = result["degrade_reason"] or ""
    assert "已降级" in reason
    assert "503" in reason
    diagnosis = result["diagnosis"] or ""
    assert MODEL_TEXT not in diagnosis
    assert "已降级" in diagnosis
    assert "触发的 DEMO 规则" in diagnosis or "SHAP" in diagnosis
    assert "DEMO" in diagnosis
