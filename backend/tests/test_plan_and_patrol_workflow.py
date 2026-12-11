from __future__ import annotations

import json
import sys
import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture
def plan_patrol_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("DATA_SOURCE", "mock")
    monkeypatch.setenv("AUTH_MODE", "off")
    monkeypatch.setenv("MOCK_MOM_DB", str(data_dir / "mock_mom.sqlite"))
    monkeypatch.setenv("PREDICTION_DB", str(data_dir / "predictions.sqlite"))
    monkeypatch.setenv("MODELS_DIR", str(data_dir / "models"))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(data_dir / "artifacts"))
    monkeypatch.setenv("LLM_API_KEY", "test-plan-key")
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


def _wait_for_status(client: TestClient, job_id: str, targets: set[str], timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    last = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/agent/jobs/{job_id}")
        assert resp.status_code == 200
        last = resp.json()["data"]
        if last.get("status") in targets:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not reach {targets}, last={last.get('status')}")


def test_interactive_plan_mode_approve_with_constraints_and_checklist(plan_patrol_env, monkeypatch):
    seen_tool_sets: list[set[str]] = []
    seen_sys_prompts: list[str] = []
    round_state = {"n": 0}

    def fake_turn(**kwargs):
        round_state["n"] += 1
        tools = kwargs.get("tools") or []
        seen_tool_sets.append({t["function"]["name"] for t in tools if isinstance(t, dict) and "function" in t})
        msgs = kwargs.get("messages") or []
        if msgs and msgs[0].get("role") == "system":
            seen_sys_prompts.append(str(msgs[0].get("content") or ""))

        if round_state["n"] == 1:
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {
                        "id": "tc-plan",
                        "type": "function",
                        "function": {
                            "name": "propose_analysis_plan",
                            "arguments": json.dumps(
                                {
                                    "title": "LED 推拉力深度排查计划",
                                    "goal": "先核对抽检总体与规则预警，再按机台分组对比。",
                                    "steps": [
                                        {"id": "s1", "title": "核对抽检总体与规则预警", "tool_hint": "get_yield_summary"},
                                        {"id": "s2", "title": "按机台分组横向对比", "tool_hint": "group_quality_metrics"},
                                        {"id": "s3", "title": "输出工程定性与排查建议"},
                                    ],
                                    "assumptions": ["仅基于已核实抽检口径，不含机台设定值"],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
            }
        if round_state["n"] == 2:
            # 确认用户补充约束已回传给模型
            assert any("排除 WB-03" in str(m.get("content") or "") for m in msgs if m.get("role") == "tool")
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {
                        "id": "tc-s1",
                        "type": "function",
                        "function": {"name": "get_yield_summary", "arguments": "{}"},
                    },
                    {
                        "id": "tc-u1",
                        "type": "function",
                        "function": {
                            "name": "update_plan",
                            "arguments": json.dumps(
                                {
                                    "title": "LED 推拉力深度排查计划",
                                    "steps": [
                                        {"id": "s1", "title": "核对抽检总体与规则预警", "status": "done"},
                                        {"id": "s2", "title": "按机台分组横向对比", "status": "in_progress", "note": "已排除 WB-03"},
                                        {"id": "s3", "title": "输出工程定性与排查建议", "status": "pending"},
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    },
                ],
            }
        if round_state["n"] == 3:
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {
                        "id": "tc-s2",
                        "type": "function",
                        "function": {"name": "group_quality_metrics", "arguments": json.dumps({"group_by": "equipment"})},
                    },
                    {
                        "id": "tc-u2",
                        "type": "function",
                        "function": {
                            "name": "update_plan",
                            "arguments": json.dumps(
                                {
                                    "title": "LED 推拉力深度排查计划",
                                    "steps": [
                                        {"id": "s1", "title": "核对抽检总体与规则预警", "status": "done"},
                                        {"id": "s2", "title": "按机台分组横向对比", "status": "done", "note": "已排除 WB-03"},
                                        {"id": "s3", "title": "输出工程定性与排查建议", "status": "in_progress"},
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    },
                ],
            }
        return {
            "content": "报告标题：LED 推拉力规划排查报告\n\n## 核心定性\n- 已按批准计划完成排查，并按约束排除 WB-03。\n\n## 建议措施\n- P1 优先核查异常集中机台。",
            "finish_reason": "stop",
            "tool_calls": [],
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)

    started = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "深度排查近期 LED 推拉力异常", "async_mode": True, "plan_mode": True},
    )
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]

    waiting = _wait_for_status(client, job_id, {"waiting_input"})
    inter = waiting["pending_interaction"]
    assert inter["kind"] == "plan_approval"
    assert len(inter["payload"]["steps"]) == 3

    responded = client.post(
        f"/api/agent/jobs/{job_id}/respond",
        json={
            "interaction_id": inter["id"],
            "decision": "approve",
            "selected_option": "按计划执行",
            "text": "排除 WB-03",
        },
    )
    assert responded.status_code == 200

    done = _wait_for_status(client, job_id, {"completed"})
    res = done["result"]
    assert res["agent_mode"] == "llm_tool_calling"
    assert res["plan_mode"] is True
    assert res["plan"]["mode"] == "plan_mode"
    assert res["plan"]["approved"] is True
    assert res["plan"]["user_constraints"] == "排除 WB-03"
    assert all(st["status"] == "done" for st in res["plan"]["steps"])
    # update_plan 不应污染 tool_calls 审计列表
    assert "update_plan" not in (res.get("tool_names") or [])
    assert "propose_analysis_plan" in (res.get("tool_names") or [])
    assert "propose_analysis_plan" in seen_tool_sets[0]
    assert "规划模式（Plan Mode）" in seen_sys_prompts[0]


def test_interactive_plan_mode_reject_skips_data_tools(plan_patrol_env, monkeypatch):
    round_state = {"n": 0}

    def fake_turn(**kwargs):
        round_state["n"] += 1
        if round_state["n"] == 1:
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {
                        "id": "tc-plan-rej",
                        "type": "function",
                        "function": {
                            "name": "propose_analysis_plan",
                            "arguments": json.dumps(
                                {
                                    "title": "全厂排查计划",
                                    "goal": "排查近期质量风险",
                                    "steps": [{"id": "s1", "title": "查询总体质量"}],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
            }
        # 拒绝后下一轮 tools 应为 None，避免模型再调用数据工具
        assert kwargs.get("tools") is None
        return {
            "content": "好的，已取消本次排查计划，未查询产线数据。",
            "finish_reason": "stop",
            "tool_calls": [],
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)

    job_id = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "全面排查近期质量风险", "async_mode": True, "plan_mode": True},
    ).json()["data"]["job_id"]

    waiting = _wait_for_status(client, job_id, {"waiting_input"})
    inter = waiting["pending_interaction"]
    assert inter["kind"] == "plan_approval"

    client.post(
        f"/api/agent/jobs/{job_id}/respond",
        json={"interaction_id": inter["id"], "decision": "reject", "selected_option": "取消计划"},
    )
    done = _wait_for_status(client, job_id, {"completed"})
    res = done["result"]
    assert res["response_type"] == "chat"
    assert res["plan"]["approved"] is False
    assert all(st["status"] == "skipped" for st in res["plan"]["steps"])
    assert "get_yield_summary" not in (res.get("tool_names") or [])


def test_complex_task_auto_checklist_without_plan_mode(plan_patrol_env, monkeypatch):
    seen_tools: list[set[str]] = []
    seen_sys: list[str] = []
    round_state = {"n": 0}

    def fake_turn(**kwargs):
        round_state["n"] += 1
        tools = kwargs.get("tools") or []
        seen_tools.append({t["function"]["name"] for t in tools if isinstance(t, dict) and "function" in t})
        msgs = kwargs.get("messages") or []
        if msgs and msgs[0].get("role") == "system":
            seen_sys.append(str(msgs[0].get("content") or ""))

        if round_state["n"] == 1:
            return {
                "content": "",
                "finish_reason": "tool_calls",
                "tool_calls": [
                    {
                        "id": "tc-cl1",
                        "type": "function",
                        "function": {
                            "name": "update_plan",
                            "arguments": json.dumps(
                                {
                                    "title": "8D 异常报告排查清单",
                                    "steps": [
                                        {"id": "d1", "title": "核对总体抽检与规则信号", "status": "in_progress"},
                                        {"id": "d2", "title": "整理 8D 围堵与验证计划", "status": "pending"},
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    },
                    {
                        "id": "tc-sum",
                        "type": "function",
                        "function": {"name": "get_yield_summary", "arguments": "{}"},
                    },
                    {
                        "id": "tc-rules",
                        "type": "function",
                        "function": {"name": "evaluate_quality_rules", "arguments": "{}"},
                    },
                ],
            }
        return {
            "content": "报告标题：LED 拉力 8D 异常报告初稿\n\n## D1 团队与问题描述\n- 近期抽检出现局部异常。\n\n## 建议措施\n- P1 围堵高风险批次。",
            "finish_reason": "stop",
            "tool_calls": [],
        }

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    client = TestClient(app)

    resp = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "请生成近一周 LED 拉力异常的 8D 报告初稿", "async_mode": False, "plan_mode": False},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["response_type"] == "report"
    assert data["plan_mode"] is False
    assert data["plan"]["mode"] == "checklist"
    assert data["plan"]["title"] == "8D 异常报告排查清单"
    # in_progress 自动在结束时收口为 done
    assert data["plan"]["steps"][0]["status"] == "done"
    assert "propose_analysis_plan" not in seen_tools[0]
    assert "update_plan" in seen_tools[0]
    assert "复杂任务实时清单提示" in seen_sys[0]


def test_patrol_mode_uses_deterministic_workflow_with_single_llm_call(plan_patrol_env, monkeypatch):
    from app.core.agent.analyze import run_analysis

    llm_calls: list[dict] = []

    def fake_patrol_turn(**kwargs):
        llm_calls.append(kwargs)
        assert kwargs.get("tools") is None
        return {
            "content": "报告标题：LED 每日标准巡检报告\n\n## 巡检总览与定性\n- 结论：已完成确定性工作流全量采集与核查。\n\n## 建议措施\n- P1 复核重点机台过程漂移。",
            "finish_reason": "stop",
            "tool_calls": [],
        }

    monkeypatch.setattr("app.core.agent.patrol.chat_completion_turn", fake_patrol_turn)
    # 避免本测试依赖真实 ML 模型文件，mock 漂移预测返回
    monkeypatch.setattr(
        "app.core.ml.process_ml.run_live_ml_forecast",
        lambda top_k=8: {
            "model_available": True,
            "total_machines": 12,
            "high_risk_count": 1,
            "active_high_risk_count": 1,
            "dismissed_recent_count": 0,
            "medium_risk_count": 2,
            "records": [
                {
                    "equip_id": "WB-01",
                    "check_item": "WP100g",
                    "part_model": "LED-A1",
                    "sample_count": 18,
                    "latest_f_min": 6.2,
                    "spec_low": 5.5,
                    "pred_next_fmin_p50": 6.0,
                    "pred_next_fmin_p15": 5.4,
                    "risk_score": 78.0,
                    "risk_level": "high",
                    "risk_level_label": "高风险",
                    "cusum_lower": -2.4,
                    "signals": ["保守下界接近规格下限"],
                    "is_recent_dismissed": False,
                }
            ],
        },
    )

    events: list[tuple[str, dict]] = []
    res = run_analysis(
        scenario="led",
        task="执行每日 LED 推拉力标准巡检",
        patrol_mode=True,
        force_analysis=True,
        event_cb=lambda et, payload: events.append((et, payload)),
    )

    assert res["agent_mode"] == "patrol_workflow"
    assert res["llm_used"] is True
    assert res["degraded"] is False
    assert len(llm_calls) == 1
    names = res["tool_names"]
    # 必查基础项一个都不能漏
    for required in ("get_yield_summary", "evaluate_quality_rules", "analyze_measurement_process", "predict_quality_ml", "search_historical_risks"):
        assert required in names
    assert res["plan"]["mode"] == "workflow"
    assert len(res["plan"]["steps"]) == 5
    assert res["plan"]["steps"][-1]["status"] == "done"
    assert any(et == "plan_update" for et, _ in events)


def test_patrol_workflow_degrades_cleanly_without_llm_and_supports_smt(plan_patrol_env, monkeypatch):
    from app.core.agent.analyze import run_analysis

    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    res = run_analysis(
        scenario="smt",
        task="SMT 定时巡检",
        patrol_mode=True,
        force_analysis=True,
    )
    assert res["agent_mode"] == "patrol_workflow"
    assert res["llm_used"] is False
    assert res["degraded"] is True
    assert "predict_quality_ml" not in res["tool_names"]
    assert "get_yield_summary" in res["tool_names"]
    assert "evaluate_quality_rules" in res["tool_names"]
    assert "analyze_measurement_process" in res["tool_names"]
    assert "search_historical_risks" in res["tool_names"]
    assert res["report"]
    assert res["plan"]["mode"] == "workflow"
