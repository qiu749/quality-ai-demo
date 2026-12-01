from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.knowledge.search import reload_knowledge, search_knowledge
from app.main import app


def test_search_knowledge_returns_demo_chunks():
    reload_knowledge()
    hits = search_knowledge(scenario="pull_force", query="预测力值 规格 SHAP 配粉 缺失", top_k=8)
    assert hits
    ids = {h["chunk_id"] for h in hits}
    assert any((h.get("rel_path") or h.get("doc_id") or "").endswith("led/sop.md") or h.get("doc_id") == "builtin-led-sop" for h in hits)
    assert any("interpret-force" in hid or "如何解读" in (h["title"] or "") for hid, h in ((h["chunk_id"], h) for h in hits))
    for h in hits:
        assert "DEMO" in (h.get("disclaimer") or "") or "演示" in (h.get("text") or h.get("snippet") or "")
    missing = search_knowledge(scenario="pull_force", keywords=["配粉", "缺失", "未对齐"], top_k=5)
    assert any("powder" in h["chunk_id"] or "配粉" in h["title"] + h["text"] for h in missing)
    smt_hits = search_knowledge(scenario="smt", query="桥连 设备 不良", top_k=8)
    assert smt_hits
    assert any("smt/" in (h.get("rel_path") or h.get("doc_id") or "") or str(h.get("doc_id") or "").startswith("builtin-smt") for h in smt_hits)
    assert search_knowledge(scenario="color_temp", query="SPI") == []


def test_knowledge_reload_changes_diagnosis_not_prediction(prepared_env):
    client = TestClient(app)
    samples = client.get("/api/samples", params={"scenario": "pull_force", "size": 1})
    rec = samples.json()["data"]["records"][0]
    pred = client.post("/api/predict", json={"scenario": "pull_force", "ids": [rec["id"]]})
    assert pred.status_code == 200
    row = pred.json()["data"]["records"][0]
    pid = row["prediction_id"]
    force_before = row["predicted_force"]

    first = client.post("/api/agent/diagnose", json={"prediction_id": pid})
    assert first.status_code == 200
    body = first.json()["data"]
    assert body["knowledge"]
    assert any((k.get("rel_path") or k.get("doc_id") or "").endswith("led/sop.md") or (k.get("rel_path") or k.get("doc_id") or "").endswith("led/cases.md") or str(k.get("doc_id") or "").startswith("builtin-led") for k in body["knowledge"])
    assert any(k.get("chunk_id") for k in body["knowledge"])
    assert "DEMO" in (body["diagnosis"] or "")

    sop = Path(get_settings().knowledge_dir) / "led" / "sop.md"
    original = sop.read_text(encoding="utf-8")
    marker = "DEMO-KNOWLEDGE-UNIQUE-ZX9Q3"
    try:
        # 改 always 章节，确保重新加载后出现在诊断引用里
        patched = original.replace("预测输出的是力值", f"预测输出的是力值。{marker}")
        assert marker in patched and patched != original
        sop.write_text(patched, encoding="utf-8")
        reload_knowledge()
        second = client.post("/api/agent/diagnose", json={"prediction_id": pid})
        assert second.status_code == 200
        again = second.json()["data"]
        blob = (again["diagnosis"] or "") + " ".join(k.get("snippet") or k.get("text") or "" for k in again["knowledge"])
        assert marker in blob
        # 同一条预测数值不得因知识文件变化而改变
        listed = client.get(f"/api/predictions/{pid}").json()["data"]
        assert listed["predicted_force"] == force_before
        rerun = client.post("/api/predict", json={"scenario": "pull_force", "ids": [rec["id"]]})
        assert rerun.status_code == 200
        force_after = rerun.json()["data"]["records"][0]["predicted_force"]
        assert force_after == force_before
    finally:
        sop.write_text(original, encoding="utf-8")
        reload_knowledge()
