"""LangGraph 诊断 Agent。可调用本机 OpenAI 兼容 LLM；失败时明确降级为规则 + SHAP 摘要。"""

from __future__ import annotations

import json
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import get_settings
from app.constants import DEMO_RULE_DISCLAIMER, EVIDENCE_DISCLAIMER, NO_COLOR_TEMP_MODEL, PULL_FORCE_DISCLAIMER, SCENARIO_PULL_FORCE
from app.core.agent.llm_client import LLMClientError, chat_completion
from app.core.knowledge.search import knowledge_query_from, search_knowledge
from app.core.rules.engine import match_rules
from app.timeutil import to_shanghai_iso

SYSTEM_PROMPT = """你是「质量 AI Demo」的诊断撰写助手，不是工厂工艺结论的签发人。

请根据用户消息里已经算好的预测、SHAP、DEMO 规则命中、对照证据和演示知识，用简洁中文写一段诊断说明。

必须遵守：
1. 不得编造、改写、四舍五入或补充任何力值、规格限、SHAP 值或其他数字；只能使用输入中已经给出的数字。
2. 不得把 DEMO 规则或演示 SOP/案例说成工厂正式工艺标准、正式 SOP，或已证实的根因。
3. 不要给出确定性根因，只做对照说明和风险提示。
4. 这不是调机系统；现场没有机台数采，不要建议修改超声、键合力、时间、线弧、程序号等设定值。
5. 过站、配粉、胶材、SPC 只是对照证据，不是另一套预测模型；本 Demo 也不做色温或 BIN 预测。
6. 用中文分段表述，不要用夸张语气，不要输出 Markdown 大标题。
"""


class AgentState(TypedDict, total=False):
    scenario: str
    prediction: dict[str, Any]
    evidence: dict[str, Any]
    rules: dict[str, Any]
    knowledge: list[dict[str, Any]]
    llm_used: bool
    degraded: bool
    degrade_reason: str
    llm_text: str
    diagnosis: str
    recommendations: list[str]


def node_rules(state: AgentState) -> AgentState:
    pred = dict(state["prediction"])
    evidence = state.get("evidence") or {}
    powder = evidence.get("powder") or {}
    if "matched" in powder:
        pred["powder_matched"] = 1 if powder.get("matched") else 0
        feats = powder.get("features") or {}
        pred.setdefault("has_powder", feats.get("has_powder") or 0)
        pred.setdefault("powder_max_rel_dev", feats.get("powder_max_rel_dev"))
    tracking = evidence.get("tracking") or {}
    missing = tracking.get("missing_steps") or []
    pred["missing_steps"] = missing
    pred["missing_pc"] = 1 if "PC" in missing else 0
    pred["missing_pb"] = 1 if "PB" in missing else 0
    adhesives = (evidence.get("adhesive") or {}).get("items") or []
    pred["has_adhesive"] = 1 if adhesives else 0
    spc_rows = (evidence.get("spc") or {}).get("records") or []
    if spc_rows:
        pred["spc_result"] = spc_rows[0].get("result")
        pred["spc_value"] = spc_rows[0].get("spc_value")
        pred["spc_lcl"] = spc_rows[0].get("lcl")
        pred["spc_ucl"] = spc_rows[0].get("ucl")
    state["prediction"] = pred
    state["rules"] = match_rules(state["scenario"], pred)
    return state


def node_retrieve_knowledge(state: AgentState) -> AgentState:
    query = knowledge_query_from(state["prediction"], state.get("evidence"), state.get("rules"))
    state["knowledge"] = search_knowledge(
        scenario=state["scenario"],
        query=query["query"],
        rules=query["rules"],
        keywords=query["keywords"],
    )
    return state


