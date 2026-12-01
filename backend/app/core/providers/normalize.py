"""把白光/模拟记录规范成内部字段，并拼接标准与配粉特征。"""

from __future__ import annotations

import json
import math
from typing import Any

from app.constants import PROCESS_TYPE_LABEL, TEST_TYPE_LABEL


def _as_dict(info: Any) -> dict[str, Any]:
    if info is None or info == "":
        return {}
    if isinstance(info, dict):
        return info
    if isinstance(info, str):
        try:
            parsed = json.loads(info)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def first_present(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
        # camelCase / snake_case already listed by caller
    return default


def parse_force_values(value: Any) -> list[float]:
    """解析单值或逗号/分号分隔的多次测量值。不编造数字。"""
    if value is None or value == "":
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        number = to_float(value)
        return [number] if number is not None else []
    if isinstance(value, list):
        out: list[float] = []
        for item in value:
            out.extend(parse_force_values(item))
        return out
    text = str(value).strip()
    if not text:
        return []
    if any(sep in text for sep in (",", ";", "，", "、")):
        parts = [p.strip() for p in text.replace(";", ",").replace("，", ",").replace("、", ",").split(",") if p.strip()]
        out = []
        for part in parts:
            number = to_float(part)
            if number is not None:
                out.append(number)
        return out
    number = to_float(text)
    return [number] if number is not None else []


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def normalize_wo_no(wo_no: str | None) -> str | None:
    if not wo_no:
        return None
    text = str(wo_no).strip()
    if text.endswith("-01"):
        return text[:-3]
    return text


def extract_info_fields(info: Any) -> dict[str, Any]:
    data = _as_dict(info)
    mapping = {
        "batch_no": ("批单号", "batchNo", "batch_no", "lotNo", "lot_no"),
        "product_spec": ("产品规格", "productSpec", "product_spec"),
        "wire_spec": ("线材规格", "wireSpec", "wire_spec"),
        "info_machine": ("生产机台", "machineName", "machine"),
        "test_standard": ("测试标准", "testStandard", "standard"),
        "welding_wire_mode": ("焊线方式", "weldingWireMode", "welding_wire_mode"),
        "material_type": ("线材材质", "materialType", "material_type"),
        "wire_diameter": ("线径", "wireDiameter", "wire_diameter"),
        "chip_area": ("芯片面积", "chipArea", "chip_area"),
    }
    out: dict[str, Any] = {"info_raw": data}
    for target, keys in mapping.items():
        out[target] = first_present(data, *keys)
    if out.get("wire_diameter") is not None:
        out["wire_diameter"] = to_float(out["wire_diameter"])
    if out.get("chip_area") is not None:
        out["chip_area"] = to_float(out["chip_area"])
    return out



_TEST_TYPE_BY_LABEL = {
    "1": 1,
    "2": 2,
    "3": 3,
    "管芯推力": 1,
    "diepush": 1,
    "die_push": 1,
    "die-push": 1,
    "金线拉力": 2,
    "wirepull": 2,
    "wire_pull": 2,
    "wire-pull": 2,
    "金球推力": 3,
    "ballpush": 3,
    "ball_push": 3,
    "ball-push": 3,
    "ballshear": 3,
    "ball_shear": 3,
}


def resolve_test_type(row: dict[str, Any], info: dict[str, Any] | None = None) -> int | None:
    """从已出现的字段解析 test_type。字段缺失时保持为空，不编造。"""
    info = info or {}
    info_raw = info.get("info_raw") if isinstance(info.get("info_raw"), dict) else info
    candidates = [
        first_present(row, "testType", "test_type", "TestType", "testItemType", "test_item_type", "pullPushTestType"),
        first_present(info_raw or {}, "testType", "test_type", "测试项目", "检测项目"),
        first_present(row, "checkItem", "check_item"),
        first_present(info_raw or {}, "checkItem", "check_item"),
    ]
    for raw in candidates:
        if raw is None or raw == "":
            continue
        if isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            try:
                number = int(raw)
            except (TypeError, ValueError):
                continue
            if number in TEST_TYPE_LABEL:
                return number
            continue
        text = str(raw).strip()
        if not text:
            continue
        if text.isdigit():
            number = int(text)
            if number in TEST_TYPE_LABEL:
                return number
            continue
        key = text.replace(" ", "").replace("　", "")
        lowered = key.lower()
        if key in _TEST_TYPE_BY_LABEL:
            return _TEST_TYPE_BY_LABEL[key]
        if lowered in _TEST_TYPE_BY_LABEL:
            return _TEST_TYPE_BY_LABEL[lowered]
        for label, code in list(_TEST_TYPE_BY_LABEL.items()):
            if not label.isdigit() and (label in key or label in lowered):
                # 仅当标签是完整项目名（含推力/拉力）时才匹配，避免把单独的「力」字当项目
                if any(token in label for token in ("推力", "拉力", "pull", "push", "shear", "die")):
                    return code
    return None


def normalize_pull_record(row: dict[str, Any], standards: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    info = extract_info_fields(first_present(row, "info", "Info"))
    record_id = first_present(row, "id", "pullPushForceId", "pull_push_force_id")
    process_type = first_present(row, "type", "processType", "process_type")
    try:
        process_type = int(process_type) if process_type is not None else None
    except (TypeError, ValueError):
        process_type = None
    test_type = resolve_test_type(row, info)

    force_values = parse_force_values(first_present(row, "force", "Force"))
    force = to_float(first_present(row, "force", "Force"))
    if force is None and force_values:
        force = round(sum(force_values) / len(force_values), 4)
    pass_force = to_float(first_present(row, "passForce", "pass_force"))
    wo_no = first_present(row, "woNo", "wo_no")
    barcode = first_present(row, "barcode", "barCode")
    part_model = first_present(row, "partModel", "part_model")
    machine_name = first_present(row, "machineName", "machine_name", "machine") or info.get("info_machine")
    line_name = first_present(row, "lineName", "line_name", "line")
    welding = first_present(row, "weldingWireMode", "welding_wire_mode") or info.get("welding_wire_mode")
    material = first_present(row, "materialType", "material_type") or info.get("material_type")
    wire_diameter = to_float(first_present(row, "wireDiameter", "wire_diameter")) or info.get("wire_diameter")
    chip_area = to_float(first_present(row, "chipArea", "chip_area")) or info.get("chip_area")
    batch_no = first_present(row, "batchNo", "batch_no") or info.get("batch_no")

    matched = match_standard(
        standards or [],
        part_model=part_model,
        welding_wire_mode=welding,
        material_type=material,
        wire_diameter=wire_diameter,
        test_type=test_type,
        chip_area=chip_area,
    )
    min_ok = to_float(first_present(row, "minOkValue", "min_ok_value"))
    max_ok = to_float(first_present(row, "maxOkValue", "max_ok_value"))
    safe_point = to_float(first_present(row, "safePoint", "safe_point"))
    if min_ok is None and pass_force is not None:
        # 行内未提供 minOkValue 时，采用记录自带的合格力值作为规格下限，不另编造
        min_ok = pass_force
    if matched:
        min_ok = min_ok if min_ok is not None else to_float(matched.get("min_ok_value"))
        max_ok = max_ok if max_ok is not None else to_float(matched.get("max_ok_value"))
        safe_point = safe_point if safe_point is not None else to_float(matched.get("safe_point"))
        welding = welding or matched.get("welding_wire_mode")
        material = material or matched.get("material_type")
        wire_diameter = wire_diameter if wire_diameter is not None else to_float(matched.get("wire_diameter"))
        chip_area = chip_area if chip_area is not None else to_float(matched.get("chip_area"))

    return {
        "id": record_id,
        "scenario": "pull_force",
        "object_id": str(record_id) if record_id is not None else f"{barcode}:{first_present(row, 'checkItem', 'check_item')}:{first_present(row, 'checkTime', 'check_time')}",
        "process_type": process_type,
        "process_type_label": PROCESS_TYPE_LABEL.get(process_type or -1, "未标注"),
        "test_type": test_type,
        "test_type_label": TEST_TYPE_LABEL.get(test_type or -1, "未知项目"),
        "wo_no": wo_no,
        "wo_no_key": normalize_wo_no(wo_no),
        "part_no": first_present(row, "partNo", "part_no"),
        "part_model": part_model,
        "barcode": barcode,
        "check_item": first_present(row, "checkItem", "check_item"),
        "check_method": first_present(row, "checkMethod", "check_method"),
        "check_time": first_present(row, "checkTime", "check_time"),
        "pass_force": pass_force,
        "force": force,
        "force_values": force_values,
        "result": first_present(row, "result", "Result"),
        "produce_desc": first_present(row, "produceDesc", "produce_desc"),
        "oven_desc": first_present(row, "ovenDesc", "oven_desc"),
        "break_point": first_present(row, "breakPoint", "break_point"),
        "machine_name": machine_name,
        "line_name": line_name,
        "batch_no": batch_no,
        "product_spec": info.get("product_spec") or part_model,
        "wire_spec": info.get("wire_spec"),
        "test_standard": info.get("test_standard"),
        "welding_wire_mode": welding,
        "material_type": material,
        "wire_diameter": wire_diameter,
        "chip_area": chip_area,
        "min_ok_value": min_ok,
        "max_ok_value": max_ok,
        "safe_point": safe_point,
        "info": info.get("info_raw") or {},
    }


def match_standard(
    standards: list[dict[str, Any]],
    *,
    part_model: Any,
    welding_wire_mode: Any,
    material_type: Any,
    wire_diameter: Any,
    test_type: Any,
    chip_area: Any,
) -> dict[str, Any] | None:
    if not standards:
        return None

    def score(std: dict[str, Any]) -> int:
        points = 0
        if part_model and std.get("part_model") == part_model:
            points += 4
        if welding_wire_mode and std.get("welding_wire_mode") == welding_wire_mode:
            points += 3
        if material_type and std.get("material_type") == material_type:
            points += 2
        if test_type is not None and std.get("test_type") == test_type:
            points += 3
        wd = to_float(std.get("wire_diameter"))
        if wire_diameter is not None and wd is not None and abs(wd - float(wire_diameter)) < 1e-6:
            points += 2
        ca = to_float(std.get("chip_area"))
        if chip_area is not None and ca is not None and abs(ca - float(chip_area)) < 1e-6:
            points += 1
        return points

    ranked = sorted(((score(s), i, s) for i, s in enumerate(standards)), reverse=True)
    if not ranked or ranked[0][0] <= 0:
        return None
    return ranked[0][2]


def normalize_standard(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": first_present(row, "id"),
        "welding_wire_mode": first_present(row, "weldingWireMode", "welding_wire_mode"),
        "material_type": first_present(row, "materialType", "material_type"),
        "wire_diameter": to_float(first_present(row, "wireDiameter", "wire_diameter")),
        "chip_area": to_float(first_present(row, "chipArea", "chip_area", "芯片面积")),
        "test_type": first_present(row, "testType", "test_type"),
        "part_model": first_present(row, "partModel", "part_model"),
        "min_ok_value": to_float(first_present(row, "minOkValue", "min_ok_value")),
        "max_ok_value": to_float(first_present(row, "maxOkValue", "max_ok_value")),
        "safe_point": to_float(first_present(row, "safePoint", "safe_point")),
    }


def powder_feature_dict(details: list[dict[str, Any]], order_no: str | None = None) -> dict[str, Any]:
    if not details:
        return {
            "has_powder": 0,
            "powder_item_count": 0,
            "powder_abs_dev_sum": None,
            "powder_max_rel_dev": None,
            "powder_order_no": order_no,
        }
    abs_sum = 0.0
    max_rel = 0.0
    count = 0
    for item in details:
        target = to_float(item.get("target_weight", item.get("targetWeight")))
        actual = to_float(item.get("actual_weight", item.get("actualWeight")))
        if target is None or actual is None:
            continue
        count += 1
        abs_sum += abs(actual - target)
        if abs(target) > 1e-9:
            max_rel = max(max_rel, abs(actual - target) / abs(target))
    return {
        "has_powder": 1,
        "powder_item_count": count or len(details),
        "powder_abs_dev_sum": abs_sum if count else None,
        "powder_max_rel_dev": max_rel if count else None,
        "powder_order_no": order_no,
    }
