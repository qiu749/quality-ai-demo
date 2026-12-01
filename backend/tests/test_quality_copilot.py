from __future__ import annotations

from app.core.agent.analyze import decide_next_tool, run_analysis
from app.core.providers.normalize import resolve_test_type
from app.core.quality.cases import list_cases
from app.core.quality.tools import (
    evaluate_quality_rules,
    get_defect_distribution,
    get_process_parameters,
    get_yield_summary,
    group_quality_metrics,
)
from fastapi.testclient import TestClient

from app.main import app


def test_test_type_mapping_uses_present_fields_only():
    assert resolve_test_type({"testType": 2}) == 2
    assert resolve_test_type({"checkItem": "金线拉力"}) == 2
    assert resolve_test_type({"check_item": "管芯推力"}) == 1
    assert resolve_test_type({"info": "{\"测试项目\":\"金球推力\"}"}) is None  # 未解析 info 字符串时由 normalize_pull_record 先 extract
    rec = resolve_test_type({}, {"info_raw": {"测试项目": "金球推力"}})
    assert rec == 3
    assert resolve_test_type({"foo": "bar"}) is None
    assert resolve_test_type({"checkItem": "外观"}) is None


def test_health_and_scenarios_include_quality_scenes(prepared_env):
    client = TestClient(app)
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["data_source"] == "mock"
    assert "pull_force" in body["data"]["models"]
    assert "smt" not in body["data"]["models"]
    sc = client.get("/api/scenarios").json()
    ids = [s["id"] for s in sc["data"]["scenarios"]]
    assert "led" in ids and "smt" in ids and "pull_force" in ids
    smt = next(s for s in sc["data"]["scenarios"] if s["id"] == "smt")
    assert smt["enabled"] is True


def test_samples_accept_smt_and_led(prepared_env):
    client = TestClient(app)
    smt = client.get("/api/samples", params={"scenario": "smt", "size": 5})
    assert smt.status_code == 200
    assert smt.json()["ok"] is True
    assert smt.json()["data"]["total"] > 0
    assert "模拟" in (smt.json().get("data_source_label") or smt.json()["data_source_label"] or "")
    led = client.get("/api/samples", params={"scenario": "led", "size": 5})
    assert led.status_code == 200
    assert led.json()["ok"] is True
    unknown = client.get("/api/samples", params={"scenario": "color_temp"})
    assert unknown.status_code == 400


def test_predict_quality_scenes_are_not_400(prepared_env):
    client = TestClient(app)
    r = client.post("/api/predict", json={"scenario": "smt", "size": 4})
    assert r.status_code == 409
    r2 = client.post("/api/predict", json={"scenario": "color_temp"})
    assert r2.status_code == 400


def test_overview_and_tools_compute_yield(prepared_env):
    from app.core.providers.http_cache import reset_caches
    from app.core.quality.cases import get_case

    reset_caches()

    case = get_case("smt-equipment-concentration")
    summary = get_yield_summary("smt", start_time=case["start_time"], end_time=case["end_time"])
    assert summary.sample_size >= 20
    assert summary.data["qty"] == summary.sample_size or summary.data["qty"] <= summary.sample_size
    assert summary.data["yield_rate"] is not None
    assert summary.source == "mock"
    defects = get_defect_distribution("smt", start_time=case["start_time"], end_time=case["end_time"])
    assert defects.data["defects"]
    assert any(d["defect_type"] in {"桥连", "少锡"} for d in defects.data["defects"])
    groups = group_quality_metrics("smt", start_time=case["start_time"], end_time=case["end_time"], group_by="equipment")
    names = [g["name"] for g in groups.data["groups"]]
    assert "SMT-M07" in names
    bad = next(g for g in groups.data["groups"] if g["name"] == "SMT-M07")
    good = next(g for g in groups.data["groups"] if g["name"] == "SMT-A01")
    assert bad["yield_rate"] < good["yield_rate"]
    rules = evaluate_quality_rules("smt", start_time=case["start_time"], end_time=case["end_time"])
    cats = set(rules.data["categories"])
    assert "equipment" in cats or "defect_concentration" in cats
    params = get_process_parameters("led")
    assert params.available is False
    assert "数据不具备" in params.message

    client = TestClient(app)
    overview = client.get("/api/quality/overview", params={"scenario": "smt", "case_id": case["id"]})
    assert overview.status_code == 200
    body = overview.json()
    assert body["data"]["summary"]["data"]["qty"] == summary.data["qty"]
    assert body["data"]["summary"]["data"]["yield_rate"] == summary.data["yield_rate"]
    assert body["data"]["scene_data_source"] == "mock"


