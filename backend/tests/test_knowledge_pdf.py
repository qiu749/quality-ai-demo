from pathlib import Path

from fastapi.testclient import TestClient

from app.core.knowledge.parse import parse_pdf_to_dir
from app.core.knowledge.pdf_fixture import DEFAULT_MARKERS, build_demo_pdf
from app.core.knowledge.search import reload_knowledge, search_knowledge
from app.core.quality.tools import search_quality_knowledge
from app.main import app

LED_MARKER = DEFAULT_MARKERS["body"]
TABLE_MARKER = DEFAULT_MARKERS["table"]
FIG_MARKER = DEFAULT_MARKERS["fig"]
SMT_MARKER = "QAI-KB-PDF-SMT-R9P2ISOLATE"


def _cleanup(client: TestClient, *markers: str) -> None:
    listed = client.get("/api/knowledge/documents", params={"source": "user_upload"}).json()
    for row in (listed.get("data") or {}).get("records") or []:
        blob = (row.get("title") or "") + (row.get("filename") or "")
        if any(m in blob for m in markers):
            client.delete(f"/api/knowledge/documents/{row['id']}")
    reload_knowledge()


def _pdf_bytes(tmp_path: Path, markers=None, title="LED 封装拉力检验标准（DEMO）") -> bytes:
    path = tmp_path / "fixture.pdf"
    build_demo_pdf(path, markers=markers, title=title)
    return path.read_bytes()


def test_parse_fixture_extracts_table_figure_and_previews(tmp_path):
    pdf = tmp_path / "led-demo.pdf"
    build_demo_pdf(pdf)
    dest = tmp_path / "parsed"
    result = parse_pdf_to_dir(pdf.read_bytes(), dest)
    assert result.page_count == 2
    assert result.parse_status in {"ok", "partial"}
    assert result.has_tables
    assert result.has_figures
    assert TABLE_MARKER in result.content_md
    assert "|" in result.content_md and "金线拉力" in result.content_md
    assert FIG_MARKER in result.content_md or any(FIG_MARKER in (f.get("caption") or "") for f in result.figures)
    assert (dest / "original.pdf").is_file()
    assert (dest / "content.md").is_file()
    assert (dest / "pages" / "page-001.jpg").is_file() or (dest / "pages" / "page-001.png").is_file()
    assert any((dest / "figures").glob("fig-*.png"))
    assert LED_MARKER in result.content_md
    assert DEFAULT_MARKERS["col"] in result.content_md


