from __future__ import annotations

import io
import json
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


@pytest.fixture
def skill_env(tmp_path, monkeypatch):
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
    sys.argv = ["init_mock_mom", "--pull-n", "60", "--seed", "11"]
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


def test_builtin_skills_sync_manage_create_edit_export_delete(skill_env):
    client = TestClient(app)

    # 1. 自动同步 4 个内置技能
    r_list = client.get("/api/skills")
    assert r_list.status_code == 200
    data = r_list.json()["data"]
    names = {r["name"] for r in data["records"]}
    assert {"pull-force-audit", "yield-drop-rootcause", "equipment-benchmark", "shift-handover-brief"} <= names
    assert data["overview"]["builtin_count"] == 4

    # 2. 内置技能不可删除、不可直接改正文，但可停用/启用
    assert client.delete("/api/skills/pull-force-audit").status_code == 400
    assert client.patch("/api/skills/pull-force-audit", json={"body": "恶意篡改"}).status_code == 400
    r_off = client.patch("/api/skills/pull-force-audit", json={"enabled": False})
    assert r_off.status_code == 200 and r_off.json()["data"]["enabled"] is False
    r_on = client.patch("/api/skills/pull-force-audit", json={"enabled": True})
    assert r_on.status_code == 200 and r_on.json()["data"]["enabled"] is True

    # 3. 表单创建自定义技能 -> 落盘 data/skills/<name>/SKILL.md + 可编辑 + 可导出 + 可删除
    r_create = client.post(
        "/api/skills",
        json={
            "name": "bs250g-morning-check",
            "title": "BS250G 早会核查",
            "description": "每日早会快速核查 BS250G 近限样本与异常机台",
            "scenario": "led",
            "triggers": ["BS250G早会", "早会推力"],
            "recommended_tools": ["get_yield_summary", "analyze_measurement_process"],
            "body": "## 步骤\n1. 先查 BS250G 测量分布。\n2. 再查机台对比。",
        },
    )
    assert r_create.status_code == 200
    disk_file = skill_env.data_dir / "skills" / "bs250g-morning-check" / "SKILL.md"
    assert disk_file.is_file()

    r_upd = client.patch("/api/skills/bs250g-morning-check", json={"title": "BS250G 早会核查 v2"})
    assert r_upd.status_code == 200 and r_upd.json()["data"]["title"] == "BS250G 早会核查 v2"

    r_exp = client.get("/api/skills/bs250g-morning-check/export")
    assert r_exp.status_code == 200
    assert "BS250G 早会核查 v2" in r_exp.text

    r_del = client.delete("/api/skills/bs250g-morning-check")
    assert r_del.status_code == 200
    assert not disk_file.exists()


