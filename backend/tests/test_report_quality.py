from app.core.agent.analyze import decide_next_tool
from app.core.agent.report_quality import (
    collect_signals,
    evidence_sentence,
    executive_is_incomplete,
    fallback_executive,
    merge_signals,
    normalize_executive,
    quality_check,
)


def _sig(**kwargs):
    base = {"kind": "潜在风险", "level": "medium", "source": "measurement"}
    base.update(kwargs)
    return base


def test_merge_same_object_process_signals_keeps_evidence():
    signals = [
        _sig(risk_type="outlier", title="BS250G存在离群测量值", object="BS250G", count=271, min=89.754, max=250.464, phenomenon="271 个离群值"),
        _sig(risk_type="near_spec_limit", title="BS250G均值接近规格下限", object="BS250G", mean=50.841, lsl=30.0, margin=20.841),
        _sig(risk_type="near_spec_limit_share", title="BS250G较多测量值靠近规格下限", object="BS250G", share=0.152),
        _sig(risk_type="low_cpk", title="BS250G过程能力偏低", object="BS250G", cpk=0.374),
        _sig(risk_type="outlier", title="WP100g存在离群测量值", object="WP100g", count=37, min=3.934, max=17.056),
        _sig(risk_type="equipment_unavailable", title="BS250G设备差异暂无法判断", object="BS250G", kind="暂无法判断", level="low", phenomenon="BS250G缺少可用的设备字段，不能开展设备对比"),
    ]
    risks = merge_signals(signals, {"qty": 907, "yield_rate": 0.9989, "fail_qty": 1})
    bs = [r for r in risks if r.get("object") == "BS250G"]
    wp = [r for r in risks if r.get("object") == "WP100g"]
    assert len(bs) == 1
    assert len(wp) == 1
    assert len(bs[0]["signals"]) == 5
    assert any(s.get("risk_type")=="equipment_unavailable" for s in bs[0]["signals"])
    blob = (bs[0].get("evidence") or "") + evidence_sentence(bs[0].get("evidence_points") or [])
    assert "271" in blob
    assert "20.841" in blob or "20.84" in blob
    assert "15.2%" in blob or "0.152" in blob
    assert "0.374" in blob
    assert "99.89" not in blob  # 过程信号不得把总合格率复述成该项目证据
    assert "过程" in (bs[0]["title"] + bs[0]["phenomenon"]) or "规格" in (bs[0]["title"] + bs[0]["phenomenon"])


def test_fail_qty_becomes_occurred_anomaly_signal():
    state = {
        "results": {
            "get_yield_summary": {
                "data": {"qty": 914, "fail_qty": 1, "pass_qty": 913, "yield_rate": 0.9989, "target_yield": 0.92}
            }
        }
    }
    signals = collect_signals(state)
    occurred = [s for s in signals if s.get("kind") == "已发生异常"]
    assert occurred
    assert occurred[0]["risk_type"] == "fail_records"
    assert "1" in (occurred[0].get("evidence") or occurred[0]["title"])


def test_quality_check_catches_template_vague_recs_and_number_mismatch():
    risks = merge_signals(
        [_sig(risk_type="outlier", title="BS250G存在离群测量值", object="BS250G", count=10, min=1, max=2)],
        {"qty": 100},
    )
    checked = quality_check(
        executive=[
            "当前样本共检验 80 条，检验合格率 90.00%。",
            "在当前样本中未列出已发生的质量异常，但不排除未覆盖时段仍有问题。识别到潜在质量风险：BS250G存在离群测量值 建议优先关注：BS250G存在离群测量值。",
        ],
        metrics={"inspected_qty": 100, "inspection_pass_rate": 0.9989, "fail_qty": 1},
        risks=risks,
        recommendations=["请质量工程师结合规格、设备与现场记录核实"],
        limitations=["部分数据不能推广到整个窗口。", "部分数据不能推广到整个窗口。"],
    )
    assert any("不一致" in i or "模板拼接" in i or "过于空泛" in i or "重复" in i for i in checked["issues"])
    assert "100" in " ".join(checked["executive"])
    assert "99.89%" in " ".join(checked["executive"])
    assert isinstance(checked["recommendations"], dict)
    assert checked["recommendations"]["methods"]
    assert all("请自行调查" not in x for x in checked["recommendations"]["methods"])
    assert len(checked["limitations"]) == 1


def test_fallback_executive_is_not_title_list_template():
    risks = merge_signals(
        [
            _sig(risk_type="outlier", object="BS250G", title="BS250G存在离群测量值", count=271, min=1, max=2),
            _sig(risk_type="near_spec_limit", object="BS250G", title="BS250G均值接近规格下限", mean=50, lsl=30, margin=20),
        ],
        {"qty": 914, "yield_rate": 0.9989, "fail_qty": 1},
    )
    paras = fallback_executive({"qty": 914, "yield_rate": 0.9989, "fail_qty": 1, "target_yield": 0.92}, {"class": "partial"}, risks)
    text = "".join(paras)
    assert "识别到潜在质量风险：BS250G存在离群测量值；" not in text
    assert "914" in text and "99.89%" in text
    assert "1" in text
    assert "不是产线生产良率" in text or "不是" in text
    assert "高于质量目标" in text
    assert "目标差异" not in text
    assert "DEMO" not in text
    assert "规则命中" not in text
    assert "机器学习" not in text


