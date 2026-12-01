"""两个演示案例：异常模式不同，供验收 Agent 走不同调查路径。"""

from __future__ import annotations

from typing import Any

from scripts.seed_quality_cases import DEMO_NOW, LED_START, SMT_START
from app.timeutil import to_utc_z

DEMO_CASES: list[dict[str, Any]] = [
    {
        "id": "smt-equipment-concentration",
        "scenario": "smt",
        "name": "SMT 设备不良集中（演示）",
        "summary": "最近 24 小时模拟 SMT 检验中，单台设备不良明显偏高，不良类型集中。",
        "start_time": to_utc_z(SMT_START),
        "end_time": to_utc_z(DEMO_NOW),
        "filters": {},
        "expected_focus": ["equipment", "defect_concentration"],
        "must_call": [
            "get_yield_summary",
            "evaluate_quality_rules",
            "get_defect_distribution",
            "group_quality_metrics",
            "compare_quality_metrics",
        ],
        "distinctive_tools": ["get_defect_distribution", "compare_quality_metrics"],
        "data_source": "mock",
        "data_source_label": "模拟 MOM（SMT 无已核实真实接口，本案例为演示数据）",
        "task": "最近 24 小时 SMT 产线的焊接不良率是否存在异常？主要集中在哪些设备、产品和不良类型？后续生产需要关注什么风险？",
    },
    {
        "id": "led-material-yield-drop",
        "scenario": "led",
        "name": "LED 物料批次良率下降（演示）",
        "summary": "最近一周 LED 拉力/推力检验合格率下降，且同一物料批次在多台设备上表现偏差。",
        "start_time": to_utc_z(LED_START),
        "end_time": to_utc_z(DEMO_NOW),
        "filters": {},
        "expected_focus": ["yield_drop", "material_lot"],
        "must_call": [
            "get_yield_summary",
            "evaluate_quality_rules",
            "get_yield_trend",
            "detect_trend_anomaly",
            "get_batch_trace",
        ],
        "distinctive_tools": ["get_yield_trend", "detect_trend_anomaly", "get_batch_trace"],
        "data_source": "depends",
        "data_source_label": "LED 在真实 MOM 可用时用真实检验记录（附加演示批次仍在模拟库）；无真实连接时为模拟 MOM",
        "task": "最近一周 LED 封装有哪些工序或设备存在质量异常？是否存在持续下降或指标偏移风险？应优先排查什么？",
    },
]


def list_cases() -> list[dict[str, Any]]:
    return [dict(c) for c in DEMO_CASES]


def get_case(case_id: str | None) -> dict[str, Any] | None:
    if not case_id:
        return None
    for item in DEMO_CASES:
        if item["id"] == case_id:
            return dict(item)
    return None