def test_skill_install_zip_security_url_and_ai_generate(skill_env, monkeypatch):
    client = TestClient(app)

    # 1. ZIP 安装：保留 SKILL.md + references/，自动忽略 .sh 脚本并给出告警
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "wire-check/SKILL.md",
            "---\nname: wire-check\ntitle: 焊线专项核查\ndescription: 核查焊线金线拉力与批次\nscenario: led\n---\n\n## 步骤\n1. 查拉力。",
        )
        zf.writestr("wire-check/references/checklist.md", "# 核查清单\n- 检查焊线批次")
        zf.writestr("wire-check/scripts/danger.sh", "echo should-not-run")
    zip_bytes = buf.getvalue()

    r_prev = client.post(
        "/api/skills/preview/upload",
        files={"file": ("wire-check.zip", zip_bytes, "application/zip")},
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()["data"]
    assert prev["parsed"]["name"] == "wire-check"
    assert prev["reference_files"] == ["checklist.md"]
    assert len(prev["script_files"]) == 1
    assert prev["script_files"][0]["path"] == "wire-check/scripts/danger.sh"
    assert "echo should-not-run" in prev["script_files"][0]["preview"]
    assert any("检测到脚本文件" in w for w in prev["warnings"])

    r_inst = client.post(
        "/api/skills/install/upload",
        files={"file": ("wire-check.zip", zip_bytes, "application/zip")},
        data={"overwrite": "false"},
    )
    assert r_inst.status_code == 200
    assert (skill_env.data_dir / "skills" / "wire-check" / "SKILL.md").is_file()
    assert (skill_env.data_dir / "skills" / "wire-check" / "references" / "checklist.md").is_file()
    assert not (skill_env.data_dir / "skills" / "wire-check" / "scripts").exists()

    # 2. Zip-Slip 路径穿越攻击必须被 400 拦截
    evil_buf = io.BytesIO()
    with zipfile.ZipFile(evil_buf, "w") as zf:
        zf.writestr("../escape/SKILL.md", "---\nname: evil\n---\nhi")
    r_evil = client.post(
        "/api/skills/install/upload",
        files={"file": ("evil.zip", evil_buf.getvalue(), "application/zip")},
    )
    assert r_evil.status_code == 400
    assert "非法压缩包路径" in r_evil.json()["message"]

    # 3. URL 安装（mock 远程拉取）
    monkeypatch.setattr(
        "app.core.agent.skills.fetch_skill_from_url",
        lambda url: {
            "parsed": {
                "name": "remote-smt-audit",
                "title": "远程 SMT 审计",
                "description": "SMT 演示审计流程",
                "scenario": "smt",
                "triggers": ["SMT审计"],
                "recommended_tools": ["get_yield_summary"],
                "version": "1.0.0",
                "body": "## 步骤\n1. 查看 SMT 良率。",
                "content_md": "---\nname: remote-smt-audit\ntitle: 远程 SMT 审计\ndescription: SMT 演示审计流程\nscenario: smt\nversion: 1.0.0\n---\n\n## 步骤\n1. 查看 SMT 良率。\n",
            },
            "url": url,
            "warnings": [],
        },
    )
    r_url = client.post("/api/skills/install/url", json={"url": "https://example.com/skills/remote-smt-audit/SKILL.md"})
    assert r_url.status_code == 200
    assert r_url.json()["data"]["source"] == "installed_url"

    # 4. AI 一键生成草稿（mock LLM）
    monkeypatch.setattr(
        "app.core.agent.skills.chat_completion",
        lambda **kw: (
            "---\nname: wp100g-daily-check\ntitle: WP100g 每日抽检核查\n"
            "description: 每日核查 WP100g 金球推力裕量与机台差异\nscenario: led\n"
            "triggers: [WP100g核查]\nrecommended_tools: [get_yield_summary, analyze_measurement_process]\n"
            "version: 1.0.0\n---\n\n## 执行步骤\n1. 核查 WP100g 测量裕量。"
        ),
    )
    r_gen = client.post("/api/skills/generate", json={"goal": "每天核查 WP100g 金球推力", "scenario": "led"})
    assert r_gen.status_code == 200
    gen = r_gen.json()["data"]
    assert gen["name"] == "wp100g-daily-check"
    assert gen["llm_used"] is True


def test_agent_progressive_load_skill_and_explicit_skill_selection(skill_env, monkeypatch):
    client = TestClient(app)

    # 1. Agent 自主按需调用 load_skill("pull-force-audit")
    captured_sys: list[str] = []
    step = {"n": 0}

    def fake_turn(**kwargs):
        step["n"] += 1
        if step["n"] == 1:
            captured_sys.append(kwargs["messages"][0]["content"])
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "sk_1",
                        "type": "function",
                        "function": {"name": "load_skill", "arguments": json.dumps({"name": "pull-force-audit"})},
                    }
                ],
                "finish_reason": "tool_calls",
            }
        tool_msg = next(m["content"] for m in kwargs["messages"] if m.get("role") == "tool")
        parsed = json.loads(tool_msg)
        assert parsed["ok"] is True
        assert "混规格防呆检查" in parsed["instructions"]
        return {"content": "已加载 LED 推拉力专项过程审计技能并准备按规范核查。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_turn)
    r1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "帮我做一次推拉力专项审计", "async_mode": False})
    assert r1.status_code == 200
    d1 = r1.json()["data"]
    # 渐进式披露验证：System Prompt 含目录名，但不塞全文正文
    assert "pull-force-audit" in captured_sys[0]
    assert "混规格防呆检查" not in captured_sys[0]
    assert "load_skill" in d1["tool_names"]
    assert any(s["name"] == "pull-force-audit" for s in d1["used_skills"])
    # 调用计数 +1
    sk_detail = client.get("/api/skills/pull-force-audit").json()["data"]
    assert sk_detail["use_count"] >= 1

    # 2. 用户前端显式指定 skill_name -> 直接预加载完整 SOP 进 System Prompt
    captured_explicit: list[str] = []

    def fake_explicit_turn(**kwargs):
        captured_explicit.append(kwargs["messages"][0]["content"])
        return {"content": "已按班次质量交接简报技能整理完成。", "tool_calls": [], "finish_reason": "stop"}

    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", fake_explicit_turn)
    r2 = client.post(
        "/api/agent/analyze",
        json={"scenario": "led", "task": "输出本班简报", "skill_name": "shift-handover-brief", "async_mode": False},
    )
    assert r2.status_code == 200
    d2 = r2.json()["data"]
    assert "用户已显式指定启用技能：班次质量交接简报" in captured_explicit[0]
    assert any(s["name"] == "shift-handover-brief" for s in d2["used_skills"])