def test_upload_parse_search_scene_isolation_and_delete(tmp_path):
    client = TestClient(app)
    _cleanup(client, LED_MARKER, TABLE_MARKER, SMT_MARKER)
    led_bytes = _pdf_bytes(tmp_path)
    smt_path = tmp_path / "smt.pdf"
    build_demo_pdf(
        smt_path,
        markers={"body": SMT_MARKER, "table": SMT_MARKER, "fig": "SMT-FIG-" + SMT_MARKER, "col": SMT_MARKER},
        title=f"SMT 测试文档 {SMT_MARKER}",
    )
    try:
        led = client.post(
            "/api/knowledge/documents",
            data={"title": f"LED PDF 测试 {LED_MARKER}", "scenario": "led", "doc_type": "standard"},
            files={"file": ("led-standard.pdf", led_bytes, "application/pdf")},
        )
        assert led.status_code == 200, led.text
        doc = led.json()["data"]
        led_id = doc["id"]
        assert doc["media_kind"] == "pdf"
        assert doc["kind_label"] == "PDF"
        assert doc["source"] == "user_upload"
        assert doc["deletable"] is True
        assert doc["page_count"] == 2
        assert doc["has_tables"] is True
        assert doc["has_figures"] is True
        assert TABLE_MARKER in (doc.get("content") or "")
        assert any("|" in (t.get("markdown") or "") for t in (doc.get("tables") or [])) or "|" in (doc.get("content") or "")
        assert doc.get("pages")
        assert doc.get("figures")
        assert "/api/knowledge/documents/" in ((doc.get("pages") or [{}])[0].get("preview_url") or "")
        assert "/api/knowledge/documents/" in ((doc.get("figures") or [{}])[0].get("url") or "")

        listed = client.get("/api/knowledge/documents", params={"q": LED_MARKER}).json()["data"]["records"]
        row = next(r for r in listed if r["id"] == led_id)
        assert row["media_kind"] == "pdf"

        preview = client.get(doc["pages"][0]["preview_url"])
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("image/")
        fig = client.get(doc["figures"][0]["url"])
        assert fig.status_code == 200
        assert fig.headers["content-type"].startswith("image/")
        original = client.get(f"/api/knowledge/documents/{led_id}/original")
        assert original.status_code == 200
        assert original.headers["content-type"].startswith("application/pdf")
        assert original.content[:4] == b"%PDF"

        smt = client.post(
            "/api/knowledge/documents",
            data={"title": f"SMT PDF {SMT_MARKER}", "scenario": "smt", "doc_type": "case"},
            files={"file": ("smt-case.pdf", smt_path.read_bytes(), "application/pdf")},
        )
        assert smt.status_code == 200, smt.text
        smt_id = smt.json()["data"]["id"]

        reload_knowledge()
        led_hits = search_knowledge(scenario="led", query=TABLE_MARKER, top_k=10)
        assert any(TABLE_MARKER in (h.get("text") or h.get("snippet") or h.get("table_summary") or "") for h in led_hits)
        assert any(h.get("doc_id") == led_id for h in led_hits)
        assert not any(SMT_MARKER in (h.get("text") or h.get("snippet") or "") for h in led_hits)
        assert all(h.get("scenario") in {"led", "pull_force", "general", ""} for h in led_hits)

        fig_hits = search_knowledge(scenario="led", query=FIG_MARKER, top_k=10)
        assert any(FIG_MARKER in (h.get("text") or h.get("snippet") or h.get("figure_caption") or "") for h in fig_hits)

        smt_hits = search_knowledge(scenario="smt", query=SMT_MARKER, top_k=10)
        assert any(SMT_MARKER in (h.get("text") or h.get("snippet") or "") for h in smt_hits)
        assert not any(LED_MARKER in (h.get("text") or h.get("snippet") or "") for h in smt_hits)
        assert all(h.get("scenario") in {"smt", "general"} for h in smt_hits)

        tool = search_quality_knowledge("led", query=TABLE_MARKER)
        found = (tool.data or {}).get("knowledge") or []
        hit = next(h for h in found if h.get("doc_id") == led_id or TABLE_MARKER in (h.get("snippet") or h.get("table_summary") or ""))
        assert hit["doc_id"] == led_id
        assert "text" not in hit
        assert "根因" in (hit.get("disclaimer") or tool.message or "")
        assert hit.get("page") or hit.get("table_summary") or hit.get("kind") in {"table", "standard", "sop", "doc"}

        api_search = client.get("/api/knowledge/search", params={"scenario": "led", "q": TABLE_MARKER}).json()["data"]["records"]
        assert any(r.get("doc_id") == led_id for r in api_search)
        assert all("text" not in r for r in api_search)

        # 删除后文件和检索都应清理
        from app.config import get_settings
        from app.db.knowledge import document_dir, get_by_rel_path

        rel = doc["rel_path"]
        folder = Path(get_settings().knowledge_dir) / "uploads" / "led" / led_id
        assert folder.is_dir()
        deleted = client.delete(f"/api/knowledge/documents/{led_id}")
        assert deleted.status_code == 200
        assert client.get(f"/api/knowledge/documents/{led_id}").status_code == 404
        assert not folder.exists()
        assert document_dir(rel) is None or not Path(get_settings().knowledge_dir, rel).exists()
        reload_knowledge()
        leftover = search_knowledge(scenario="led", query=TABLE_MARKER, top_k=10)
        assert not any(h.get("doc_id") == led_id for h in leftover)
        client.delete(f"/api/knowledge/documents/{smt_id}")
    finally:
        _cleanup(client, LED_MARKER, TABLE_MARKER, SMT_MARKER)


def test_upload_rejects_non_pdf_binary_as_unsupported():
    client = TestClient(app)
    bad = client.post(
        "/api/knowledge/documents",
        data={"title": "x", "scenario": "led", "doc_type": "sop"},
        files={"file": ("x.bin", b"\x00\x01not-a-pdf", "application/octet-stream")},
    )
    assert bad.status_code == 400
    assert "PDF" in bad.json()["message"] or "支持" in bad.json()["message"]