def test_agent_continues_investigation_after_measurement_signals():
    state = {
        "scenario": "led",
        "task": "识别潜在质量风险",
        "start_time": "2026-11-24T00:00:00Z",
        "end_time": "2026-12-01T00:00:00Z",
        "filters": {},
        "calls": [
            {"tool": "get_yield_summary", "arguments": {}},
            {"tool": "evaluate_quality_rules", "arguments": {}},
            {"tool": "analyze_measurement_process", "arguments": {}},
        ],
        "results": {
            "get_yield_summary": {"data": {"qty": 914, "fail_qty": 1, "yield_rate": 0.9989}},
            "evaluate_quality_rules": {"data": {"hits": [], "categories": []}},
            "analyze_measurement_process": {
                "data": {
                    "findings": [
                        {"type": "outlier", "kind": "潜在风险", "title": "BS250G存在离群测量值", "label": "BS250G"},
                        {"type": "near_spec_limit", "kind": "潜在风险", "title": "BS250G均值接近规格下限", "label": "BS250G"},
                    ]
                }
            },
        },
    }
    name, _args, reason = decide_next_tool(state)
    assert name in {
        "get_yield_trend",
        "detect_trend_anomaly",
        "get_defect_distribution",
        "get_batch_trace",
        "group_quality_metrics",
        "compare_quality_metrics",
    }, (name, reason)
    assert name != None


def test_quality_check_rewrites_mechanical_title():
    risks = merge_signals(
        [
            _sig(risk_type="outlier", title="WP100g存在离群测量值", object="WP100g", count=38, min=3.934, max=17.056),
            _sig(risk_type="near_spec_limit", title="WP100g均值接近规格下限", object="WP100g", mean=9.7, lsl=6.0, margin=3.7),
            _sig(risk_type="low_cpk", title="WP100g过程能力偏低", object="WP100g", cpk=0.72),
        ]
    )
    risks[0]["title"] = "WP100g测量值逼近规格下限，且存在离群值，且过程能力偏低，且不同设备存在差异，且不同产品存在差异"
    checked = quality_check(
        executive=["当前窗口纳入 913 条检验记录，检验合格率 99.89%，不合格 1 条。"],
        metrics={"inspected_qty": 913, "inspection_pass_rate": 0.9989, "fail_qty": 1},
        risks=risks,
        recommendations=["抽取 WP100g 离群样本，核对设备与规格下限 6.0"],
        limitations=["当前为部分数据，结论不能推广到整个所选时间窗口。"],
    )
    assert any("机械" in i for i in checked["issues"])
    assert "且存在离群值，且过程能力偏低" not in risks[0]["title"]
    assert "过程裕量" in risks[0]["title"] or "WP100g" in risks[0]["title"]



def test_quality_check_rejects_jargon_gap_and_metric_dump():
    risks = merge_signals(
        [
            _sig(risk_type="outlier", object="BS250G", title="BS250G存在离群测量值", count=278, min=89.464, max=250.464),
            _sig(risk_type="near_spec_limit_share", object="BS250G", title="BS250G较多测量值靠近规格下限", share=0.1589),
            _sig(risk_type="low_cpk", object="BS250G", title="BS250G过程能力偏低", cpk=0.37),
            _sig(risk_type="outlier", object="WP100g", title="WP100g存在离群测量值", count=38, min=3.934, max=17.056),
            _sig(risk_type="low_cpk", object="WP100g", title="WP100g过程能力偏低", cpk=0.728),
            _sig(risk_type="outlier", object="BS5KG", title="BS5KG存在离群测量值", count=26, min=1933.62, max=2001.56),
            _sig(risk_type="low_cpk", object="BS5KG", title="BS5KG过程能力偏低", cpk=0.479),
        ]
    )
    bad = [
        "当前检验样本 912 条，不合格 1 条，检验合格率 99.89%，与给定质量目标 92.0% 的差异为 7.89 个百分点；不良类型分布显示该 1 条为“超规格”。这是已发生异常，应核实原始判定记录。该口径为拉力/推力检验合格率，不是产线生产良率；数据标记为部分数据，不能代表整个所选时间窗口。",
        "测量信号主要集中在 WP100g、BS250G、BS5KG，综合判断为过程裕量风险，不应拆成各规则命中的独立事故。BS250G 同时有 278 个离群值、15.89% 靠近规格下限占比和估算 Cpk 0.37；WP100g 有 38 个离群值、距下限裕量 3.748、估算 Cpk 0.728，并存在设备与产品分组均值差异；BS5KG 有 26 个离群值、距下限裕量 612.367、估算 Cpk 0.479，并存在产品分组差异，设备差异暂无法判断。上述均为统计/规则信号，不是机器学习预测，也不是已证实根因；未命中额外 DEMO 规则、未发现达到阈值的统计趋势异常，也不能据此表述为无风险。",
    ]
    checked = quality_check(
        executive=bad,
        metrics={"inspected_qty": 912, "inspection_pass_rate": 0.9989, "fail_qty": 1, "target_yield": 0.92},
        risks=risks,
        recommendations=["抽取 BS250G 近限样本，核对规格下限与设备记录"],
        limitations=["当前为部分数据，结论不能推广到整个所选时间窗口。"],
    )
    text = " ".join(checked["executive"])
    assert any("过程用语" in i or "误写成差异" in i or "逐项罗列" in i for i in checked["issues"])
    assert "rewrote_executive_as_brief" in checked["fixes"]
    assert "高于质量目标" in text
    assert "目标差异" not in text
    assert "差异为 7.89" not in text
    assert "DEMO" not in text
    assert "规则命中" not in text
    assert "机器学习" not in text
    assert "测量信号主要集中" not in text
    assert "不应拆成" not in text
    # 不得把三个对象的离群和 Cpk 全部写入摘要
    assert not ("278" in text and "38" in text and "26" in text)
    assert not (text.count("Cpk") >= 3)
    assert "BS250G" in text
    assert "912" in text and "99.89%" in text
    assert checked["passed"] is True
    # 标题不应再是括号清单
    for risk in risks:
        if risk.get("object") == "BS250G":
            assert "（" not in risk["title"] or risk["title"].count("、") < 2


