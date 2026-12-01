"""组装单条拉力检测的对照证据：过站、配粉、胶材参数、标准、SPC。

这些不是第三条预测场景，也不构成色温/BIN 预测。
"""

from __future__ import annotations

from typing import Any

from app.constants import EVIDENCE_DISCLAIMER, NO_COLOR_TEMP_MODEL, STEP_LABEL
from app.core.providers.base import DataProvider
from app.timeutil import to_shanghai_iso


def collect_evidence(provider: DataProvider, record: dict[str, Any]) -> dict[str, Any]:
    barcode = record.get("barcode")
    wo_no = record.get("wo_no")
    test_type = record.get("test_type")

    tracking = provider.get_process_tracking(str(barcode) if barcode else "")
    steps = tracking.records if barcode else []
    for step in steps:
        step["start_time_shanghai"] = to_shanghai_iso(step.get("start_time"))
        step["end_time_shanghai"] = to_shanghai_iso(step.get("end_time"))

    adhesives = []
    for step in steps:
        if step.get("step_code") in {"PB", "PC"}:
            adhesives.append(
                {
                    "step_code": step.get("step_code"),
                    "step_name": step.get("step_name") or STEP_LABEL.get(step.get("step_code") or "", ""),
                    "material_code": step.get("material_code"),
                    "material_name": step.get("material_name"),
                    "material_lot": step.get("material_lot"),
                    "params": step.get("params") or {},
                    "machine_name": step.get("machine_name"),
                    "purpose": "对照与规则核查，不是色温预测特征产出",
                }
            )

    powder = provider.get_powder_details(wo_no)
    standard = {
        "welding_wire_mode": record.get("welding_wire_mode"),
        "material_type": record.get("material_type"),
        "wire_diameter": record.get("wire_diameter"),
        "chip_area": record.get("chip_area"),
        "test_type": record.get("test_type"),
        "test_type_label": record.get("test_type_label"),
        "part_model": record.get("part_model"),
        "min_ok_value": record.get("min_ok_value"),
        "max_ok_value": record.get("max_ok_value"),
        "safe_point": record.get("safe_point"),
        "pass_force": record.get("pass_force"),
        "note": "passForce 与标准上下限仅作对照，不得作为预测输入；passForce 未入模",
    }

    spc = provider.list_spc(barcode=barcode, wo_no=wo_no, test_type=test_type)
    spc_records = spc.records
    for item in spc_records:
        item["check_time_shanghai"] = to_shanghai_iso(item.get("check_time"))

    missing_steps = (tracking.extras or {}).get("missing_steps") or []
    gaps = list(tracking.gaps or []) + list(spc.gaps or [])
    if not powder.get("matched"):
        gaps.append(powder.get("message") or "配粉未对齐")

    return {
        "disclaimer": EVIDENCE_DISCLAIMER,
        "no_color_temp_model": NO_COLOR_TEMP_MODEL,
        "barcode": barcode,
        "wo_no": wo_no,
        "tracking": {
            "connected": tracking.connected,
            "message": tracking.message,
            "steps": steps,
            "missing_steps": missing_steps,
            "source": tracking.source,
            "source_label": tracking.source_label,
        },
        "adhesive": {
            "items": adhesives,
            "message": "来自固晶 PB、点胶 PC 过站的物料与参数" if adhesives else "未找到点胶/固晶胶物料与参数",
        },
        "powder": powder,
        "standard": standard,
        "spc": {
            "connected": spc.connected,
            "message": spc.message,
            "records": spc_records,
            "source": spc.source,
            "source_label": spc.source_label,
        },
        "gaps": gaps,
    }
