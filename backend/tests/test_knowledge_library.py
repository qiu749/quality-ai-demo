from fastapi.testclient import TestClient

from app.core.knowledge.search import reload_knowledge, search_knowledge
from app.core.quality.tools import search_quality_knowledge
from app.main import app


MARKER = "QAI-KB-UNIQUE-LED-ZX31KNOWLEDGE"
SMT_MARKER = "QAI-KB-UNIQUE-SMT-YY88KNOWLEDGE"


def _cleanup(client: TestClient, marker: str) -> None:
    listed = client.get("/api/knowledge/documents", params={"source": "user_upload"}).json()
    for row in (listed.get("data") or {}).get("records") or []:
        if marker in (row.get("title") or "") or marker in (row.get("filename") or ""):
            client.delete(f"/api/knowledge/documents/{row['id']}")
    reload_knowledge()


def test_list_includes_builtin_demo_and_cannot_delete():
    client = TestClient(app)
    res = client.get("/api/knowledge/documents")
    assert res.status_code == 200
    records = res.json()["data"]["records"]
    assert records
    builtin = [r for r in records if r["source"] == "builtin_demo"]
    assert any(r["scenario"] == "led" and r["doc_type"] == "sop" for r in builtin)
    assert any(r["scenario"] == "smt" for r in builtin)
    assert all(r["source_label"] == "DEMO" for r in builtin)
    assert all(r["deletable"] is False for r in builtin)
    target = next(r for r in builtin if r["id"].startswith("builtin-"))
    blocked = client.delete(f"/api/knowledge/documents/{target['id']}")
    assert blocked.status_code == 400
    assert "不可删除" in blocked.json()["message"]
    still = client.get(f"/api/knowledge/documents/{target['id']}")
    assert still.status_code == 200
    body = still.json()["data"]
    assert "DEMO" in (body.get("title") or "") or "DEMO" in (body.get("content") or "")
    assert body["source"] == "builtin_demo"


def test_upload_list_detail_search_delete_and_scene_isolation():
    client = TestClient(app)
    _cleanup(client, MARKER)
    _cleanup(client, SMT_MARKER)
    try:
        led = client.post(
            "/api/knowledge/documents",
            data={"title": f"LED 测试文档 {MARKER}", "scenario": "led", "doc_type": "sop"},
            files={"file": ("led-test.md", f"# LED 测试文档 {MARKER}\n\n这是用户上传的 LED 专用句子 {MARKER}。\n", "text/markdown")},
        )
        assert led.status_code == 200, led.text
        led_doc = led.json()["data"]
        assert led_doc["source"] == "user_upload"
        assert led_doc["source_label"] == "用户上传"
        assert led_doc["deletable"] is True
        assert MARKER in led_doc["content"]

        smt = client.post(
            "/api/knowledge/documents",
            data={"title": f"SMT 测试文档 {SMT_MARKER}", "scenario": "smt", "doc_type": "case"},
            files={"file": ("smt-test.md", f"# SMT 测试文档 {SMT_MARKER}\n\n仅 SMT 可见 {SMT_MARKER}。\n", "text/markdown")},
        )
        assert smt.status_code == 200, smt.text
        smt_id = smt.json()["data"]["id"]
        led_id = led_doc["id"]

        listed = client.get("/api/knowledge/documents", params={"q": MARKER}).json()["data"]["records"]
        assert any(r["id"] == led_id for r in listed)
        filtered = client.get("/api/knowledge/documents", params={"scenario": "led", "source": "user_upload"}).json()["data"]["records"]
        assert any(r["id"] == led_id for r in filtered)
        assert all(r["scenario"] == "led" for r in filtered)

        detail = client.get(f"/api/knowledge/documents/{led_id}").json()["data"]
        assert detail["title"].startswith("LED 测试文档")

        reload_knowledge()
        led_hits = search_knowledge(scenario="led", query=MARKER, top_k=8)
        assert any(MARKER in (h.get("text") or h.get("snippet") or "") for h in led_hits)
        assert all("smt/" not in (h.get("doc_id") or "") or h.get("scenario") != "smt" for h in led_hits)
        assert not any(SMT_MARKER in (h.get("text") or h.get("snippet") or "") for h in led_hits)

        smt_hits = search_knowledge(scenario="smt", query=SMT_MARKER, top_k=8)
        assert any(SMT_MARKER in (h.get("text") or h.get("snippet") or "") for h in smt_hits)
        assert not any(MARKER in (h.get("text") or h.get("snippet") or "") for h in smt_hits)
        assert all(h.get("scenario") in {"smt", "general"} for h in smt_hits)

        tool = search_quality_knowledge("led", query=MARKER)
        found = (tool.data or {}).get("knowledge") or []
        assert any(MARKER in (h.get("snippet") or h.get("title") or "") for h in found)
        hit = next(h for h in found if MARKER in (h.get("snippet") or h.get("title") or ""))
        assert hit.get("source") == "user_upload"
        assert "根因" in (hit.get("disclaimer") or tool.message or "")
        assert "snippet" in hit and "text" not in hit  # 只回片段，不把整篇原文塞进工具结果

        api_search = client.get("/api/knowledge/search", params={"scenario": "led", "q": MARKER}).json()["data"]["records"]
        assert any(MARKER in (h.get("snippet") or h.get("text") or "") for h in api_search)

        deleted = client.delete(f"/api/knowledge/documents/{led_id}")
        assert deleted.status_code == 200
        assert client.get(f"/api/knowledge/documents/{led_id}").status_code == 404
        client.delete(f"/api/knowledge/documents/{smt_id}")
        reload_knowledge()
        assert not any(MARKER in (h.get("text") or "") for h in search_knowledge(scenario="led", query=MARKER, top_k=8))
    finally:
        _cleanup(client, MARKER)
        _cleanup(client, SMT_MARKER)


def test_upload_rejects_bad_scene_and_builtin_stays():
    client = TestClient(app)
    bad = client.post(
        "/api/knowledge/documents",
        data={"title": "x", "scenario": "color_temp", "doc_type": "sop"},
        files={"file": ("x.md", "# x\n", "text/markdown")},
    )
    assert bad.status_code == 400
    listed = client.get("/api/knowledge/documents").json()["data"]["records"]
    assert any(r["source"] == "builtin_demo" and r["scenario"] == "led" for r in listed)
