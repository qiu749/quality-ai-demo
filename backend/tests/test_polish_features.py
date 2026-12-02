"""全面回归测试：真实 MOM 等距跨窗采样、可观测性埋点与手动 /compact、巡检 Webhook 推送、可选安全加固。"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.core.agent import skills as skills_mod
from app.core.agent.memory import force_compact_conversation, get_conversation_context_stats
from app.core.notify import (
    detect_webhook_channel,
    format_webhook_payload,
    validate_webhook_url,
)
from app.core.providers.base import ProviderResult
from app.core.quality.coverage import classify_coverage
from app.core.quality.loader import _plan_strided_pages, load_led_records
from app.core.scheduler import _finalize_run, public_task
from app.db import copilot as copilot_store
from app.main import app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    pred_db = tmp_path / "predictions.sqlite"
    skills_dir = tmp_path / "skills"
    monkeypatch.setenv("PREDICTION_DB", str(pred_db))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("ADMIN_API_TOKEN", "")
    monkeypatch.setenv("SKILL_SCRIPTS_ENABLED", "true")

    def _fake_settings() -> Settings:
        return Settings(
            data_source="mock",
            data_dir=tmp_path,
            artifacts_dir=tmp_path / "artifacts",
            models_dir=tmp_path / "models",
            prediction_db=pred_db,
            llm_api_key="",
            llm_base_url="",
            llm_model="",
            admin_api_token=__import__("os").environ.get("ADMIN_API_TOKEN", ""),
            skill_scripts_enabled=__import__("os").environ.get("SKILL_SCRIPTS_ENABLED", "true").lower() == "true",
        )

    monkeypatch.setattr("app.config.get_settings", _fake_settings)
    monkeypatch.setattr("app.db.predictions.get_settings", _fake_settings)
    monkeypatch.setattr("app.core.agent.memory.get_settings", _fake_settings)
    monkeypatch.setattr("app.core.agent.skills.get_settings", _fake_settings)
    monkeypatch.setattr("app.api.routes_skills.get_settings", _fake_settings)
    monkeypatch.setattr("app.core.agent.skills.user_skills_dir", lambda: skills_dir)
    copilot_store._COPILOT_INIT_PATHS.clear()
    yield tmp_path


# ---------- 1. Real MOM 等距跨窗采样 & 时间覆盖率披露 ----------


def test_plan_strided_pages_anchors_recent_and_spans_window():
    end_dt = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    start_dt = end_dt - timedelta(days=7)
    # 第 1 页跨度约 5.6 小时（100 条），7 天估算 ~30 页
    page1_times = [end_dt - timedelta(minutes=i * 3.36) for i in range(100)]
    pages, strategy = _plan_strided_pages(
        page1_times=page1_times,
        reported_total=3000,
        start_dt=start_dt,
        end_dt=end_dt,
        max_pages=8,
    )
    assert strategy == "time_strided"
    assert pages[0] == 2
    assert len(pages) == 7  # page 1 + 7 = 8 total
    assert pages[-1] >= 28
    assert pages == sorted(set(pages))


def test_real_mom_strided_sampling_covers_full_7d_window():
    """构造一个按时间倒序的模拟 RealProvider（30 页共 3000 条，横跨 7 天），验证等距采样不再只覆盖最后几小时。"""
    end_dt = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    start_dt = end_dt - timedelta(days=7)
    total_rows = 3000

    class FakeRealProvider:
        source = "real"
        source_label = "真实 MOM（只读）"

        def __init__(self) -> None:
            self.requested_pages: list[int] = []

        def list_pull_force(
            self,
            *,
            process_type: int | None = None,
            wo_no: str | None = None,
            current: int = 1,
            size: int = 100,
        ) -> ProviderResult:
            self.requested_pages.append(current)
            start_idx = (current - 1) * size
            records = []
            # 每条间隔 3.36 分钟，3000 条精确横跨 7 天（10080 分钟）
            for i in range(start_idx, min(start_idx + size, total_rows)):
                ts = end_dt - timedelta(minutes=i * 3.36)
                records.append(
                    {
                        "id": f"r-{i}",
                        "check_time": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "part_model": "LED-3030",
                        "machine_name": f"WB-{(i % 3) + 1:02d}",
                        "check_item_code": "WP100g",
                        "check_item_name": "金线拉力",
                        "check_result": "OK",
                        "measured_value": 12.5,
                        "lower_limit": 8.0,
                        "upper_limit": 20.0,
                    }
                )
            return ProviderResult(
                source="real",
                source_label="真实 MOM（只读）",
                connected=True,
                records=records,
                total=total_rows,
                message="ok",
            )

        def list_standards(self) -> ProviderResult:
            return ProviderResult(source="real", source_label="真实 MOM（只读）", connected=True, records=[], total=0)

    provider = FakeRealProvider()
    res = load_led_records(
        provider=provider,
        start_time=start_dt.isoformat(),
        end_time=end_dt.isoformat(),
        filters={"process": 1},
        max_pages=8,
    )
    assert res.connected is True
    assert res.extras["sampling_strategy"] == "time_strided"
    # 确认发出了跨窗跳跃页码（例如跨越到第 25+ 页），而不是只拉 1..8 页
    assert max(provider.requested_pages) >= 25
    assert res.extras["time_coverage_ratio"] >= 0.75
    assert res.extras["covered_hours"] >= 120.0

    cov = classify_coverage(
        source=res.source,
        connected=res.connected,
        sample_size=len(res.records),
        extras=res.extras,
    )
    assert cov["details"]["sampling_strategy"] == "time_strided"
    assert cov["details"]["time_coverage_ratio"] >= 0.75
    assert "跨时段均匀分页抽样" in cov["summary"]
    assert "%" in cov["summary"]


# ---------- 2. agent_traces 可观测性 & 手动 /compact ----------


def test_agent_traces_and_manual_compact_api(isolated_env: Path):
    # 1) 写入两条 trace 并验证 /api/traces
    copilot_store.record_agent_trace(
        {
            "conversation_id": "conv-1",
            "job_id": "job-1",
            "scenario": "led",
            "intent_mode": "analysis",
            "agent_mode": "llm_tool_calling",
            "response_type": "report",
            "duration_ms": 4200,
            "steps": 3,
            "tool_names": ["get_yield_summary", "analyze_measurement_process", "load_skill"],
            "prompt_tokens_est": 2400,
            "output_tokens_est": 520,
            "context_compacted": False,
            "recalled_memory_count": 2,
            "used_skills": [{"name": "led-pull-force-audit", "title": "推拉力稽核"}],
            "degraded": False,
        }
    )
    copilot_store.record_agent_trace(
        {
            "conversation_id": "conv-1",
            "job_id": "job-2",
            "scenario": "led",
            "intent_mode": "chat",
            "agent_mode": "llm_tool_calling",
            "response_type": "chat",
            "duration_ms": 1800,
            "steps": 1,
            "tool_names": ["search_quality_knowledge"],
            "prompt_tokens_est": 1200,
            "output_tokens_est": 200,
            "context_compacted": True,
            "degraded": True,
            "error": "timeout",
        }
    )

    client = TestClient(app)
    resp = client.get("/api/traces?limit=10&scenario=led")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert len(body["data"]["records"]) == 2
    summary = body["data"]["summary"]
    assert summary["total"] == 2
    assert summary["avg_duration_ms"] == 3000
    assert summary["compacted_count"] == 1
    assert summary["degrade_rate"] == 0.5

    # 2) 创建包含 6 条消息（3 轮）的会话，测试 /context 与 /compact
    conv = copilot_store.create_conversation(title="长会话测试", scenario="led")
    for idx in range(3):
        copilot_store.add_message(
            conv["id"],
            role="user",
            text=f"第 {idx + 1} 轮提问：帮我查一下机台 WB-0{idx + 1} 的 WP100g 金线拉力数据 " + ("补充背景" * 30),
        )
        copilot_store.add_message(
            conv["id"],
            role="assistant",
            text=f"第 {idx + 1} 轮结论：机台 WB-0{idx + 1} 合格率 99.{idx}%，最低测量值靠近下限 " + ("详细说明" * 40),
            status="completed",
        )

    ctx_resp = client.get(f"/api/conversations/{conv['id']}/context")
    assert ctx_resp.status_code == 200
    ctx = ctx_resp.json()["data"]
    assert ctx["can_compact"] is True
    assert ctx["has_summary"] is False
    assert ctx["total_tokens"] > 100

    cmp_resp = client.post(f"/api/conversations/{conv['id']}/compact")
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()["data"]
    assert cmp_data["compacted"] is True
    assert cmp_data["compacted_messages"] == 2  # 保留最近 4 条，折叠最早 2 条
    assert cmp_data["has_summary"] is True
    assert cmp_data["can_compact"] is False  # 剩下 4 条 <= keep_tail_messages(4)


# ---------- 3. 定时巡检 Webhook 推送 ----------


def test_webhook_validation_and_multi_platform_formatting():
    assert validate_webhook_url("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc")[0] is True
    assert validate_webhook_url("ftp://bad.host/hook")[0] is False
    assert validate_webhook_url("https://bad.host/hook\nEvil")[0] is False

    ch1, p1 = format_webhook_payload(
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=1",
        title="告警",
        markdown_text="发现风险",
    )
    assert ch1 == "wecom"
    assert p1["msgtype"] == "markdown"
    assert "### 告警" in p1["markdown"]["content"]

    ch2, p2 = format_webhook_payload(
        "https://oapi.dingtalk.com/robot/send?access_token=1",
        title="告警",
        markdown_text="发现风险",
    )
    assert ch2 == "dingtalk"
    assert p2["markdown"]["title"] == "告警"

    ch3, p3 = format_webhook_payload(
        "https://open.feishu.cn/open-apis/bot/v2/hook/1",
        title="告警",
        markdown_text="**发现风险**",
    )
    assert ch3 == "feishu"
    assert p3["msgtype"] == "text"
    assert "**" not in p3["content"]["text"]

    ch4, p4 = format_webhook_payload(
        "https://hooks.internal.local/quality",
        title="告警",
        markdown_text="发现风险",
    )
    assert ch4 == "generic"
    assert p4["source"] == "quality-ai-copilot"


def test_schedule_webhook_test_endpoint_and_finalize_run(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    sent_calls: list[dict[str, Any]] = []

    def _fake_send(url: str, *, title: str, markdown_text: str, metadata: dict[str, Any] | None = None, timeout_sec: float = 8.0):
        sent_calls.append({"url": url, "title": title, "markdown_text": markdown_text, "metadata": metadata})
        return {"ok": True, "channel": detect_webhook_channel(url), "status_code": 200, "message": "模拟推送成功"}

    monkeypatch.setattr("app.core.notify.send_webhook_notification", _fake_send)

    client = TestClient(app)
    r = client.post(
        "/api/schedules/test-webhook",
        json={"webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo"},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert len(sent_calls) == 1

    # 创建带 webhook_url 的定时巡检任务，检查 public_task 诚实反映推送已启用
    task = copilot_store.create_scheduled_task(
        {
            "name": "LED 早班巡检",
            "scenario": "led",
            "instruction": "识别潜在质量风险",
            "frequency": "daily",
            "window_spec": "24h",
            "notify_policy": "new_or_worsened",
            "webhook_url": "https://hooks.internal.local/alert",
        }
    )
    pub = public_task(task)
    assert pub["message_push_enabled"] is True
    assert pub["notify_channel"] == "webhook"

    run = copilot_store.add_task_run(task["id"], trigger="manual", window_start="2026-12-01T00:00:00Z", window_end="2026-12-02T00:00:00Z")

    class _FakeJob:
        id = "job-sched-1"
        status = "completed"
        analysis_id = 101
        error = ""
        progress = {"steps": 2}
        result = {
            "scenario": "led",
            "diagnosis": "发现 WB-01 机台金线拉力接近下限。",
            "evidence_sufficient": True,
            "risks": [
                {
                    "title": "WB-01 金线拉力裕量偏紧",
                    "object": "WB-01",
                    "kind": "潜在风险",
                    "risk_type": "near_spec_limit",
                    "severity": "high",
                    "evidence": "最低值 8.2g 接近下限 8.0g",
                }
            ],
        }

    sent_calls.clear()
    _finalize_run(task, run["id"], _FakeJob(), conversation_id=None)
    assert len(sent_calls) == 1
    assert sent_calls[0]["url"] == "https://hooks.internal.local/alert"
    assert "LED 早班巡检" in sent_calls[0]["title"]
    saved_run = copilot_store.get_task_run(run["id"])
    assert saved_run is not None
    assert (saved_run.get("webhook_delivery") or {}).get("ok") is True
    assert (saved_run.get("logs") or {}).get("webhook_delivery", {}).get("ok") is True


# ---------- 4. 可选安全加固：ADMIN_API_TOKEN & SKILL_SCRIPTS_ENABLED ----------


def _make_script_skill_zip(skill_name: str = "safe-script-demo") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            f"{skill_name}/SKILL.md",
            f"---\nname: {skill_name}\ntitle: 安全脚本示例\ndescription: 测试脚本授权与加固\nscenario: led\n---\n\n# 步骤\n1. 测试。\n",
        )
        zf.writestr(
            f"{skill_name}/scripts/hello.py",
            "import sys\nprint('HELLO:' + ','.join(sys.argv[1:]))\n",
        )
    return buf.getvalue()


def test_skill_scripts_kill_switch_and_arg_sanitization(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    zip_bytes = _make_script_skill_zip("kill-switch-skill")

    # 1) 全局关闭 SKILL_SCRIPTS_ENABLED 时，不允许授权安装脚本
    monkeypatch.setenv("SKILL_SCRIPTS_ENABLED", "false")
    with pytest.raises(skills_mod.SkillValidationError, match="SKILL_SCRIPTS_ENABLED=false"):
        skills_mod.install_skill_from_zip(zip_bytes, filename="demo.zip", allow_scripts=True)

    # 2) 打开后安装成功，测试非法控制字符参数被拦截
    monkeypatch.setenv("SKILL_SCRIPTS_ENABLED", "true")
    saved = skills_mod.install_skill_from_zip(zip_bytes, filename="demo.zip", allow_scripts=True)
    assert saved["scripts_authorized"] is True

    with pytest.raises(skills_mod.SkillValidationError, match="非法控制字符"):
        skills_mod.run_authorized_skill_script("kill-switch-skill", "hello.py", args=["ok", "bad\narg"])

    # 3) 正常执行成功且写入 agent_traces 审计记录
    res = skills_mod.run_authorized_skill_script("kill-switch-skill", "hello.py", args=["batch-1"])
    assert res["ok"] is True
    assert "HELLO:batch-1" in res["stdout"]
    traces = copilot_store.list_agent_traces(limit=10)
    assert any(t["agent_mode"] == "skill_script" and "kill-switch-skill/hello.py" in (t["tool_names"][0] if t["tool_names"] else "") for t in traces)

    # 4) 再次关闭 kill switch -> 已授权脚本也被立刻阻断
    monkeypatch.setenv("SKILL_SCRIPTS_ENABLED", "false")
    with pytest.raises(skills_mod.SkillValidationError, match="SKILL_SCRIPTS_ENABLED=false"):
        skills_mod.run_authorized_skill_script("kill-switch-skill", "hello.py", args=["batch-2"])


def test_admin_api_token_guards_sensitive_skill_endpoints(isolated_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", "plant-secret-token-2026")
    client = TestClient(app)
    zip_bytes = _make_script_skill_zip("admin-guarded-skill")

    # 无 Token 尝试 allow_scripts=true 安装 -> 403
    r_deny = client.post(
        "/api/skills/install/upload",
        files={"file": ("demo.zip", zip_bytes, "application/zip")},
        data={"overwrite": "true", "allow_scripts": "true"},
    )
    assert r_deny.status_code == 403

    # 带正确 X-Admin-Token -> 200
    r_ok = client.post(
        "/api/skills/install/upload",
        files={"file": ("demo.zip", zip_bytes, "application/zip")},
        data={"overwrite": "true", "allow_scripts": "true"},
        headers={"X-Admin-Token": "plant-secret-token-2026"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"]["scripts_authorized"] is True

    # 无 Token 尝试删除 -> 403；带正确 Token -> 200
    assert client.delete("/api/skills/admin-guarded-skill").status_code == 403
    assert client.delete(
        "/api/skills/admin-guarded-skill",
        headers={"X-Admin-Token": "plant-secret-token-2026"},
    ).status_code == 200
