"""匹配 DEMO 规则。规则文件必须标明 DEMO，不得写成工厂正式工艺标准。"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings
from app.constants import DEMO_RULE_DISCLAIMER, SCENARIO_PULL_FORCE


def load_rulebook(scenario: str) -> dict[str, Any]:
    settings = get_settings()
    name = "rules_pull_force_demo.yaml"
    path = Path(settings.knowledge_dir) / name
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data["path"] = str(path)
    data.setdefault("disclaimer", DEMO_RULE_DISCLAIMER)
    return data


def match_rules(scenario: str, prediction: dict[str, Any]) -> dict[str, Any]:
    book = load_rulebook(scenario)
    hits = []
    for rule in book.get("rules", []):
        if _match(rule.get("when") or {}, prediction):
            hits.append(
                {
                    "id": rule.get("id"),
                    "name": rule.get("name"),
                    "message": rule.get("message"),
                    "recommendation": rule.get("recommendation"),
                    "demo": True,
                }
            )
    return {
        "disclaimer": book.get("disclaimer") or DEMO_RULE_DISCLAIMER,
        "hits": hits,
        "rule_count": len(book.get("rules") or []),
    }


def _match(when: dict[str, Any], pred: dict[str, Any]) -> bool:
    if not when:
        return False
    status = pred.get("predicted_status")
    side = pred.get("predicted_side")
    if "status" in when and when["status"] != status:
        return False
    if "side" in when and when["side"] != side:
        return False
    if "predicted_label" in when and when["predicted_label"] != pred.get("predicted_label"):
        return False
    if "has_powder" in when and int(pred.get("has_powder") or 0) != int(when["has_powder"]):
        return False
    if "powder_max_rel_dev_gt" in when:
        value = pred.get("powder_max_rel_dev")
        if value is None or float(value) <= float(when["powder_max_rel_dev_gt"]):
            return False
    if "volume_pct_lt" in when:
        value = pred.get("volume_pct")
        if value is None or float(value) >= float(when["volume_pct_lt"]):
            return False
    if "bridge_risk_gt" in when:
        value = pred.get("bridge_risk")
        if value is None or float(value) <= float(when["bridge_risk_gt"]):
            return False
    if "offset_r_gt" in when:
        x = pred.get("offset_x_um") or 0
        y = pred.get("offset_y_um") or 0
        try:
            radius = math.hypot(float(x), float(y))
        except (TypeError, ValueError):
            return False
        if radius <= float(when["offset_r_gt"]):
            return False
    if "shap_name_contains" in when:
        shap = pred.get("shap") or {}
        top = shap.get("top") or shap.get("features") or []
        top_n = int(when.get("shap_top_n") or 5)
        sign = when.get("shap_sign")
        key = when["shap_name_contains"]
        found = False
        for item in top[:top_n]:
            name = str(item.get("name") or "")
            shap_v = float(item.get("shap") or 0)
            if key not in name:
                continue
            if sign == "negative" and shap_v >= 0:
                continue
            if sign == "positive" and shap_v <= 0:
                continue
            found = True
            break
        if not found:
            return False
    if "powder_matched" in when and int(pred.get("powder_matched") or 0) != int(when["powder_matched"]):
        return False
    if "missing_pc" in when and int(pred.get("missing_pc") or 0) != int(when["missing_pc"]):
        return False
    if "spc_result" in when and str(pred.get("spc_result") or "") != str(when["spc_result"]):
        return False
    if "spc_outside" in when and when["spc_outside"]:
        value, lcl, ucl = pred.get("spc_value"), pred.get("spc_lcl"), pred.get("spc_ucl")
        if value is None or lcl is None or ucl is None:
            return False
        if not (float(value) < float(lcl) or float(value) > float(ucl)):
            return False
    return True


def load_quality_rulebook() -> dict[str, Any]:
    settings = get_settings()
    path = Path(settings.knowledge_dir) / "rules_quality_demo.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data["path"] = str(path)
    data.setdefault("disclaimer", DEMO_RULE_DISCLAIMER)
    return data


def evaluate_quality_rules(scenario: str, context: dict[str, Any]) -> dict[str, Any]:
    """执行质量分析 DEMO 规则。计算结果必须来自 context 中的程序统计。"""
    from app.constants import normalize_scenario

    scenario = normalize_scenario(scenario)
    book = load_quality_rulebook()
    summary = context.get("summary") or {}
    qty = int(summary.get("qty") or 0)
    hits: list[dict[str, Any]] = []
    for rule in book.get("rules") or []:
        allowed = rule.get("scenario") or []
        if allowed and scenario not in allowed and "all" not in allowed:
            continue
        if qty < int(rule.get("min_samples") or 0) and not (rule.get("when") or {}).get("always_if_hits_exist"):
            continue
        if _match_quality(rule.get("when") or {}, context, hits):
            hits.append(
                {
                    "id": rule.get("id"),
                    "name": rule.get("name"),
                    "message": rule.get("message"),
                    "recommendation": rule.get("recommendation"),
                    "category": rule.get("category"),
                    "risk_type": rule.get("risk_type"),
                    "level": rule.get("level") or "medium",
                    "kind": rule.get("kind") or "潜在风险",
                    "investigate": list(rule.get("investigate") or []),
                    "demo": True,
                }
            )
    return {
        "disclaimer": book.get("disclaimer") or DEMO_RULE_DISCLAIMER,
        "hits": hits,
        "rule_count": len(book.get("rules") or []),
        "message": f"已执行 DEMO 规则，命中 {len(hits)} 条" if hits else "未命中额外 DEMO 规则",
        "categories": sorted({h["category"] for h in hits if h.get("category")}),
    }


def _match_quality(when: dict[str, Any], context: dict[str, Any], current_hits: list[dict[str, Any]]) -> bool:
    if not when:
        return False
    summary = context.get("summary") or {}
    trend = context.get("trend") or {}
    if when.get("yield_below_target"):
        rate = summary.get("yield_rate")
        target = summary.get("target_yield")
        if rate is None or target is None or float(rate) >= float(target):
            return False
    if "consecutive_drops_gte" in when:
        if int(trend.get("consecutive_drops") or 0) < int(when["consecutive_drops_gte"]):
            return False
    if when.get("level_shift"):
        types = {a.get("type") for a in (trend.get("anomalies") or [])}
        if "level_shift" not in types and "yield_drop" not in types:
            # 仅在有 level_shift 时命中该规则
            if when is not None and "level_shift" in when:
                if "level_shift" not in types:
                    return False
    if when.get("level_shift") is True:
        types = {a.get("type") for a in (trend.get("anomalies") or [])}
        if "level_shift" not in types:
            return False
    eq = context.get("equipment") or {}
    if "equipment_delta_lte" in when:
        outlier = eq.get("outlier") or {}
        delta = eq.get("delta_to_peer")
        min_qty = int(when.get("equipment_min_qty") or 0)
        if outlier.get("qty") is None or int(outlier.get("qty") or 0) < min_qty:
            return False
        if delta is None or float(delta) > float(when["equipment_delta_lte"]):
            return False
    defects = context.get("defects") or []
    if "top_defect_share_gte" in when:
        if not defects:
            return False
        top = defects[0]
        fails = sum(int(d.get("qty") or 0) for d in defects)
        if fails < int(when.get("fail_qty_gte") or 0):
            return False
        if float(top.get("share") or 0) < float(when["top_defect_share_gte"]):
            return False
    if "batch_machines_gte" in when:
        batches = context.get("batches") or []
        found = False
        for batch in batches:
            if batch.get("name") in (None, "", "未标注"):
                continue
            if int(batch.get("qty") or 0) < int(when.get("batch_min_qty") or 0):
                continue
            rate = batch.get("yield_rate")
            if rate is None or float(rate) > float(when.get("batch_yield_lte") or 1):
                continue
            if int(batch.get("machine_count") or 0) >= int(when["batch_machines_gte"]):
                found = True
                break
        if not found:
            return False
    if when.get("always_if_hits_exist"):
        # 仅在已有其他命中时作为补充提示，避免空窗也报警
        if not current_hits:
            return False
    return True