def test_process_title_is_natural_chinese():
    from app.core.agent.report_quality import _process_title
    title = _process_title("BS250G", ["outlier", "near_spec_limit", "near_spec_limit_share", "low_cpk", "machine_name_difference"])
    assert "过程裕量" in title
    assert "（" not in title
    assert "离群、近下限" not in title



def test_normalize_executive_does_not_split_characters():
    assert normalize_executive("本窗口纳入 912 条检验记录，检验合格率 99.89%。") == ["本窗口纳入 912 条检验记录，检验合格率 99.89%。"]
    assert normalize_executive(["第一段。", "第二段。"]) == ["第一段。", "第二段。"]
    assert executive_is_incomplete(["窗。当前为部分数据，结论只适用于实际纳入的样本。", "口"], {"inspected_qty": 910})


def test_quality_check_rewrites_truncated_executive():
    risks = merge_signals(
        [
            _sig(risk_type="outlier", object="BS250G", title="BS250G存在离群测量值", count=278, min=1, max=2),
            _sig(risk_type="near_spec_limit_share", object="BS250G", share=0.1589),
            _sig(risk_type="low_cpk", object="BS250G", cpk=0.37),
        ]
    )
    checked = quality_check(
        executive=["窗。当前为部分数据，结论只适用于实际纳入的样本。", "口"],
        metrics={"inspected_qty": 910, "inspection_pass_rate": 0.9989, "fail_qty": 1, "target_yield": 0.92},
        risks=risks,
        recommendations=["核对 BS250G 近限样本与规格下限"],
        limitations=["当前为部分数据，结论不能推广到整个所选时间窗口。"],
    )
    text = " ".join(checked["executive"])
    assert any("不完整" in i for i in checked["issues"])
    assert "910" in text and "99.89%" in text
    assert "高于质量目标" in text
    assert "口" not in text or "窗口" in text
    assert checked["passed"] is True



def test_quality_check_unwraps_stringified_rec_dicts():
    risks = merge_signals([_sig(risk_type="low_cpk", object="BS250G", cpk=0.37, share=0.1567)])
    checked = quality_check(
        executive=["本窗口纳入 909 条拉力/推力检验记录，检验合格率 99.89%，高于质量目标 92.0%。其中有 1 条不合格，属于已发生异常，应先核对原始判定记录。该合格率是检验口径，不是产线生产良率。当前只覆盖部分数据，结论不能推广到整个所选时间窗口。", "过程上看，BS250G 的测量分布偏近规格，过程裕量偏紧，约 15.67% 的测量值靠近规格下限，估算 Cpk 为 0.37。这些是待核实的过程风险，根因还需对照现场记录确认。"],
        metrics={"inspected_qty": 909, "inspection_pass_rate": 0.9989, "fail_qty": 1, "target_yield": 0.92},
        risks=risks,
        recommendations={
            "priority": ["先看 BS250G"],
            "investigate_objects": ["BS250G"],
            "methods": [
                "{'priority': 1, 'investigate_objects': ['BS250G'], 'methods': ['先按 BS250G 的规格下限核对原始记录。'], 'missing_data': ['BS250G 近限样本的原始记录。']}"
            ],
            "missing_data": [],
        },
        limitations=["当前为部分数据，结论不能推广到整个所选时间窗口。"],
    )
    methods = checked["recommendations"]["methods"]
    assert methods
    assert all(not str(x).startswith("{") for x in methods)
    assert "先按 BS250G 的规格下限核对原始记录。" in methods
    assert "BS250G 近限样本的原始记录。" in checked["recommendations"]["missing_data"]