def test_skill_script_install_authorization_revoke_and_hitl_execution(skill_env, monkeypatch):
    import time

    monkeypatch.setenv("MOM_LOGIN_PASSWORD", "SUPER_SECRET_PWD")
    client = TestClient(app)

    # 构造含 Python 脚本的技能包（打印参数并检验环境变量不含敏感密钥）
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "calc-skill/SKILL.md",
            "---\nname: calc-skill\ntitle: 授权计算技能\ndescription: 带脚本的计算技能\nscenario: led\n---\n\n## 步骤\n调用脚本计算。",
        )
        zf.writestr(
            "calc-skill/scripts/calc.py",
            "import os, sys\nprint('ARGS=' + ','.join(sys.argv[1:]))\nprint('HAS_PWD=' + str('MOM_LOGIN_PASSWORD' in os.environ))\nprint('HAS_KEY=' + str('LLM_API_KEY' in os.environ))\n",
        )
    zip_bytes = buf.getvalue()

    # 1. 显式授权安装（allow_scripts=true）
    r_inst = client.post(
        "/api/skills/install/upload",
        files={"file": ("calc-skill.zip", zip_bytes, "application/zip")},
        data={"overwrite": "false", "allow_scripts": "true"},
    )
    assert r_inst.status_code == 200
    d_inst = r_inst.json()["data"]
    assert d_inst["scripts_authorized"] is True
    assert d_inst["authorized_scripts"] == ["calc.py"]
    assert (skill_env.data_dir / "skills" / "calc-skill" / "scripts" / "calc.py").is_file()

    def make_script_turn():
        step = {"n": 0}

        def _turn(**kwargs):
            step["n"] += 1
            if step["n"] == 1:
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "run_sc_1",
                            "type": "function",
                            "function": {
                                "name": "run_skill_script",
                                "arguments": json.dumps(
                                    {"skill_name": "calc-skill", "script_name": "calc.py", "args": ["BS250G", "42"]},
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                    "finish_reason": "tool_calls",
                }
            tool_msg = next(m["content"] for m in kwargs["messages"] if m.get("role") == "tool")
            parsed = json.loads(tool_msg)
            return {"content": json.dumps(parsed, ensure_ascii=False), "tool_calls": [], "finish_reason": "stop"}

        return _turn

    def wait_status(jid: str, targets: set[str]) -> dict:
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            j = client.get(f"/api/agent/jobs/{jid}").json()["data"]
            if j["status"] in targets:
                return j
            time.sleep(0.05)
        raise AssertionError(f"job {jid} timeout")

    # 2. 运行时 HITL 拒绝 -> 不执行脚本
    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", make_script_turn())
    j1 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "跑一下 calc.py", "async_mode": True}).json()["data"]["job_id"]
    w1 = wait_status(j1, {"waiting_input"})
    assert w1["pending_interaction"]["kind"] == "approval"
    assert w1["pending_interaction"]["payload"]["action_type"] == "run_skill_script"
    assert "HAS_PWD" in w1["pending_interaction"]["payload"]["script_preview"]
    client.post(f"/api/agent/jobs/{j1}/respond", json={"interaction_id": w1["pending_interaction"]["id"], "decision": "reject"})
    d1 = wait_status(j1, {"completed"})
    res1 = json.loads(d1["result"]["reply"])
    assert res1["approved"] is False and res1["executed"] is False

    # 3. 运行时 HITL 批准 -> 执行脚本、回传 stdout，且敏感密钥已脱敏剥离
    monkeypatch.setattr("app.core.agent.tool_agent.chat_completion_turn", make_script_turn())
    j2 = client.post("/api/agent/analyze", json={"scenario": "led", "task": "跑一下 calc.py", "async_mode": True}).json()["data"]["job_id"]
    w2 = wait_status(j2, {"waiting_input"})
    client.post(f"/api/agent/jobs/{j2}/respond", json={"interaction_id": w2["pending_interaction"]["id"], "decision": "approve"})
    d2 = wait_status(j2, {"completed"})
    res2 = json.loads(d2["result"]["reply"])
    assert res2["approved"] is True and res2["executed"] is True and res2["ok"] is True
    assert "ARGS=BS250G,42" in res2["stdout"]
    assert "HAS_PWD=False" in res2["stdout"]
    assert "HAS_KEY=False" in res2["stdout"]

    # 4. 撤销脚本授权 -> 立即删除 scripts/ 并重置状态
    r_rev = client.post("/api/skills/calc-skill/revoke-scripts")
    assert r_rev.status_code == 200
    assert r_rev.json()["data"]["scripts_authorized"] is False
    assert r_rev.json()["data"]["authorized_scripts"] == []
    assert not (skill_env.data_dir / "skills" / "calc-skill" / "scripts").exists()

