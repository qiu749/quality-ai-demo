from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.knowledge import vectors as kb_vectors
from app.core.knowledge.ocr import ocr_available
from app.core.knowledge.parse import parse_pdf_to_dir
from app.core.knowledge.pdf_fixture import (
    OCR_MARKER,
    SEMANTIC_BODY,
    SEMANTIC_MARKER,
    SEMANTIC_QUERY,
    build_scanned_pdf,
    build_semantic_markdown,
)
from app.core.knowledge.search import reload_knowledge, search_knowledge
from app.core.knowledge.vectors import ensure_vector_index, vector_index_ready
from app.core.quality.tools import search_quality_knowledge
from app.main import app

SMT_SEM_MARKER = "QAI-KB-SEM-SMT-J4C7PASTE"


def _cleanup(client: TestClient, *markers: str) -> None:
    listed = client.get("/api/knowledge/documents", params={"source": "user_upload"}).json()
    for row in (listed.get("data") or {}).get("records") or []:
        blob = (row.get("title") or "") + (row.get("filename") or "") + (row.get("id") or "")
        if any(m in blob for m in markers):
            client.delete(f"/api/knowledge/documents/{row['id']}")
    reload_knowledge()


def test_ocr_engine_is_available_and_reads_scanned_pdf(tmp_path):
    assert ocr_available(), "本机 RapidOCR 必须可用，不能再跳过扫描页"
    pdf = tmp_path / "scanned.pdf"
    build_scanned_pdf(pdf)
    import pymupdf

    doc = pymupdf.open(pdf)
    layer = doc[0].get_text("text") or ""
    doc.close()
    assert OCR_MARKER not in layer

    parsed = parse_pdf_to_dir(pdf.read_bytes(), tmp_path / "parsed")
    assert parsed.ocr_available is True
    assert parsed.ocr_used is True
    assert OCR_MARKER in parsed.content_md
    assert parsed.pages and parsed.pages[0].get("ocr") is True


def test_ocr_upload_search_and_delete(tmp_path):
    client = TestClient(app)
    _cleanup(client, OCR_MARKER)
    pdf = tmp_path / "scan.pdf"
    build_scanned_pdf(pdf)
    try:
        res = client.post(
            "/api/knowledge/documents",
            data={"title": f"LED 扫描验收 {OCR_MARKER}", "scenario": "led", "doc_type": "standard"},
            files={"file": ("led-scan.pdf", pdf.read_bytes(), "application/pdf")},
        )
        assert res.status_code == 200, res.text
        doc = res.json()["data"]
        assert doc["media_kind"] == "pdf"
        assert doc.get("ocr_used") is True
        assert OCR_MARKER in (doc.get("content") or "")
        doc_id = doc["id"]

        reload_knowledge()
        hits = search_knowledge(scenario="led", query=OCR_MARKER, top_k=10)
        assert any(h.get("doc_id") == doc_id or OCR_MARKER in (h.get("text") or h.get("snippet") or "") for h in hits)

        smt = search_knowledge(scenario="smt", query=OCR_MARKER, top_k=10)
        assert not any(h.get("doc_id") == doc_id or OCR_MARKER in (h.get("text") or h.get("snippet") or "") for h in smt)

        folder = Path(get_settings().knowledge_dir) / "uploads" / "led" / doc_id
        assert folder.is_dir()
        deleted = client.delete(f"/api/knowledge/documents/{doc_id}")
        assert deleted.status_code == 200
        assert client.get(f"/api/knowledge/documents/{doc_id}").status_code == 404
        assert not folder.exists()
        reload_knowledge()
        leftover = search_knowledge(scenario="led", query=OCR_MARKER, top_k=10)
        assert not any(h.get("doc_id") == doc_id for h in leftover)
    finally:
        _cleanup(client, OCR_MARKER)