def test_agent_two_cases_take_different_paths(prepared_env):
    cases = {c["id"]: c for c in list_cases()}
    smt = cases["smt-equipment-concentration"]
    led = cases["led-material-yield-drop"]
    a = run_analysis(
        scenario=smt["scenario"],
        task=smt["task"],
        start_time=smt["start_time"],
        end_time=smt["end_time"],
        case_id=smt["id"],
    )
    b = run_analysis(
        scenario=led["scenario"],
        task=led["task"],
        start_time=led["start_time"],
        end_time=led["end_time"],
        case_id=led["id"],
    )
    assert a["tool_names"][0] == "get_yield_summary"
    assert b["tool_names"][0] == "get_yield_summary"
    assert a["tool_names"] != b["tool_names"]
    for name in smt["must_call"]:
        assert name in a["tool_names"], a["tool_names"]
    for name in led["must_call"]:
        assert name in b["tool_names"], b["tool_names"]
    # 设备案例应看不良/设备对比；物料案例应看趋势与追溯。
    # 发现潜在风险后仍可继续追溯批次，不再把“不做 get_batch_trace”当作设备案例的硬约束。
    assert "get_defect_distribution" in a["tool_names"]
    assert "get_yield_trend" in b["tool_names"]
    assert "get_batch_trace" in b["tool_names"]
    assert "equipment" in (a["categories"] or []) or "defect_concentration" in (a["categories"] or [])
    assert "yield_drop" in (b["categories"] or []) or "material_lot" in (b["categories"] or [])
    # 不跑完全部工具
    all_tools = {
        "get_yield_summary",
        "get_yield_trend",
        "get_defect_distribution",
        "group_quality_metrics",
        "compare_quality_metrics",
        "get_batch_trace",
        "get_process_parameters",
        "detect_trend_anomaly",
        "evaluate_quality_rules",
        "search_quality_knowledge",
    }
    assert set(a["tool_names"]) != all_tools
    assert "get_process_parameters" not in a["tool_names"]
    assert a["diagnosis"]
    assert a["risks"]
    assert b["risks"]
    assert "DEMO" in (a["rule_disclaimer"] or a["disclaimer"])

    client = TestClient(app)
    resp = client.post("/api/agent/analyze", json={"case_id": smt["id"]})
    assert resp.status_code == 200
    saved = resp.json()["data"]
    assert saved["analysis_id"]
    detail = client.get(f"/api/analyses/{saved['analysis_id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["tool_names"] == saved["tool_names"]


def test_decide_policy_does_not_always_pick_same_second_tool():
    base = {
        "scenario": "smt",
        "start_time": "t0",
        "end_time": "t1",
        "filters": {},
        "calls": [{"tool": "get_yield_summary", "arguments": {}}, {"tool": "evaluate_quality_rules", "arguments": {}}],
        "results": {"evaluate_quality_rules": {"data": {"categories": ["equipment", "defect_concentration"], "hits": [{"category": "equipment"}]}}},
    }
    name_a, args_a, _ = decide_next_tool(base)  # type: ignore[arg-type]
    base_led = {
        **base,
        "scenario": "led",
        "results": {"evaluate_quality_rules": {"data": {"categories": ["yield_drop", "material_lot"], "hits": [{"category": "material_lot"}]}}},
    }
    name_b, args_b, _ = decide_next_tool(base_led)  # type: ignore[arg-type]
    assert name_a != name_b or (args_a or {}) != (args_b or {})
    assert name_a == "get_defect_distribution"
    assert name_b == "get_yield_trend"



def test_overview_reuses_one_record_load_and_caches_payload(prepared_env, monkeypatch):
    from app.core.providers.http_cache import reset_caches
    from app.core.providers.mock_mom import MockMOMProvider

    reset_caches()
    counts = {"n": 0}
    orig = MockMOMProvider.list_pull_force

    def wrapped(self, *args, **kwargs):
        counts["n"] += 1
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(MockMOMProvider, "list_pull_force", wrapped)
    client = TestClient(app)
    first = client.get("/api/quality/overview", params={"scenario": "led"})
    assert first.status_code == 200
    body = first.json()
    assert body["ok"] is True
    assert body["data"]["start_time"]
    assert body["data"]["end_time"]
    # 7 个面板若各自走一遍，mock 也会打 7 次；请求内缓存后应只拉一次数据。
    assert counts["n"] <= 2
    first_qty = body["data"]["summary"]["data"]["qty"]
    second = client.get(
        "/api/quality/overview",
        params={
            "scenario": "led",
            "start_time": body["data"]["start_time"],
            "end_time": body["data"]["end_time"],
        },
    )
    assert second.status_code == 200
    assert second.json().get("cached") is True
    assert counts["n"] <= 2
    assert second.json()["data"]["summary"]["data"]["qty"] == first_qty


def test_overview_real_led_samples_pages_once_and_keeps_gap(prepared_env, monkeypatch):
    from app.core.providers.base import ProviderResult
    from app.core.providers.http_cache import reset_caches
    from app.core.quality.loader import OVERVIEW_MAX_PAGES_PER_TYPE, REAL_MAX_PAGES_PER_TYPE, REAL_PAGE_SIZE
    from app.api import routes_quality

    reset_caches()
    calls: list[dict] = []

    class FakeProvider:
        source = "real"
        source_label = "真实 MOM（只读）"

        def list_pull_force(
            self,
            *,
            process_type=None,
            wo_no=None,
            barcode=None,
            test_type=None,
            current=1,
            size=50,
            start_time=None,
            end_time=None,
        ):
            # 真实模式不得把未核实的时间参数传给接口。
            assert start_time is None
            assert end_time is None
            calls.append({"process_type": process_type, "current": current, "size": size})
            records = []
            for i in range(size):
                records.append(
                    {
                        "check_time": "2026-12-01T00:00:00Z",
                        "result": "OK" if i % 10 else "NG",
                        "process_type": process_type,
                        "process_type_label": "WB 焊线" if process_type == 1 else "PB 固晶",
                        "force": 10,
                        "min_ok_value": 1,
                        "max_ok_value": 20,
                        "machine_name": f"EQ-{process_type}",
                        "part_model": "LED-A",
                        "batch_no": "LOT-1",
                    }
                )
            return ProviderResult(
                records=records,
                source="real",
                source_label="真实 MOM（只读）",
                connected=True,
                total=120000,
                message="真实白光拉力/推力数据（只读）",
            )

    monkeypatch.setattr(routes_quality, "provider_for", lambda **kwargs: FakeProvider())
    client = TestClient(app)
    resp = client.get(
        "/api/quality/overview",
        params={
            "scenario": "led",
            "start_time": "2026-11-24T00:00:00Z",
            "end_time": "2026-12-02T00:00:00Z",
            "sample": "overview",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["data"]["scene_data_source"] == "real"
    assert "mock" not in (body["data"]["scene_data_source_label"] or "").lower()
    assert len(calls) <= 2 * OVERVIEW_MAX_PAGES_PER_TYPE
    assert len(calls) < 7 * 2 * REAL_MAX_PAGES_PER_TYPE
    assert {c["process_type"] for c in calls} == {1, 2}
    assert max(c["current"] for c in calls) <= OVERVIEW_MAX_PAGES_PER_TYPE
    gaps = " ".join(body.get("gaps") or [])
    assert "统计可能不完整" in gaps or "已按最近记录抽样" in gaps
    assert body["data"]["truncated"] is True or body["data"]["sampled"] is True
    expected_qty = 2 * OVERVIEW_MAX_PAGES_PER_TYPE * REAL_PAGE_SIZE
    assert body["data"]["summary"]["data"]["qty"] == expected_qty
    assert body["data"]["summary"]["data"]["fail_qty"] + body["data"]["summary"]["data"]["pass_qty"] == expected_qty


def test_overview_does_not_cache_real_disconnect(prepared_env, monkeypatch):
    from app.core.providers.base import ProviderResult
    from app.core.providers.http_cache import reset_caches
    from app.api import routes_quality

    reset_caches()
    counts = {"n": 0}

    class FailProvider:
        source = "real"
        source_label = "真实 MOM（只读）"

        def list_pull_force(self, **kwargs):
            counts["n"] += 1
            return ProviderResult(
                records=[],
                source="real",
                source_label="真实 MOM（只读）",
                connected=False,
                message="真实 MOM 请求失败: Timeout",
                gaps=["真实拉力接口未接入或当前网络不可达"],
            )

    monkeypatch.setattr(routes_quality, "provider_for", lambda **kwargs: FailProvider())
    client = TestClient(app)
    params = {"scenario": "led", "start_time": "2026-11-24T00:00:00Z", "end_time": "2026-12-02T00:00:00Z"}
    a = client.get("/api/quality/overview", params=params)
    b = client.get("/api/quality/overview", params=params)
    assert a.status_code == 200
    assert b.status_code == 200
    assert a.json()["data"]["scene_data_source"] == "real"
    assert b.json().get("cached") is not True
    assert counts["n"] >= 2
    assert "模拟" not in (a.json()["data"].get("scene_data_source_label") or "")


def test_measurement_analysis_on_perfect_yield(prepared_env):
    from app.core.quality.compute import analyze_measurements

    # 全部合格，但测量值下降并逼近规格下限
    records = []
    for i in range(40):
        force = 12.0 - i * 0.12  # 从 12 降到约 7.32，下限 6
        records.append(
            {
                "passed": True,
                "result": "OK",
                "force": force,
                "min_ok_value": 6.0,
                "max_ok_value": 20.0,
                "check_time": f"2026-11-01T{8 + i // 3:02d}:00:00Z" if 8 + i // 3 < 24 else "2026-11-02T01:00:00Z",
                "inspect_time": f"2026-11-01T{8 + i // 3:02d}:00:00Z" if 8 + i // 3 < 24 else "2026-11-02T01:00:00Z",
                "test_type": 2,
                "test_type_label": "金线拉力",
                "machine_name": "WB-01" if i < 20 else "WB-02",
                "part_model": "LED-A",
            }
        )
    # 调整时间使其严格递增
    from datetime import datetime, timedelta, timezone

    start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    for i, rec in enumerate(records):
        ts = start + timedelta(hours=i)
        rec["check_time"] = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        rec["inspect_time"] = rec["check_time"]
        rec["machine_name"] = "WB-01" if i < 20 else "WB-09"
        if rec["machine_name"] == "WB-09":
            rec["force"] = 7.0 - (i - 20) * 0.05

    result = analyze_measurements(records)
    assert result["available"] is True
    types = {f["type"] for f in result["findings"] if f.get("kind") != "暂无法判断"}
    assert types, result["findings"]
    assert types & {"measurement_drop", "distribution_shift", "near_spec_limit", "machine_name_difference", "near_spec_limit_share", "low_cpk", "volatility_increase"}
    assert any(c["type"] in {"measurement_trend", "measurement_distribution", "spec_comparison"} for c in result["charts"])


def test_measurement_missing_fields_is_unknown_not_no_risk(prepared_env):
    from app.core.quality.compute import analyze_measurements

    records = [{"passed": True, "result": "OK", "check_time": "2026-11-01T00:00:00Z"} for _ in range(10)]
    result = analyze_measurements(records)
    assert result["available"] is False
    assert "暂无法判断" in (result["status"] + result["message"])
    assert "无风险" not in result["message"]


def test_perfect_yield_agent_still_runs_process_analysis(prepared_env, monkeypatch):
    from app.core.providers.base import ProviderResult
    from app.core.providers.mock_mom import MockMOMProvider
    from datetime import datetime, timedelta, timezone

    start = datetime(2026, 11, 20, tzinfo=timezone.utc)

    def fake_list(self, **kwargs):
        recs = []
        for i in range(36):
            ts = start + timedelta(hours=i)
            recs.append(
                {
                    "id": 90000 + i,
                    "check_time": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "result": "OK",
                    "force": 11.5 - i * 0.08,
                    "min_ok_value": 6,
                    "max_ok_value": 20,
                    "process_type": 1,
                    "process_type_label": "WB 焊线",
                    "test_type": 2,
                    "test_type_label": "金线拉力",
                    "check_item": "金线拉力",
                    "machine_name": "EQ-A" if i < 18 else "EQ-B",
                    "part_model": "LED-X",
                    "batch_no": "LOT-OK",
                }
            )
        return ProviderResult(records=recs, source="mock", source_label="模拟 MOM", connected=True, total=36)

    monkeypatch.setattr(MockMOMProvider, "list_pull_force", fake_list)
    result = run_analysis(
        scenario="led",
        task="识别潜在质量风险",
        start_time="2026-11-20T00:00:00Z",
        end_time="2026-11-22T00:00:00Z",
        case_id=None,
        provider=MockMOMProvider(),
    )
    assert "analyze_measurement_process" in result["tool_names"]
    kinds = {r.get("kind") for r in result["risks"]}
    assert "无风险" not in str(result.get("diagnosis"))
    assert kinds & {"潜在风险", "暂无法判断"}
    report = result.get("report") or {}
    assert report.get("metrics", {}).get("inspection_pass_rate_label") == "检验合格率"
    assert "生产良率" not in (report.get("metrics", {}).get("inspection_pass_rate_label") or "")
    conclusion = (report.get("conclusion") or {}).get("narrative") or result["diagnosis"]
    assert "无风险" not in conclusion or "不能" in conclusion or "不是" in conclusion


def test_different_tasks_take_different_paths_on_same_window(prepared_env, monkeypatch):
    from app.core.providers.base import ProviderResult
    from app.core.providers.mock_mom import MockMOMProvider
    from datetime import datetime, timedelta, timezone

    start = datetime(2026, 11, 20, tzinfo=timezone.utc)

    def fake_list(self, **kwargs):
        recs = []
        for i in range(30):
            ts = start + timedelta(hours=i)
            recs.append(
                {
                    "id": 80000 + i,
                    "check_time": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "result": "OK",
                    "force": 10,
                    "min_ok_value": 6,
                    "max_ok_value": 20,
                    "process_type": 1,
                    "test_type": 2,
                    "test_type_label": "金线拉力",
                    "machine_name": "EQ-A" if i % 2 == 0 else "EQ-B",
                    "part_model": "LED-X",
                    "batch_no": "LOT-OK",
                }
            )
        return ProviderResult(records=recs, source="mock", source_label="模拟 MOM", connected=True, total=30)

    monkeypatch.setattr(MockMOMProvider, "list_pull_force", fake_list)
    provider = MockMOMProvider()
    a = run_analysis(
        scenario="led",
        task="对比不同设备质量表现",
        start_time="2026-11-20T00:00:00Z",
        end_time="2026-11-22T00:00:00Z",
        provider=provider,
    )
    b = run_analysis(
        scenario="led",
        task="分析拉力、推力质量趋势",
        start_time="2026-11-20T00:00:00Z",
        end_time="2026-11-22T00:00:00Z",
        provider=provider,
    )
    assert a["tool_names"] != b["tool_names"]
    assert "group_quality_metrics" in a["tool_names"]
    assert "get_yield_trend" in b["tool_names"] or "detect_trend_anomaly" in b["tool_names"]
    assert "analyze_measurement_process" in a["tool_names"]
    assert "analyze_measurement_process" in b["tool_names"]


def test_coverage_labels_and_insufficient_is_not_no_risk():
    from app.core.quality.coverage import classify_coverage

    unavailable = classify_coverage(source="real", connected=False, sample_size=0, extras={})
    assert unavailable["class"] == "unavailable"
    assert unavailable["label"] == "数据不可用"
    mock = classify_coverage(source="mock", connected=True, sample_size=10, extras={})
    assert mock["class"] == "mock"
    assert mock["label"] == "模拟数据"
    partial = classify_coverage(
        source="real",
        connected=True,
        sample_size=100,
        extras={"truncated": True, "sampled": True, "reported_total": 120000},
    )
    assert partial["class"] == "partial"
    assert partial["label"] == "部分数据"
    assert partial["can_generalize"] is False
    assert "无风险" not in partial["summary"]


def test_analyze_async_cancel_and_retry_endpoints(prepared_env):
    client = TestClient(app)
    started = client.post("/api/agent/analyze", json={"case_id": "smt-equipment-concentration", "async_mode": True})
    assert started.status_code == 200
    job_id = started.json()["data"]["job_id"]
    assert started.json()["data"]["status"] in {"queued", "running", "completed"}
    polled = client.get(f"/api/agent/jobs/{job_id}")
    assert polled.status_code == 200
    cancelled = client.post(f"/api/agent/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    retried = client.post(f"/api/agent/jobs/{job_id}/retry")
    assert retried.status_code == 200
    assert retried.json()["data"]["job_id"] != job_id


def test_parse_csv_force_and_multi_pass_result():
    from app.core.providers.normalize import normalize_pull_record, parse_force_values
    from app.core.quality.compute import analyze_measurements, measurement_records
    from app.core.quality.loader import _is_pass

    assert parse_force_values("9.992,9.860,10.942") == [9.992, 9.86, 10.942]
    rec = normalize_pull_record(
        {
            "force": "9.992,9.860,10.942,9.408,10.060,9.420",
            "passForce": "6.00",
            "result": "Pass",
            "checkItem": "WP100g",
            "partModel": "LED-A",
            "checkTime": "2026-12-01T06:00:00Z",
            "info": {"生产机台": "G01", "批单号": "LOT-1"},
        }
    )
    assert rec["force_values"] and len(rec["force_values"]) == 6
    assert rec["min_ok_value"] == 6.0
    assert rec["machine_name"] == "G01"
    assert rec["batch_no"] == "LOT-1"
    assert _is_pass({"result": "Pass,Pass,Pass,Pass,Pass"}) is True
    assert _is_pass({"result": "Pass,NG"}) is False
    points = measurement_records([rec])
    assert len(points) == 6
    assert all(p["test_type_label"] == "WP100g" for p in points)
    mixed = [
        {**rec, "check_item": "WP100g", "force_values": rec["force_values"], "min_ok_value": 6.0, "passed": True, "inspect_time": rec["check_time"]},
        {
            "check_item": "BS250G",
            "force_values": [40.0, 41.0, 39.0, 38.0],
            "min_ok_value": 30.0,
            "passed": True,
            "inspect_time": "2026-12-01T07:00:00Z",
            "machine_name": "G02",
            "part_model": "LED-A",
        },
    ]
    # 补充时间序列使过程分析可运行
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    many = []
    for i in range(20):
        many.append(
            {
                "check_item": "WP100g",
                "force_values": [10 - i * 0.05, 9.8 - i * 0.05, 10.2 - i * 0.05],
                "min_ok_value": 6.0,
                "passed": True,
                "inspect_time": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "machine_name": "G01",
                "part_model": "LED-A",
            }
        )
    result = analyze_measurements(many)
    assert result["available"] is True
    labels = {s["label"] for s in result["series"]}
    assert "WP100g" in labels
