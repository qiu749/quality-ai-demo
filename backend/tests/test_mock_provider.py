from app.core.evidence import collect_evidence
from app.core.providers.mock_mom import MockMOMProvider
from app.core.providers.normalize import normalize_wo_no


def test_mock_lists_and_enriches(prepared_env):
    provider = MockMOMProvider(prepared_env)
    health = provider.health()
    assert health["connected"] is True
    assert health["source"] == "mock"
    page = provider.list_pull_force(current=1, size=10)
    assert page.connected
    assert page.source == "mock"
    assert page.total > 10
    rec = page.records[0]
    assert "force" in rec
    assert rec["test_type"] in (1, 2, 3)
    assert "min_ok_value" in rec
    assert "result" in rec
    assert rec["has_powder"] in (0, 1)


def test_wo_suffix_alignment():
    assert normalize_wo_no("5101-26101000-01") == "5101-26101000"
    assert normalize_wo_no("5101-261126024") == "5101-261126024"


def test_process_tracking_and_powder_gaps(prepared_env):
    provider = MockMOMProvider(prepared_env)
    rec = provider.list_pull_force(current=1, size=1).records[0]
    ev = collect_evidence(provider, rec)
    assert ev["tracking"]["connected"] is True
    codes = {s["step_code"] for s in ev["tracking"]["steps"]}
    assert "PB" in codes and "WB" in codes
    # 焊线步骤不得出现编造的设定参数
    for step in ev["tracking"]["steps"]:
        if step["step_code"] == "WB":
            params = step.get("params") or {}
            blob = " ".join(list(params.keys()) + [str(step.get("remark") or "")])
            for forbidden in ("超声", "ultrasonic", "键合力", "bondForce", "线弧", "程序号"):
                assert forbidden not in params
            remark = step.get("remark") or ""
            assert ("未做数采" in remark or "设定参数" in remark or "不编造" in remark) or not params
    # 配粉对不上要标明
    no_powder = provider.get_powder_details("5101-261126024")
    assert no_powder["matched"] is False
    assert "没有配粉" in no_powder["message"] or "0 条" in no_powder["message"]
    assert ev["spc"]["records"]
    assert "色温" in ev["disclaimer"] or "色温" in ev["no_color_temp_model"]