def test_semantic_hybrid_search_and_scene_isolation(repo_root, monkeypatch):
    monkeypatch.setattr(kb_vectors, "model_dir", lambda: repo_root / "data" / kb_vectors.MODEL_REL)
    assert vector_index_ready(), "本地 BGE 向量索引必须可用"
    client = TestClient(app)
    _cleanup(client, SEMANTIC_MARKER, SMT_SEM_MARKER)
    try:
        led = client.post(
            "/api/knowledge/documents",
            data={"title": f"LED 语义验收 {SEMANTIC_MARKER}", "scenario": "led", "doc_type": "case"},
            files={"file": ("led-semantic.md", build_semantic_markdown().encode("utf-8"), "text/markdown")},
        )
        assert led.status_code == 200, led.text
        led_id = led.json()["data"]["id"]
        assert SEMANTIC_MARKER in (led.json()["data"].get("content") or "")

        smt_body = (
            f"# SMT 锡膏桥连排查说明（DEMO）\n\n"
            f"钢网开孔堵塞或印刷压力过大时，容易出现锡膏桥连。应先检查钢网清洁与印刷参数。"
            f"文档标记 {SMT_SEM_MARKER}。\n"
        )
        smt = client.post(
            "/api/knowledge/documents",
            data={"title": f"SMT 语义验收 {SMT_SEM_MARKER}", "scenario": "smt", "doc_type": "case"},
            files={"file": ("smt-semantic.md", smt_body.encode("utf-8"), "text/markdown")},
        )
        assert smt.status_code == 200, smt.text
        smt_id = smt.json()["data"]["id"]

        ensure_vector_index()
        # 语义查询不得包含正文里的「金线键合强度」「规格下限」「线材批次」等原句
        assert "金线键合" not in SEMANTIC_QUERY
        assert "规格下限" not in SEMANTIC_QUERY
        assert "线材批次" not in SEMANTIC_QUERY
        assert SEMANTIC_QUERY.split()[0] not in SEMANTIC_BODY or "焊线拉力不够" not in SEMANTIC_BODY
        assert "焊线拉力不够" not in SEMANTIC_BODY

        hits = search_knowledge(scenario="led", query=SEMANTIC_QUERY, top_k=8)
        assert any(h.get("doc_id") == led_id for h in hits), [ (h.get("doc_id"), h.get("title"), h.get("vector_score"), h.get("match")) for h in hits ]
        hit = next(h for h in hits if h.get("doc_id") == led_id)
        assert hit.get("vector_score", 0) >= 0.40
        assert hit.get("match") in {"semantic", "hybrid"}
        assert not any(h.get("doc_id") == smt_id for h in hits)

        smt_hits = search_knowledge(scenario="smt", query="锡膏连锡时先看钢网还是印刷机？", top_k=8)
        assert any(h.get("doc_id") == smt_id for h in smt_hits), [ (h.get("title"), h.get("vector_score")) for h in smt_hits ]
        assert not any(h.get("doc_id") == led_id for h in smt_hits)

        api = client.get("/api/knowledge/search", params={"scenario": "led", "q": SEMANTIC_QUERY, "top_k": 8}).json()["data"]["records"]
        assert any(r.get("doc_id") == led_id for r in api)
        assert all("text" not in r for r in api)

        tool = search_quality_knowledge("led", query=SEMANTIC_QUERY)
        found = (tool.data or {}).get("knowledge") or []
        tool_hit = next(h for h in found if h.get("doc_id") == led_id)
        assert "text" not in tool_hit
        assert "根因" in (tool_hit.get("disclaimer") or tool.message or "")

        # 删除后向量与检索都应清理
        client.delete(f"/api/knowledge/documents/{led_id}")
        client.delete(f"/api/knowledge/documents/{smt_id}")
        reload_knowledge()
        ensure_vector_index()
        after = search_knowledge(scenario="led", query=SEMANTIC_QUERY, top_k=8)
        assert not any(h.get("doc_id") in {led_id, smt_id} for h in after)
        after_kw = search_knowledge(scenario="led", query=SEMANTIC_MARKER, top_k=8)
        assert not any(h.get("doc_id") == led_id for h in after_kw)
    finally:
        _cleanup(client, SEMANTIC_MARKER, SMT_SEM_MARKER)