def _llm_context(state: AgentState) -> str:
    pred = state["prediction"]
    evidence = state.get("evidence") or {}
    rules = state.get("rules") or {}
    shap = pred.get("shap") or {}
    payload = {
        "scenario": state["scenario"],
        "prediction": {
            "barcode": pred.get("barcode"),
            "wo_no": pred.get("wo_no"),
            "test_type_label": pred.get("test_type_label") or pred.get("check_item"),
            "check_time_shanghai": to_shanghai_iso(pred.get("check_time")),
            "predicted_force": pred.get("predicted_force"),
            "predicted_status": pred.get("predicted_status"),
            "unit": "gf",
            "min_ok_value": pred.get("min_ok_value"),
            "max_ok_value": pred.get("max_ok_value"),
            "safe_point": pred.get("safe_point"),
            "pass_force": pred.get("pass_force"),
            "actual_force": pred.get("actual_force"),
            "granularity": "单条检测，不是整单或整批判定",
        },
        "shap_top": (shap.get("top") or [])[:8],
        "demo_rules": rules.get("hits") or [],
        "evidence": {
            "tracking_message": (evidence.get("tracking") or {}).get("message"),
            "steps": [
                {"step_code": s.get("step_code"), "step_name": s.get("step_name")}
                for s in (evidence.get("tracking") or {}).get("steps") or []
            ],
            "missing_steps": (evidence.get("tracking") or {}).get("missing_steps") or [],
            "powder_message": (evidence.get("powder") or {}).get("message"),
            "powder_matched": (evidence.get("powder") or {}).get("matched"),
            "adhesives": [
                {"step_name": a.get("step_name"), "material_name": a.get("material_name")}
                for a in (evidence.get("adhesive") or {}).get("items") or []
            ],
            "spc": [
                {
                    "spc_value": r.get("spc_value"),
                    "lcl": r.get("lcl"),
                    "ucl": r.get("ucl"),
                    "result": r.get("result"),
                }
                for r in ((evidence.get("spc") or {}).get("records") or [])[:3]
            ],
        },
        "demo_knowledge": [
            {
                "chunk_id": item.get("chunk_id"),
                "title": item.get("title"),
                "kind": item.get("kind"),
                "snippet": item.get("snippet"),
            }
            for item in (state.get("knowledge") or [])[:6]
        ],
        "disclaimers": [
            PULL_FORCE_DISCLAIMER,
            EVIDENCE_DISCLAIMER,
            NO_COLOR_TEMP_MODEL,
            rules.get("disclaimer") or DEMO_RULE_DISCLAIMER,
        ],
    }
    return (
        "以下 JSON 是已经计算好的上下文。请据此写诊断，不要发明数字，也不要把 DEMO 知识写成正式 SOP。\n"
        + json.dumps(payload, ensure_ascii=False, default=str)
    )


def node_llm(state: AgentState) -> AgentState:
    settings = get_settings()
    state["llm_text"] = ""
    if not settings.llm_api_key:
        state["llm_used"] = False
        state["degraded"] = True
        state["degrade_reason"] = "未配置 LLM_API_KEY，已降级为规则 + SHAP 诊断。"
        return state
    if not settings.llm_base_url or not settings.llm_model:
        state["llm_used"] = False
        state["degraded"] = True
        state["degrade_reason"] = "已配置密钥但缺少 LLM_BASE_URL 或 LLM_MODEL，已降级为规则 + SHAP 诊断。"
        return state
    try:
        text = chat_completion(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _llm_context(state)},
            ],
        )
    except LLMClientError as exc:
        state["llm_used"] = False
        state["degraded"] = True
        state["degrade_reason"] = f"本机 LLM 调用失败，已降级为规则 + SHAP 诊断：{exc}"
        return state
    except Exception as exc:  # noqa: BLE001 — 任何意外失败都必须诚实降级
        state["llm_used"] = False
        state["degraded"] = True
        state["degrade_reason"] = f"本机 LLM 调用失败，已降级为规则 + SHAP 诊断：{exc.__class__.__name__}"
        return state
    if not (text or "").strip():
        state["llm_used"] = False
        state["degraded"] = True
        state["degrade_reason"] = "本机 LLM 返回空内容，已降级为规则 + SHAP 诊断。"
        return state
    state["llm_used"] = True
    state["degraded"] = False
    state["degrade_reason"] = ""
    state["llm_text"] = text.strip()
    return state


def _append_shap_rules_knowledge(lines: list[str], recs: list[str], state: AgentState) -> None:
    pred = state["prediction"]
    rules = state.get("rules") or {"hits": [], "disclaimer": DEMO_RULE_DISCLAIMER}
    shap = pred.get("shap") or {}
    tops = shap.get("top") or []
    if tops:
        parts = []
        for item in tops[:5]:
            raw = item.get("raw")
            parts.append(
                f"{item.get('name')}={raw}（SHAP {item.get('shap'):+.3f}）"
                if isinstance(item.get("shap"), (int, float))
                else f"{item.get('name')}"
            )
        lines.append("主要 SHAP 贡献：" + "；".join(parts) + "。")

    hits = rules.get("hits") or []
    if hits:
        lines.append("触发的 DEMO 规则：" + "；".join(f"{h['id']} {h['name']}：{h['message']}" for h in hits))
        recs.extend(h.get("recommendation") for h in hits if h.get("recommendation"))
    else:
        lines.append("未触发额外 DEMO 规则，以上仅基于模型输出与 SHAP。")

    knowledge = state.get("knowledge") or []
    if knowledge:
        cites = []
        for item in knowledge:
            cites.append(f"{item.get('chunk_id')}（{item.get('title')}）：{item.get('snippet')}")
        lines.append("引用的 DEMO 知识（不是工厂正式 SOP）：" + " ".join(cites))
    else:
        lines.append("未检索到可引用的场景知识。")

    lines.append(rules.get("disclaimer") or DEMO_RULE_DISCLAIMER)


def node_compose(state: AgentState) -> AgentState:
    pred = state["prediction"]
    lines: list[str] = []
    recs: list[str] = []
    scenario = state["scenario"]
    llm_text = (state.get("llm_text") or "").strip()
    used_llm = bool(state.get("llm_used") and llm_text)

    if scenario == SCENARIO_PULL_FORCE:
        time_s = to_shanghai_iso(pred.get("check_time")) or "未知时间"
        lines.append(
            f"对象为单条检测：条码 {pred.get('barcode')}，项目 {pred.get('test_type_label') or pred.get('check_item')}，"
            f"检查时间 {time_s}（Asia/Shanghai）。这是单条检测预测，不是整单或整批判定。"
        )
        lines.append(
            f"预测力值 {pred.get('predicted_force')} gf，状态「{pred.get('predicted_status')}」。"
            f"规格下限 {pred.get('min_ok_value')}、上限 {pred.get('max_ok_value')}、安全点 {pred.get('safe_point')}；"
            f"passForce={pred.get('pass_force')} 仅作对照，未作为模型输入。"
        )
        if pred.get("actual_force") is not None:
            lines.append(f"已测实际力值 {pred.get('actual_force')} gf（若在预测之后取得，仅用于对照，不代表泄漏到输入）。")
        if used_llm:
            lines.append(llm_text)
            lines.append(PULL_FORCE_DISCLAIMER)
            lines.append(EVIDENCE_DISCLAIMER)
            lines.append(NO_COLOR_TEMP_MODEL)
        else:
            lines.append(PULL_FORCE_DISCLAIMER)
            evidence = state.get("evidence") or {}
            tracking = evidence.get("tracking") or {}
            steps = tracking.get("steps") or []
            if steps:
                names = " → ".join(f"{s.get('step_code')} {s.get('step_name')}" for s in steps)
                lines.append(f"全流程过站：{names}。")
            missing = tracking.get("missing_steps") or []
            if missing:
                lines.append("过站缺失步骤：" + "、".join(missing) + "。")
            powder = evidence.get("powder") or {}
            lines.append(powder.get("message") or "配粉对齐情况未知。")
            adhesives = (evidence.get("adhesive") or {}).get("items") or []
            if adhesives:
                bits = [f"{a.get('step_name')} {a.get('material_name')}" for a in adhesives]
                lines.append("胶材对照：" + "；".join(bits) + "。仅作对照，不是色温预测。")
            spc_rows = (evidence.get("spc") or {}).get("records") or []
            if spc_rows:
                s0 = spc_rows[0]
                lines.append(
                    f"SPC 单值对照：{s0.get('spc_value')}（LCL {s0.get('lcl')} / UCL {s0.get('ucl')}，结果 {s0.get('result')}），不是机台设定参数。"
                )
            lines.append(EVIDENCE_DISCLAIMER)
            lines.append(NO_COLOR_TEMP_MODEL)
    else:
        if used_llm:
            lines.append(llm_text)
        else:
            lines.append("本 Demo 只支持焊线/固晶拉力推力场景。")

    _append_shap_rules_knowledge(lines, recs, state)
    if state.get("degraded"):
        lines.append(state.get("degrade_reason") or "Agent 已降级。")

    state["diagnosis"] = "\n".join(lines)
    state["recommendations"] = [r for r in recs if r]
    return state


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("rules", node_rules)
    graph.add_node("retrieve_knowledge", node_retrieve_knowledge)
    graph.add_node("llm", node_llm)
    graph.add_node("compose", node_compose)
    graph.add_edge(START, "rules")
    graph.add_edge("rules", "retrieve_knowledge")
    graph.add_edge("retrieve_knowledge", "llm")
    graph.add_edge("llm", "compose")
    graph.add_edge("compose", END)
    return graph.compile()


_GRAPH = None


def run_agent(scenario: str, prediction: dict[str, Any], evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    state: AgentState = {"scenario": scenario, "prediction": prediction, "evidence": evidence or {}}
    result = _GRAPH.invoke(state)
    return {
        "scenario": scenario,
        "diagnosis": result.get("diagnosis"),
        "recommendations": result.get("recommendations") or [],
        "rules": result.get("rules"),
        "llm_used": bool(result.get("llm_used")),
        "degraded": bool(result.get("degraded")),
        "degrade_reason": result.get("degrade_reason"),
        "prediction_id": prediction.get("prediction_id"),
        "evidence": result.get("evidence") or evidence or {},
        "knowledge": result.get("knowledge") or [],
    }
