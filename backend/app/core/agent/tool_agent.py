"""真正的 LLM Tool-Calling Agent 循环（基于 OpenAI 原生 tools + 现有质量工具）。"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from app.config import get_settings
from app.constants import COPILOT_DISCLAIMER, DEMO_RULE_DISCLAIMER, normalize_scenario
from app.core.agent.llm_client import LLMClientError, chat_completion_turn, strip_leaked_tool_markup
from app.core.agent.memory import (
    format_active_risks_for_prompt,
    format_memories_for_prompt,
    load_conversation_memory,
    retrieve_long_term_memories,
    save_long_term_memory,
    search_historical_risks,
)
from app.core.agent.skills import (
    SkillValidationError,
    format_explicit_skill_for_prompt,
    format_skill_catalog_for_prompt,
    get_authorized_script_preview,
    load_skill_for_agent,
    run_authorized_skill_script,
)
from app.core.agent.tool_schemas import (
    DATA_TOOLS,
    HITL_TOOLS,
    HITL_TOOL_NAMES,
    MEMORY_READ_TOOLS,
    MEMORY_TOOL_NAMES,
    MEMORY_WRITE_TOOLS,
    OPENAI_TOOLS,
    PLAN_HITL_TOOLS,
    PLAN_TOOLS,
    PLAN_TOOL_NAMES,
    SKILL_TOOLS,
    SKILL_TOOL_NAMES,
    build_tool_kwargs,
    compact_tool_result_for_llm,
    parse_tool_arguments,
)
from app.core.quality.loader import REAL_MAX_PAGES_PER_TYPE, provider_for, record_load_scope
from app.core.quality.tools import run_tool
from app.timeutil import to_shanghai_iso

MAX_AGENT_ROUNDS = 6
MAX_TOOL_CALLS = 12
AGENT_TIMEOUT_SEC = 110.0

TOOL_LABELS_ZH: dict[str, str] = {
    "get_yield_summary": "获取检验合格率概览",
    "get_yield_trend": "查看合格率时间趋势",
    "get_defect_distribution": "统计不良类型分布",
    "group_quality_metrics": "分组统计质量指标",
    "compare_quality_metrics": "横向/环比质量对比",
    "get_batch_trace": "追溯异常批次过站与配粉",
    "get_process_parameters": "查询机台工艺设定参数",
    "detect_trend_anomaly": "统计检测趋势异常",
    "evaluate_quality_rules": "执行质量预警规则",
    "search_quality_knowledge": "检索质量知识库",
    "analyze_measurement_process": "分析推拉力测量值过程",
    "ask_user_clarification": "向用户确认排查方向",
    "propose_scheduled_patrol": "提交自动巡检方案待审批",
    "run_skill_script": "审批执行技能脚本",
    "save_memory": "写入跨会话长期记忆",
    "search_historical_risks": "查询历史风险台账",
    "load_skill": "加载分析技能 SOP",
    "predict_quality_ml": "运行真实 MOM 机器学习预测与漂移预警",
    "predict_powder_ml": "运行配粉比例异常预警与参考配方推荐",
    "update_plan": "更新排查进度清单",
    "propose_analysis_plan": "提交排查计划待审批",
}

ML_TOOL_NAMES = frozenset({"predict_quality_ml", "predict_powder_ml"})
ML_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "predict_quality_ml",
            "description": (
                "调用基于真实 MOM 历史数据训练的过程预测与漂移预警模型（WP100g / BS250G / BS5KG），"
                "返回机台下一卡预期力值、保守下界、风险评分、过程漂移趋势与预计触限天数，并附带现场工程师近期核查反馈。"
                "支持按 equip_id 定点查询单台机台（如「G0202A456 这台机怎么样」），或留空获取全厂高风险排行。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "check_item": {
                        "type": "string",
                        "enum": ["WP100g", "BS250G", "BS5KG"],
                        "description": "可选：只看指定检验项；不填则返回全部三项。",
                    },
                    "equip_id": {
                        "type": "string",
                        "description": "可选：定点查询指定机台号（如 G0202A456，支持精确或子串匹配），查看该机台在各检验项下的预测与漂移状态。",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回的高风险机台条数，默认 8。",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "predict_powder_ml",
            "description": (
                "调用基于真实配粉看板数据训练的配粉 ML 引擎：检查工单实称用量相对官方配方的粉胶比、A/B 胶比、单项荧光粉偏差与跨工单物料漂移；"
                "若用户询问某型号的参考配方，也可传入 mode='recommend' 与 product_type 输出 ML 预测粉胶比及最相似历史配方。"
                "注意：因分光实测尚未采集，不做色温/落BIN 预测。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {
                        "type": "string",
                        "enum": ["forecast", "recommend"],
                        "description": "forecast=配粉异常预警与物料漂移（默认）；recommend=按产品型号推荐参考配方。",
                    },
                    "order_no": {
                        "type": "string",
                        "description": "可选：定点排查指定配粉工单号（如 5101-261111008）。",
                    },
                    "product_type": {
                        "type": "string",
                        "description": "可选：按产品型号筛选或推荐参考配方。",
                    },
                    "chip_spec": {
                        "type": "string",
                        "description": "可选（推荐模式）：芯片规格，如 F1530J-C-452-280。",
                    },
                    "holder_size": {
                        "type": "string",
                        "description": "可选（推荐模式）：支架规格，如 2835 PCT 方杯 0.65H。",
                    },
                    "glue_family": {
                        "type": "string",
                        "description": "可选（推荐模式）：胶水系列或完整胶号，如 GE11 或 GE11B-K。",
                    },
                    "plan_qty": {
                        "type": "number",
                        "description": "可选（推荐模式）：计划产量（颗）。",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回的高风险工单条数，默认 8。",
                    },
                },
            },
        },
    },
]

_GROUP_ZH = {
    "equipment": "按设备",
    "product": "按产品型号",
    "batch": "按批次",
    "process": "按工序",
    "line": "按产线",
}


def _tool_label(name: str) -> str:
    return TOOL_LABELS_ZH.get(name, name)


def _arg_summary(tool_name: str, raw_args: dict[str, Any]) -> str:
    parts: list[str] = []
    if tool_name == "group_quality_metrics" and raw_args.get("group_by"):
        parts.append(_GROUP_ZH.get(str(raw_args["group_by"]), str(raw_args["group_by"])))
    if tool_name == "compare_quality_metrics":
        if raw_args.get("dimension"):
            parts.append(_GROUP_ZH.get(str(raw_args["dimension"]), str(raw_args["dimension"])))
        if raw_args.get("compare") == "previous_window":
            parts.append("对比上一窗口")
        elif raw_args.get("compare") == "peers":
            parts.append("同类横向对比")
    if tool_name in {"get_yield_trend", "detect_trend_anomaly"} and raw_args.get("grain"):
        parts.append("按小时" if raw_args["grain"] == "hour" else "按天")
    if tool_name == "search_quality_knowledge" and raw_args.get("query"):
        q = str(raw_args["query"]).strip()
        parts.append(f"检索：{q[:24]}{'…' if len(q) > 24 else ''}")
    if raw_args.get("batch"):
        parts.append(f"批次 {raw_args['batch']}")
    if raw_args.get("machine"):
        parts.append(f"设备 {raw_args['machine']}")
    if raw_args.get("product"):
        parts.append(f"型号 {raw_args['product']}")
    return " · ".join(parts)

TOOL_AGENT_SYSTEM_PROMPT = """你是制造现场的「质量分析助手（Quality AI Copilot）」，服务于 LED 封装（金线拉力、管芯推力、金球推力、配粉与过站追溯）以及 SMT 演示场景。

你拥有一组只读的质量数据查询、统计过程分析与知识库检索工具。请根据用户消息自主决定是否以及如何调用工具：

1. **何时不调工具（直接聊天回复）**：
   - 用户只是在打招呼（「你好」「在吗」）、感谢（「谢谢」「明白」）、闲聊、询问你是谁/你能做什么，或仅基于前文对话内容做追问解释、概念科普（如解释 Cpk 定义）时，**不要调用 MOM 数据工具**，直接用自然、专业、简洁的中文回答。
2. **何时只查知识库（`search_quality_knowledge`）**：
   - 用户询问工艺排查思路、SOP 规定、历史案例、检验标准文档等内容且未要求查询当前 MOM 实时数据时，只调用 `search_quality_knowledge`，结合检索结果作答并注明来源（仅供参考，非正式工艺标准）。
3. **何时单步轻量查数**：
   - 用户只问一个简单数字或单点事实（如「近一周一共抽检了多少条？」「WB-01 合格率多少？」「有没有机台设定参数？」），只调用对应的 1 个工具拿到准确值后直接简短回答即可，无需跑全套巡检工具。
4. **何时做多步深入质量分析（按问题动态选工具，不套固定模板）**：
   - **严禁不管用户问什么都跑同一套全厂巡检流程！** 请严格按用户提问的聚焦对象按需选择工具：
     * **单台机台 / 单料号专项排查**（如用户问某具体机台 `G02022474`，或从「ML 预测预警」点击「AI 排查」）：
       - 优先调用 `predict_quality_ml(equip_id=...)` 获取该机台的下卡预测、保守下界、过程漂移与现场核查反馈；
       - 再按需调用 `group_quality_metrics`（横向对比同型号/同工序其他机台）、`get_batch_trace`（核查该对象相关批次）、`search_quality_knowledge`（检索对应工序的推拉力排查 SOP）与 `search_historical_risks`（查该机台历史风险）；
       - **不要先去拉全厂 `get_yield_summary` 播报全厂总抽检量与合格率，也不要展开无关检验项**。
     * **全厂 / 产线整体质量分析或定时巡检**：
       - 第 1 轮可并行调用 `get_yield_summary`、`evaluate_quality_rules`、`analyze_measurement_process`（并可结合 `predict_quality_ml` 看高风险漂移机台）；
       - 若发现不合格、规则命中或测量过程异常，再做第 2 轮顺藤摸瓜调查（`group_quality_metrics`、`get_defect_distribution`、`get_batch_trace` 或 `compare_quality_metrics`）。
     * **设备对比 / 批次追溯 / 风险预测 / 8D 复盘等专项问题**：只调用与本次主题直接相关的工具组合。
5. **严格的事实与口径红线**：
   - 严禁编造任何检验数量、合格率、力值、规格限、机台名、批次号或结论，所有数字必须来自工具返回值；
   - 检验合格率是抽检口径，不能写成「产线生产良率」；
   - 数据为空或覆盖不足时明确写「暂无法判断」，严禁说「无风险」或把部分样本推广到整个窗口；
   - 同检验项目包含不同产品规格时，绝不把不同规格型号的均值差当成异常，也绝不混规格谈总 Cpk；
   - 现场未做机台数采，不要建议调整机台超声/键合力/程序号等设定参数；
   - 正文中禁止出现系统内部术语（如 `GetFGYieldRate`、`fail_qty`、`coverage_class`、`yield_drop`、`DEMO`、函数名）。
6. **人工介入（Human-in-the-Loop）与记忆规则**：
   - 当用户要求**创建定时巡检任务**（如「帮我每天早上 8 点巡检 LED 推拉力」「把这个建个定时任务」）时，必须调用 `propose_scheduled_patrol` 展示完整巡检方案并等待用户点击批准，切勿口头假装已创建；
   - 仅当用户提问**明显缺少关键对象或有多种截然不同的排查方向**（如「查一下那台异常机台」「帮我深入查一下，你看着选方向」）时，可调用 `ask_user_clarification` 给出 2～4 个清晰选项请用户确认；对于明确的常规请求（如「你好」「分析近期生产质量」「看看金线推拉力」），不要多余打断用户；
   - **长期记忆（`save_memory`）**：仅在用户明确要求「记住以后……」「备注一下……」或给出明确可复用的偏好/产线前提（如“平时优先看 BS250G”“WB-03 本周停机维护”）时调用 `save_memory`，写入后在回复中告知用户已记住且可在左侧「长期记忆」随时修改或删除；临时停机/检修类背景务必设置合理 `ttl_days`；**严禁**把未经核实的推测当作长期记忆写入，也**严禁**把召回的历史记忆当作当前批次 MOM 实测事实；
   - **历史风险联动（`search_historical_risks`）**：当用户询问历史风险状态、某对象是否反复出现异常，或需要对比历史已发现/已关闭风险时，调用 `search_historical_risks`。
   - **实时排查进度清单（`update_plan`）**：当任务属于复杂多步排查（如 8D 异常报告、深度根因分析、跨维度对标、已加载多步分析技能或已获批的规划方案）时，先调用 `update_plan` 建立 3～6 步清单，并在关键节点更新状态（`in_progress` → `done` / `skipped`）；简单问候、概念科普或单步轻量查数**不要**调用 `update_plan`。
7. **输出风格与排版红线（一页纸干货原则，极致可读、拒绝废话与重复）**：
   - **篇幅控制**：报告正文严格控制在 **300～500 字**，短句直给，每个小节最多 **3 条要点**，每条不超过 **2 句话**；绝不写长篇流水账。
   - **首句给新定性**：严禁复述用户已给出的报警条件。第一节第一句直接给出**查证后的工程定性**（如「结论：属于单机过程退化，非同型号批量波动」），随后仅用 2～3 条最硬的对比数据支撑。
   - **表格精简红线**：表格只列**有实测数值的关键对比行**（最多 5 行），**严禁把“工具未提供 / —”的空行堆进表格**；其余无力值数据的机台如确需提及，一句带过即可。
   - **杜绝重复红线**：现场排查步骤**只写在末尾 `## 建议措施`（3～4 条，按优先级 P1→P3 排序）**，正文里不要再写一遍“排查步骤/排查优先级”小节，避免报告上下内容重复。
   - **禁绝内部黑话与免责碎碎念**：正文严禁出现 `P15`、`P50`、`spec_low`、`lsl=`、`EWMA z=`、`工具未提供`、`演示场景知识`、`两者样本口径不同`、`模型单边预警`、`抽检合格率不能等同于过程受控`、`需人工复核确认`、`（说明：本轮数据为部分抽样……）` 等算法/系统碎碎念（数据口径与免责统一在页面底部展示，正文只留干货）。
   - **结构**：
     * 第一行：`报告标题：<6~22字紧扣主题的正式中文标题>`
     * 正文：用 `##` 分 2～3 个紧凑小节（如单机排查：`## 核心定性`、`## 同型号实测对比`、`## 线材批次与历史记录`；全厂巡检：`## 整体态势`、`## 重点过程风险`）
     * **8D 异常报告初稿模式**：当用户要求生成「8D 报告 / 8D 初稿」时，篇幅可放宽至 550～850 字，严格按标准工业 8D 章节组织：`## D1 团队与问题描述`、`## D2 现象定量表征`（附同型号实测对比表）、`## D3 临时围堵措施（ICA）`（列出查到的具体工单/批次范围与加严抽检规则）、`## D4 潜在根因分析（待现场验证）`（结合知识库 SOP 列出待核实假设，未核实不得写成既定根因）、`## D5 纠正措施与验证计划`（含验收标准），并在末尾 `## 建议措施` 列出 3～4 条立即可执行的围堵与验证动作。
     * 末尾：`## 建议措施`（3～4 条 `- ` 开头的可执行现场动作，不夹带免责括注）。"""


def _load_recent_history(conversation_id: str | None, *, current_user_text: str, max_turns: int = 6) -> list[dict[str, str]]:
    """从独立会话库加载最近几轮精简上下文，让多轮追问真正具备记忆。"""
    if not conversation_id:
        return []
    try:
        from app.db import copilot as conv_store

        conv = conv_store.get_conversation(conversation_id)
    except Exception:
        return []
    if not conv:
        return []
    raw_msgs = conv.get("messages") or []
    # 排除当前正在执行的末尾 queued 助手消息及紧挨着它的当前用户消息（避免重复）
    trimmed = list(raw_msgs)
    while trimmed and trimmed[-1].get("role") == "assistant" and trimmed[-1].get("status") in {"queued", "running"}:
        trimmed.pop()
    if trimmed and trimmed[-1].get("role") == "user" and (trimmed[-1].get("text") or "").strip() == current_user_text.strip():
        trimmed.pop()

    history: list[dict[str, str]] = []
    for msg in trimmed[-(max_turns * 2) :]:
        role = msg.get("role")
        if role not in {"user", "assistant"}:
            continue
        if role == "user":
            text = (msg.get("text") or "").strip()
            if text:
                history.append({"role": "user", "content": text[:800]})
        else:
            res = msg.get("result") or {}
            if res.get("response_type") == "chat":
                text = (res.get("reply") or msg.get("text") or "").strip()
            else:
                summary_narrative = ((res.get("report") or {}).get("summary") or {}).get("narrative")
                text = (summary_narrative or res.get("diagnosis") or msg.get("text") or "").strip()
                risks = res.get("risks") or []
                if risks:
                    risk_titles = "；".join(
                        str(r.get("title") or r.get("object") or "") for r in risks[:4] if r.get("title") or r.get("object")
                    )
                    if risk_titles:
                        text = f"{text}\n（上轮识别的重点对象/风险：{risk_titles}）"
            if text:
                history.append({"role": "assistant", "content": text[:1200]})
    return history


def _context_user_prompt(
    *,
    scenario: str,
    task: str,
    start_time: str | None,
    end_time: str | None,
    filters: dict[str, Any] | None,
) -> str:
    scene_label = "SMT 演示（模拟数据）" if scenario == "smt" else "LED 封装"
    start_sh = to_shanghai_iso(start_time) if start_time else ""
    end_sh = to_shanghai_iso(end_time) if end_time else ""
    window = f"{start_sh} 至 {end_sh}" if start_sh and end_sh else "默认近期窗口"
    flt = {k: v for k, v in (filters or {}).items() if v not in (None, "", [])}
    meta = f"[当前界面上下文：场景={scene_label}；时间窗口={window}"
    if flt:
        meta += f"；筛选={json.dumps(flt, ensure_ascii=False)}"
    meta += "]"
    return f"{meta}\n\n用户消息：{task}"


def _strip_markdown_for_plain_report(text: str) -> str:
    clean = re.sub(r"^\s*#{1,6}\s+", "", text or "", flags=re.M)
    clean = re.sub(r"\*\*(.+?)\*\*", r"\1", clean)
    clean = re.sub(r"__(.+?)__", r"\1", clean)
    clean = re.sub(r"`([^`]+)`", r"\1", clean)
    return clean.strip()


def _clean_report_prose(text: str) -> str:
    """清理正文中偶发的算法/字段缩写与伪 XML 工具调用标签，保持质量工程中文可读性。"""
    out = strip_leaked_tool_markup(text or "")
    out = re.sub(r"\bspec_low\b", "规格下限", out, flags=re.I)
    out = re.sub(r"\blsl\s*=\s*", "规格下限 ", out, flags=re.I)
    out = re.sub(r"\bEWMA\s*z\s*=\s*", "过程均值偏移 ", out, flags=re.I)
    out = re.sub(r"（说明：本轮数据为部分抽样[^）]*）", "", out)
    return out.strip()


def _parse_report_markdown(text: str) -> dict[str, Any]:
    """保留大模型按问题动态组织的 Markdown 章节与表格，同时分离报告标题、核心摘要与建议措施。"""
    raw = (text or "").strip()
    if not raw:
        return {"title": None, "body_markdown": "", "sections": [], "executive": [], "recommendations": []}
    lines = raw.splitlines()
    title: str | None = None
    body_lines: list[str] = []
    rec_lines: list[str] = []
    in_recs = False
    for line in lines:
        s = line.strip()
        if not s:
            if not in_recs:
                body_lines.append("")
            continue
        m_title = re.match(r"^(?:\*\*|#{1,3}\s*)?报告标题(?:\*\*)?\s*[:：]\s*(.+)$", s)
        if m_title and title is None:
            candidate = _strip_markdown_for_plain_report(m_title.group(1))
            candidate = re.sub(r'^[「『"“\'《【\s]+|[」』"”\'》】。.!！?？\s]+$', "", candidate)
            if 2 <= len(candidate) <= 36:
                title = candidate
            continue
        # 兼容模型直接用一级标题 `# xxx` 当报告标题
        if title is None and not body_lines and re.match(r"^#\s+[^#]", s):
            candidate = _strip_markdown_for_plain_report(s[1:].strip())
            if 2 <= len(candidate) <= 36:
                title = candidate
            continue
        if re.match(r"^(?:\*\*|#{1,4}\s*)?(?:建议措施|排查建议|行动建议)(?:\*\*)?\s*[:：]?\s*$", s):
            in_recs = True
            continue
        m_inline_rec = re.match(r"^(?:\*\*)?(?:建议措施|排查建议)(?:\*\*)?\s*[:：]\s*(.+)$", s)
        if m_inline_rec:
            in_recs = True
            item = _strip_markdown_for_plain_report(m_inline_rec.group(1))
            if item:
                rec_lines.append(item)
            continue
        if in_recs:
            # 若建议措施后面还有新的二级标题或水平分隔线，退出建议收集
            if re.match(r"^#{1,3}\s+", s) or re.match(r"^[-*_]{3,}$", s):
                in_recs = False
                if re.match(r"^#{1,3}\s+", s):
                    body_lines.append(line)
                continue
            cleaned = re.sub(r"^(?:[-*•·]|\d+[.、)])\s*", "", s)
            cleaned = _strip_markdown_for_plain_report(cleaned)
            if cleaned and re.search(r"[\u4e00-\u9fffA-Za-z0-9]", cleaned):
                rec_lines.append(cleaned)
        else:
            body_lines.append(line)

    body_md = "\n".join(body_lines).strip()
    # 按二级/三级标题拆分为结构化动态章节
    sections: list[dict[str, str]] = []
    cur_heading = ""
    cur_buf: list[str] = []
    for ln in body_md.splitlines():
        m_h = re.match(r"^#{2,3}\s+(.+)$", ln.strip())
        if m_h:
            if cur_buf and "\n".join(cur_buf).strip():
                sections.append({"heading": cur_heading, "markdown": "\n".join(cur_buf).strip()})
            cur_heading = _strip_markdown_for_plain_report(m_h.group(1))
            cur_buf = []
        else:
            cur_buf.append(ln)
    if cur_buf and "\n".join(cur_buf).strip():
        sections.append({"heading": cur_heading, "markdown": "\n".join(cur_buf).strip()})

    plain = _strip_markdown_for_plain_report(body_md)
    paras = [p.strip() for p in re.split(r"\n{2,}", plain) if p.strip()]
    if len(paras) > 2:
        exec_paras = [paras[0], "\n".join(paras[1:3])]
    else:
        exec_paras = paras
    return {
        "title": title,
        "body_markdown": body_md,
        "sections": sections,
        "executive": exec_paras[:2],
        "recommendations": rec_lines[:6],
    }


def _parse_report_sections(text: str) -> tuple[str | None, list[str], list[str]]:
    """兼容旧接口：提取报告标题、精简摘要段落与建议措施列表。"""
    parsed = _parse_report_markdown(text)
    return parsed["title"], parsed["executive"], parsed["recommendations"]


_LIGHT_LOOKUP_TOOLS = frozenset(
    {
        "get_yield_summary",
        "group_quality_metrics",
        "get_defect_distribution",
        "get_process_parameters",
    }
)
_FULL_REPORT_KEYWORDS = (
    "分析",
    "报告",
    "风险",
    "趋势",
    "波动",
    "排查",
    "对比",
    "全面",
    "巡检",
    "推力",
    "拉力",
    "推拉力",
    "cpk",
    "裕量",
    "离群",
    "追溯",
)


def _is_light_single_lookup(task: str, data_tools_called: list[str], *, has_history: bool = False) -> bool:
    """区分单点轻量查数或局部追问与完整质量分析报告。"""
    lower = (task or "").strip().lower()
    # 同一会话已有上下文时，若追问仅调用局部追溯/分组/对比（未重新跑规则或测量全套），直接用轻量对话回复更自然
    if has_history and data_tools_called:
        heavy = {"evaluate_quality_rules", "analyze_measurement_process"}
        asks_new_report = any(k in lower for k in ("重新分析", "出报告", "生成报告", "全面分析", "整体报告"))
        if not asks_new_report and not (set(data_tools_called) & heavy) and len(data_tools_called) <= 2:
            return True
    if len(data_tools_called) != 1:
        return False
    tool = data_tools_called[0]
    if tool not in _LIGHT_LOOKUP_TOOLS:
        return False
    if any(kw in lower for kw in _FULL_REPORT_KEYWORDS):
        return False
    return True


def _formal_fallback_title(scenario: str, task: str) -> str:
    scene_prefix = "SMT" if scenario == "smt" else "LED"
    clean = (task or "").strip()
    if not clean:
        return f"{scene_prefix} 质量分析报告"
    if any(k in clean for k in ("分析", "报告", "巡检", "排查")) and 4 <= len(clean) <= 24:
        return clean
    m_eq = re.search(r"\b(G\d[A-Z0-9]{4,}|WB-\d+|EQ-\d+|DB-\d+)\b", clean, re.I)
    m_ci = re.search(r"\b(WP100g|BS250G|BS5KG)\b", clean, re.I)
    if "8d" in clean.lower():
        if m_eq:
            eq = m_eq.group(1).upper()
            ci = f"（{m_ci.group(1)}）" if m_ci else ""
            return f"{eq}{ci} 8D 异常报告初稿"
        return f"{scene_prefix} 8D 异常报告初稿"
    if m_eq:
        eq = m_eq.group(1).upper()
        ci = f"（{m_ci.group(1)}）" if m_ci else ""
        return f"{eq}{ci}专项排查报告"
    if "推拉" in clean or ("拉力" in clean and "推力" in clean):
        return f"{scene_prefix} 推拉力质量分析报告"
    if "拉力" in clean:
        return f"{scene_prefix} 拉力质量分析报告"
    if "推力" in clean:
        return f"{scene_prefix} 推力质量分析报告"
    if "设备" in clean or "机台" in clean:
        return f"{scene_prefix} 设备质量对比分析报告"
    if "批次" in clean or "物料" in clean:
        return f"{scene_prefix} 批次质量追溯分析报告"
    if "风险" in clean or "预警" in clean:
        return f"{scene_prefix} 质量风险排查报告"
    return f"{scene_prefix} 质量分析报告"


def _split_paragraphs(text: str) -> list[str]:
    clean = _strip_markdown_for_plain_report(text)
    if not clean:
        return []
    paras = [p.strip() for p in re.split(r"\n{2,}", clean) if p.strip()]
    if len(paras) <= 2:
        return paras
    return [paras[0], "\n".join(paras[1:])]


def _default_chat_suggestions(scenario: str) -> list[str]:
    if scenario == "smt":
        return ["分析近期 SMT 生产质量", "对比不同贴片设备的质量表现", "识别近期潜在质量风险"]
    return ["分析近期生产质量", "识别潜在质量风险", "对比不同设备质量表现", "分析拉力、推力质量趋势"]


def _is_greeting_like(text: str) -> bool:
    norm = re.sub(r"[\s,，.。!！?？~～]+", "", (text or "").strip().lower())
    return norm in {"你好", "您好", "你好呀", "你好啊", "hi", "hello", "hey", "在吗", "你是谁", "你能做什么", "怎么用", "帮助", "help"}


_COMPLEX_TASK_RE = re.compile(
    r"(8d|根因|深度排查|全面排查|全面分析|五步排查|联合排查|复盘|交接班|系统排查|多维|专项排查)",
    re.I,
)


def _is_complex_analysis_task(task: str, *, skill_name: str | None = None) -> bool:
    if skill_name:
        return True
    text = (task or "").strip()
    if not text or _is_greeting_like(text):
        return False
    return bool(_COMPLEX_TASK_RE.search(text))


_VALID_PLAN_STATUSES = frozenset({"pending", "in_progress", "done", "skipped"})


def _normalize_plan_steps(raw_steps: Any, *, default_status: str = "pending") -> list[dict[str, Any]]:
    if not isinstance(raw_steps, list):
        return []
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_steps[:8]):
        if isinstance(item, str):
            title = item.strip()[:80]
            if not title:
                continue
            out.append({"id": f"step_{idx + 1}", "title": title, "status": default_status})
            continue
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("label") or "").strip()[:80]
        if not title:
            continue
        st = str(item.get("status") or default_status).strip().lower()
        if st not in _VALID_PLAN_STATUSES:
            st = default_status
        step_obj: dict[str, Any] = {
            "id": str(item.get("id") or f"step_{idx + 1}").strip()[:32],
            "title": title,
            "status": st,
        }
        note = str(item.get("note") or item.get("rationale") or "").strip()[:120]
        if note:
            step_obj["note"] = note
        tool_hint = str(item.get("tool_hint") or "").strip()[:48]
        if tool_hint:
            step_obj["tool_hint"] = tool_hint
        out.append(step_obj)
    return out


def _finalize_plan(plan: dict[str, Any] | None, *, cancelled: bool = False, rejected: bool = False) -> dict[str, Any] | None:
    if not plan or not isinstance(plan.get("steps"), list):
        return plan
    if cancelled or rejected:
        return plan
    final_steps = []
    for st in plan["steps"]:
        row = dict(st)
        if row.get("status") == "in_progress":
            row["status"] = "done"
        final_steps.append(row)
    return {**plan, "steps": final_steps}


def run_tool_calling_agent(
    *,
    scenario: str,
    task: str,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    case_id: str | None = None,
    provider=None,
    progress_cb=None,
    event_cb=None,
    hitl_cb=None,
    cancel_event=None,
    allow_memory_write: bool = True,
    skill_name: str | None = None,
    plan_mode: bool = False,
    thread_id: str,
    conversation_id: str | None = None,
    user_context: dict[str, Any] | None = None,
    patrol_mode: bool = False,
) -> dict[str, Any]:
    """执行真正的 OpenAI Function Calling 多轮 Agent 循环。LLM 失败时抛出 LLMClientError 供上层降级。"""
    settings = get_settings()
    if not (settings.llm_api_key and settings.llm_base_url and settings.llm_model):
        raise LLMClientError("未配置 LLM 参数")

    norm_scenario = normalize_scenario(scenario)
    active_provider = provider if provider is not None else provider_for(case_id=case_id)
    started_at = time.monotonic()

    u_ctx = user_context or {}
    u_auth_enabled = bool(u_ctx.get("auth_enabled"))
    u_id = str(u_ctx.get("id") or "") or None
    u_name = str(u_ctx.get("username") or "") or None
    u_perms = set(u_ctx.get("permissions") or [])

    def _u_has_perm(perm: str) -> bool:
        return (not u_auth_enabled) or (perm in u_perms)

    rolling_summary, history = load_conversation_memory(conversation_id, current_user_text=task)
    recalled_memories = retrieve_long_term_memories(
        query=task,
        scenario=norm_scenario,
        limit=15,
        user_id=u_id if (u_auth_enabled and not patrol_mode) else None,
        team_only=patrol_mode,
    )
    system_blocks = [TOOL_AGENT_SYSTEM_PROMPT]
    mem_block = format_memories_for_prompt(recalled_memories)
    if mem_block:
        system_blocks.append(mem_block)
    risks_block = format_active_risks_for_prompt(norm_scenario, limit=12)
    if risks_block:
        system_blocks.append(risks_block)
    used_skills: list[dict[str, str]] = []
    if skill_name:
        explicit_meta, explicit_block = format_explicit_skill_for_prompt(skill_name)
        if explicit_meta and explicit_block:
            used_skills.append(explicit_meta)
            system_blocks.append(explicit_block)
    skill_catalog = format_skill_catalog_for_prompt(norm_scenario)
    if skill_catalog:
        system_blocks.append(skill_catalog)
    if rolling_summary:
        system_blocks.append(f"[本会话早期对话滚动摘要（自动压缩）]\n{rolling_summary}")
    if plan_mode:
        if callable(hitl_cb):
            system_blocks.append(
                "[规划模式（Plan Mode）指令]\n"
                "用户已主动开启「规划模式」。在调用任何 MOM 数据查询或 ML 预测工具之前：\n"
                "1. 第 1 轮必须先调用 `propose_analysis_plan`，提交 3～6 步结构化排查计划（含标题、目标、步骤与边界假设），等待质量工程师审阅批准。\n"
                "2. 若工程师批准（或补充了排除机台、限定型号/窗口等约束），严格按批准的计划和补充约束执行，并在推进各步时调用 `update_plan` 实时更新清单状态。\n"
                "3. 若工程师拒绝或取消计划，不要调用数据工具，简短礼貌地确认已取消即可。"
            )
        else:
            system_blocks.append(
                "[规划模式（Plan Mode）指令]\n"
                "用户已开启「规划模式」（当前为非交互同步调用）。请先调用 `update_plan` 列出 3～6 步结构化排查清单，再按步骤执行并同步更新状态。"
            )
    elif _is_complex_analysis_task(task, skill_name=skill_name):
        system_blocks.append(
            "[复杂任务实时清单提示]\n"
            "本次属于多步复杂排查/专项报告任务。建议先调用 `update_plan` 建立 3～6 步排查清单（第一步设为 `in_progress`，其余 `pending`），"
            "在并行或串行调用工具推进阶段时及时更新状态，帮助工程师直观了解执行进度。"
        )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "\n\n".join(system_blocks)},
        *history,
        {
            "role": "user",
            "content": _context_user_prompt(
                scenario=norm_scenario,
                task=task,
                start_time=start_time,
                end_time=end_time,
                filters=filters,
            ),
        },
    ]

    calls: list[dict[str, Any]] = []
    results_map: dict[str, Any] = {}
    categories: list[str] = []
    knowledge_items: list[dict[str, Any]] = []
    seen_signatures: set[str] = set()
    final_content = ""
    cancelled = False
    context_compacted = bool(rolling_summary)
    stop_reason = "模型已完成对话与工具调查"
    current_plan: dict[str, Any] | None = None
    plan_rejected = False

    def _emit_event(event_type: str, data: dict[str, Any]) -> None:
        if callable(event_cb):
            try:
                event_cb(event_type, data)
            except Exception:
                pass

    def _emit_plan_update() -> None:
        if not current_plan:
            return
        _emit_event("plan_update", dict(current_plan))

    def _emit_progress(current_tool: str, msg: str) -> None:
        if not callable(progress_cb):
            return
        try:
            progress_cb(
                {
                    "status": "running",
                    "steps": len(calls),
                    "current_tool": current_tool,
                    "message": msg,
                    "tool_names": [c.get("tool") for c in calls],
                    "plan": current_plan,
                    "calls": [
                        {
                            "step": c.get("step"),
                            "tool": c.get("tool"),
                            "label": c.get("label") or _tool_label(str(c.get("tool") or "")),
                            "arg_summary": c.get("arg_summary") or "",
                            "reason": c.get("reason"),
                            "message": c.get("message"),
                            "source_label": c.get("source_label"),
                            "sample_size": c.get("sample_size"),
                            "data_quality": c.get("data_quality"),
                            "duration_ms": c.get("duration_ms"),
                            "status": "done",
                        }
                        for c in calls
                    ],
                }
            )
        except Exception:
            pass

    def _execute_hitl(tool_name: str, raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> str:
        nonlocal current_plan, plan_rejected
        step_no = len(calls) + 1
        label = _tool_label(tool_name)
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": str(raw_args.get("title") or raw_args.get("name") or "等待人工确认")[:30],
                "arguments": raw_args,
                "round": round_no,
                "reason": reason,
            },
        )
        t0 = time.monotonic()
        if not callable(hitl_cb):
            msg = "当前为非交互模式，无法发起人工确认，请直接按默认范围继续或如实说明。"
            _emit_event("tool_end", {"step": step_no, "tool": tool_name, "label": label, "status": "unavailable", "message": msg, "duration_ms": 0})
            return json.dumps({"ok": False, "message": msg}, ensure_ascii=False)

        if tool_name == "propose_analysis_plan":
            plan_title = str(raw_args.get("title") or "质量排查执行计划").strip()[:60]
            plan_goal = str(raw_args.get("goal") or task).strip()[:200]
            raw_steps = _normalize_plan_steps(raw_args.get("steps"), default_status="pending")
            if not raw_steps:
                raw_steps = [
                    {"id": "step_1", "title": "获取窗口质量概况与规则信号", "status": "pending"},
                    {"id": "step_2", "title": "定位异常维度与对比分析", "status": "pending"},
                    {"id": "step_3", "title": "汇总证据并输出排查建议", "status": "pending"},
                ]
            raw_assumptions = [
                str(x).strip()[:120]
                for x in (raw_args.get("assumptions") or [])
                if str(x).strip()
            ][:5]
            plan_payload = {
                "action_type": "analysis_plan",
                "title": plan_title,
                "goal": plan_goal,
                "steps": raw_steps,
                "assumptions": raw_assumptions,
            }
            ans = hitl_cb(
                {
                    "kind": "plan_approval",
                    "title": f"请审阅排查计划：{plan_title}",
                    "question": plan_goal,
                    "context": "确认后将按此计划逐步执行并实时更新进度；你也可以在下方补充排除项或约束条件。",
                    "payload": plan_payload,
                    "options": [
                        {"id": "approve", "label": "按计划执行", "description": "立即按以上步骤开始排查"},
                        {"id": "reject", "label": "取消计划", "description": "暂不执行本次排查"},
                    ],
                    "allow_free_text": True,
                }
            )
            duration_ms = int((time.monotonic() - t0) * 1000)
            decision = str(ans.get("decision") or "").lower()
            selected = str(ans.get("selected_option") or "").lower()
            extra_txt = str(ans.get("text") or "").strip()
            approved = (
                not ans.get("cancelled")
                and not ans.get("timed_out")
                and (decision in {"approve", "reply"} or selected in {"approve", "按计划执行"})
                and decision != "reject"
            )
            if approved:
                exec_steps = [dict(s) for s in raw_steps]
                if exec_steps:
                    exec_steps[0]["status"] = "in_progress"
                current_plan = {
                    "title": plan_title,
                    "goal": plan_goal,
                    "mode": "plan_mode",
                    "approved": True,
                    "assumptions": raw_assumptions,
                    "user_constraints": extra_txt,
                    "steps": exec_steps,
                }
                _emit_plan_update()
                msg = (
                    f"工程师已批准排查计划（附加约束：{extra_txt}）"
                    if extra_txt
                    else f"工程师已批准「{plan_title}」（共 {len(exec_steps)} 步），开始执行"
                )
                outcome = {
                    "ok": True,
                    "approved": True,
                    "user_constraints": extra_txt,
                    "steps_count": len(exec_steps),
                    "message": msg,
                }
            else:
                plan_rejected = True
                current_plan = {
                    "title": plan_title,
                    "goal": plan_goal,
                    "mode": "plan_mode",
                    "approved": False,
                    "assumptions": raw_assumptions,
                    "user_constraints": extra_txt,
                    "steps": [{**s, "status": "skipped"} for s in raw_steps],
                }
                _emit_plan_update()
                msg = "工程师已取消该排查计划，未调用数据工具。"
                outcome = {"ok": True, "approved": False, "message": msg}
            calls.append(
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": plan_title[:28],
                    "arguments": plan_payload,
                    "reason": reason,
                    "source": "hitl",
                    "source_label": "计划审批",
                    "sample_size": None,
                    "data_quality": "ok",
                    "available": True,
                    "message": msg,
                    "gaps": [],
                    "duration_ms": duration_ms,
                    "result": outcome,
                }
            )
            _emit_event(
                "tool_end",
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": plan_title[:28],
                    "status": "done",
                    "message": msg,
                    "source_label": "计划审批",
                    "duration_ms": duration_ms,
                },
            )
            return json.dumps(outcome, ensure_ascii=False)

        if tool_name == "ask_user_clarification":
            raw_opts = raw_args.get("options") if isinstance(raw_args.get("options"), list) else []
            norm_opts = []
            for idx, opt in enumerate(raw_opts[:4]):
                if isinstance(opt, dict) and str(opt.get("label") or "").strip():
                    norm_opts.append(
                        {
                            "id": str(opt.get("id") or f"opt_{idx + 1}"),
                            "label": str(opt["label"]).strip(),
                            "description": str(opt.get("description") or "").strip(),
                        }
                    )
                elif isinstance(opt, str) and opt.strip():
                    norm_opts.append({"id": f"opt_{idx + 1}", "label": opt.strip(), "description": ""})
            ans = hitl_cb(
                {
                    "kind": "clarification",
                    "title": str(raw_args.get("title") or "请确认排查方向"),
                    "question": str(raw_args.get("question") or "请补充或选择你希望优先核查的方向："),
                    "context": str(raw_args.get("context") or ""),
                    "options": norm_opts,
                    "allow_free_text": bool(raw_args.get("allow_free_text", True)),
                }
            )
            duration_ms = int((time.monotonic() - t0) * 1000)
            if ans.get("cancelled"):
                summary_msg = "用户已取消"
            elif ans.get("timed_out"):
                summary_msg = "等待用户回复超时，将按默认范围继续"
            else:
                picked = ans.get("selected_option") or ""
                extra_txt = ans.get("text") or ""
                summary_msg = f"用户反馈：{' / '.join(x for x in (picked, extra_txt) if x) or '按默认继续'}"
            calls.append(
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": "人工澄清",
                    "arguments": raw_args,
                    "reason": reason,
                    "source": "hitl",
                    "source_label": "人工确认",
                    "sample_size": None,
                    "data_quality": "ok",
                    "available": True,
                    "message": summary_msg,
                    "gaps": [],
                    "duration_ms": duration_ms,
                    "result": ans,
                }
            )
            _emit_event(
                "tool_end",
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": "人工澄清",
                    "status": "done",
                    "message": summary_msg,
                    "source_label": "人工确认",
                    "duration_ms": duration_ms,
                },
            )
            return json.dumps({"ok": True, **ans}, ensure_ascii=False)

        if tool_name == "run_skill_script":
            if not _u_has_perm("skill:scripts_admin"):
                return json.dumps({"ok": False, "approved": False, "message": "当前账号角色无权执行技能脚本（需管理员权限）"}, ensure_ascii=False)
            s_skill = str(raw_args.get("skill_name") or "").strip().lower()
            s_script = str(raw_args.get("script_name") or "").strip()
            s_args = [str(x) for x in (raw_args.get("args") or [])] if isinstance(raw_args.get("args"), list) else []
            s_reason = str(raw_args.get("reason") or "技能步骤请求执行该脚本").strip()
            try:
                info = get_authorized_script_preview(s_skill, s_script)
            except SkillValidationError as exc:
                duration_ms = int((time.monotonic() - t0) * 1000)
                outcome = {"approved": False, "executed": False, "ok": False, "message": str(exc)}
                _emit_event(
                    "tool_end",
                    {
                        "step": step_no,
                        "tool": tool_name,
                        "label": label,
                        "arg_summary": s_script or s_skill,
                        "status": "unavailable",
                        "message": str(exc),
                        "source_label": "安全策略拦截",
                        "duration_ms": duration_ms,
                    },
                )
                return json.dumps(outcome, ensure_ascii=False)

            ans = hitl_cb(
                {
                    "kind": "approval",
                    "title": "请授权执行技能脚本",
                    "question": f"是否授权在脱敏环境中执行技能「{info['skill_title']}」附带的脚本 `{info['script_name']}`？",
                    "context": f"执行原因：{s_reason}\n命令行参数：{' '.join(s_args) if s_args else '（无）'}",
                    "payload": {
                        "action_type": "run_skill_script",
                        "skill_name": info["skill_name"],
                        "skill_title": info["skill_title"],
                        "script_name": info["script_name"],
                        "args": s_args,
                        "script_preview": info["preview"],
                    },
                    "options": [
                        {"id": "approve", "label": "授权并执行脚本", "description": "在脱敏环境（不含 MOM/LLM 密钥）下执行，限时 15 秒"},
                        {"id": "reject", "label": "拒绝执行", "description": "不运行该脚本"},
                    ],
                    "allow_free_text": False,
                }
            )
            duration_ms = int((time.monotonic() - t0) * 1000)
            decision = str(ans.get("decision") or "").lower()
            selected = str(ans.get("selected_option") or "").lower()
            approved = decision == "approve" or selected in {"approve", "授权并执行脚本"}
            if ans.get("cancelled") or ans.get("timed_out") or not approved:
                outcome = {"approved": False, "executed": False, "ok": False, "message": f"用户拒绝执行脚本 {info['script_name']}，系统未运行。"}
            else:
                exec_res = run_authorized_skill_script(info["skill_name"], info["script_name"], args=s_args)
                outcome = {"approved": True, "executed": True, **exec_res}

            calls.append(
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": f"{info['skill_name']}/{info['script_name']}",
                    "arguments": {"skill_name": info["skill_name"], "script_name": info["script_name"], "args": s_args},
                    "reason": reason,
                    "source": "hitl",
                    "source_label": "脚本授权审批",
                    "sample_size": None,
                    "data_quality": "ok" if outcome.get("ok") else "unavailable",
                    "available": bool(outcome.get("ok")),
                    "message": outcome.get("message") or "",
                    "gaps": [],
                    "duration_ms": duration_ms,
                    "result": outcome,
                }
            )
            _emit_event(
                "tool_end",
                {
                    "step": step_no,
                    "tool": tool_name,
                    "label": label,
                    "arg_summary": f"{info['skill_name']}/{info['script_name']}",
                    "status": "done" if outcome.get("ok") else "unavailable",
                    "message": outcome.get("message") or "",
                    "source_label": "脚本授权审批",
                    "duration_ms": duration_ms,
                },
            )
            return json.dumps(outcome, ensure_ascii=False)

        # propose_scheduled_patrol：高影响写操作，必须人工审批且校验权限
        if not _u_has_perm("schedule:write"):
            return json.dumps(
                {"approved": False, "created": False, "message": "当前账号角色无权创建定时巡检任务（需质量工程师及以上权限）"},
                ensure_ascii=False,
            )
        plan_scene = normalize_scenario(str(raw_args.get("scenario") or norm_scenario))
        if plan_scene not in {"led", "smt"}:
            plan_scene = norm_scenario
        freq = str(raw_args.get("frequency") or "daily").strip().lower()
        if freq not in {"daily", "weekly", "hourly"}:
            freq = "daily"
        run_time = str(raw_args.get("run_time") or "08:00").strip()
        interval_hours = int(raw_args.get("interval_hours") or 4) if freq == "hourly" else None
        raw_win = str(raw_args.get("window_spec") or ("24h" if freq != "weekly" else "7d")).strip().lower()
        window_spec = "7d" if raw_win in {"7d", "last_7d", "week"} else "24h"
        plan = {
            "name": str(raw_args.get("name") or f"{'SMT' if plan_scene == 'smt' else 'LED'} 自动质量巡检").strip()[:40],
            "scenario": plan_scene,
            "instruction": str(raw_args.get("instruction") or "分析当前窗口生产质量与潜在风险").strip()[:200],
            "frequency": freq,
            "run_time": run_time if freq in {"daily", "weekly"} else None,
            "interval_hours": interval_hours,
            "window_spec": window_spec,
        }
        freq_zh = {"daily": f"每天 {run_time}", "weekly": f"每周一 {run_time}", "hourly": f"每 {interval_hours} 小时"}.get(freq, freq)
        win_zh = "近 24 小时" if window_spec == "24h" else "近 7 天"
        ans = hitl_cb(
            {
                "kind": "approval",
                "title": "请审批自动巡检任务方案",
                "question": f"是否确认创建自动巡检任务「{plan['name']}」？",
                "context": f"场景：{'SMT 演示' if plan_scene == 'smt' else 'LED 封装'} ｜ 频率：{freq_zh} ｜ 数据窗口：{win_zh}\n巡检指令：{plan['instruction']}",
                "payload": plan,
                "options": [
                    {"id": "approve", "label": "确认创建巡检任务", "description": "写入定时任务并启用自动调度"},
                    {"id": "reject", "label": "暂不创建", "description": "取消本次创建，不做任何修改"},
                ],
                "allow_free_text": False,
            }
        )
        duration_ms = int((time.monotonic() - t0) * 1000)
        decision = str(ans.get("decision") or "").lower()
        selected = str(ans.get("selected_option") or "").lower()
        approved = decision == "approve" or selected in {"approve", "确认创建巡检任务"}
        if ans.get("cancelled") or ans.get("timed_out") or not approved:
            outcome = {"approved": False, "created": False, "message": "用户未批准创建该自动巡检任务，系统未做修改。"}
        else:
            try:
                from app.core.scheduler import sync_task_job
                from app.db import copilot as conv_store

                created = conv_store.create_scheduled_task(
                    {
                        "name": plan["name"],
                        "scenario": plan["scenario"],
                        "instruction": plan["instruction"],
                        "frequency": plan["frequency"],
                        "window_spec": plan["window_spec"],
                        "enabled": True,
                        "run_time": plan["run_time"],
                        "weekdays": ["mon"] if plan["frequency"] == "weekly" else None,
                        "interval_hours": plan["interval_hours"],
                        "notify_policy": "new_or_worsened",
                        "created_by": u_name if u_auth_enabled else None,
                    }
                )
                sync_task_job(created)
                outcome = {
                    "approved": True,
                    "created": True,
                    "task_id": created["id"],
                    "name": created["name"],
                    "message": f"已获人工批准并创建定时巡检任务「{created['name']}」，可在左侧「自动巡检」查看与管理。",
                }
            except Exception as exc:  # noqa: BLE001
                outcome = {"approved": True, "created": False, "message": f"创建巡检任务失败：{exc}"}

        calls.append(
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": plan["name"],
                "arguments": plan,
                "reason": reason,
                "source": "hitl",
                "source_label": "人工审批",
                "sample_size": None,
                "data_quality": "ok",
                "available": True,
                "message": outcome["message"],
                "gaps": [],
                "duration_ms": duration_ms,
                "result": outcome,
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": plan["name"],
                "status": "done",
                "message": outcome["message"],
                "source_label": "人工审批",
                "duration_ms": duration_ms,
            },
        )
        return json.dumps(outcome, ensure_ascii=False)

    def _execute_one(tool_name: str, raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> tuple[dict[str, Any], str]:
        step_no = len(calls) + 1
        label = _tool_label(tool_name)
        summary_arg = _arg_summary(tool_name, raw_args)
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": summary_arg,
                "arguments": raw_args,
                "round": round_no,
                "reason": reason,
            },
        )
        t0 = time.monotonic()
        kwargs = build_tool_kwargs(
            tool_name,
            raw_args,
            scenario=norm_scenario,
            start_time=start_time,
            end_time=end_time,
            base_filters=filters,
        )
        run_kwargs = {k: v for k, v in kwargs.items() if v is not None}
        if active_provider is not None:
            run_kwargs["provider"] = active_provider
        try:
            res = run_tool(tool_name, **run_kwargs)
        except Exception as exc:  # noqa: BLE001
            # 单工具异常隔离：不打崩整轮 Tool-Calling，结构化回传给模型继续决策
            from app.core.quality.types import ToolResult

            res = ToolResult(
                tool=tool_name,
                source="error",
                source_label="工具执行异常",
                filters=kwargs.get("filters") or {},
                time_range={},
                sample_size=0,
                data_quality="unavailable",
                gaps=[f"工具 {label} 执行异常（{exc.__class__.__name__}），该部分证据暂缺"],
                message=f"工具执行失败：{exc.__class__.__name__}",
                data={"error": exc.__class__.__name__},
                available=False,
            )
        duration_ms = int((time.monotonic() - t0) * 1000)
        payload = res.as_dict()
        record = {
            "step": step_no,
            "tool": tool_name,
            "label": label,
            "arg_summary": summary_arg,
            "arguments": {k: v for k, v in kwargs.items() if v not in (None, "")},
            "reason": reason,
            "source": res.source,
            "source_label": res.source_label,
            "sample_size": res.sample_size,
            "data_quality": res.data_quality,
            "available": res.available,
            "message": res.message,
            "gaps": res.gaps,
            "duration_ms": duration_ms,
            "result": payload,
        }
        calls.append(record)
        store_key = (
            f"group_quality_metrics:{kwargs.get('group_by') or ''}"
            if tool_name == "group_quality_metrics"
            else tool_name
        )
        results_map[store_key] = payload
        results_map[tool_name] = payload
        if tool_name == "evaluate_quality_rules":
            for cat in (res.data or {}).get("categories") or []:
                if cat not in categories:
                    categories.append(cat)
        if tool_name == "search_quality_knowledge":
            for item in (res.data or {}).get("knowledge") or []:
                knowledge_items.append(item)
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": summary_arg,
                "status": "done" if res.available else "unavailable",
                "message": res.message,
                "sample_size": res.sample_size,
                "source_label": res.source_label,
                "data_quality": res.data_quality,
                "duration_ms": duration_ms,
                "reason": reason,
            },
        )
        _emit_progress(tool_name, res.message or f"已完成 {label}")
        return payload, compact_tool_result_for_llm(res)

    def _execute_memory_tool(tool_name: str, raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> str:
        step_no = len(calls) + 1
        label = _tool_label(tool_name)
        t0 = time.monotonic()
        if tool_name == "save_memory":
            arg_summary = str(raw_args.get("content") or "")[:24]
        else:
            arg_summary = str(raw_args.get("query") or raw_args.get("status") or "活跃风险")[:24]
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "round": round_no,
                "reason": reason,
            },
        )
        try:
            if tool_name == "save_memory":
                req_cat = str(raw_args.get("category") or "preference")
                # 防污染与多用户隔离：开启登录时，个人偏好或无团队写权限用户只能写入个人私有记忆
                mem_scope = "team"
                if u_auth_enabled:
                    if req_cat == "preference" or not _u_has_perm("memory:team_write"):
                        mem_scope = "personal"
                saved = save_long_term_memory(
                    content=str(raw_args.get("content") or ""),
                    category=req_cat,
                    scenario=str(raw_args.get("scenario") or norm_scenario),
                    source="agent",
                    source_conversation_id=conversation_id,
                    ttl_days=raw_args.get("ttl_days"),
                    scope=mem_scope,
                    owner_user_id=u_id if (u_auth_enabled and mem_scope == "personal") else None,
                    created_by=u_name if u_auth_enabled else None,
                )
                mem = saved.get("memory") or {}
                act_zh = "已更新已有长期记忆" if saved.get("action") == "updated" else "已写入跨会话长期记忆"
                exp_zh = f"（有效期至 {mem['expires_at'][:10]}）" if mem.get("expires_at") else ""
                msg = f"{act_zh}「{mem.get('content', '')[:36]}」{exp_zh}"
                outcome = {"ok": True, **saved, "message": msg}
                source_label = "长期记忆库"
                sample_size = 1
            else:
                res_risks = search_historical_risks(
                    scenario=raw_args.get("scenario") or norm_scenario,
                    status=raw_args.get("status"),
                    query=raw_args.get("query"),
                    limit=int(raw_args.get("limit") or 8),
                )
                sample_size = len(res_risks.get("records") or [])
                msg = f"命中 {sample_size} 条历史风险记录（总计 {res_risks.get('total', sample_size)} 条）"
                outcome = {"ok": True, **res_risks, "message": msg}
                source_label = "历史风险台账"
            status_val = "done"
            avail = True
        except Exception as exc:  # noqa: BLE001
            msg = f"记忆工具执行失败：{exc}"
            outcome = {"ok": False, "message": msg}
            source_label = "记忆模块异常"
            sample_size = 0
            status_val = "unavailable"
            avail = False
        duration_ms = int((time.monotonic() - t0) * 1000)
        calls.append(
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "reason": reason,
                "source": "memory",
                "source_label": source_label,
                "sample_size": sample_size,
                "data_quality": "ok" if avail else "unavailable",
                "available": avail,
                "message": msg,
                "gaps": [],
                "duration_ms": duration_ms,
                "result": outcome,
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": tool_name,
                "label": label,
                "arg_summary": arg_summary,
                "status": status_val,
                "message": msg,
                "source_label": source_label,
                "sample_size": sample_size,
                "duration_ms": duration_ms,
            },
        )
        return json.dumps(outcome, ensure_ascii=False, default=str)

    def _execute_skill_tool(raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> str:
        step_no = len(calls) + 1
        req_name = str(raw_args.get("name") or "").strip().lower()
        label = _tool_label("load_skill")
        t0 = time.monotonic()
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": "load_skill",
                "label": label,
                "arg_summary": req_name,
                "arguments": raw_args,
                "round": round_no,
                "reason": reason,
            },
        )
        res_skill = load_skill_for_agent(req_name)
        duration_ms = int((time.monotonic() - t0) * 1000)
        ok_flag = bool(res_skill.get("ok"))
        if ok_flag and not any(s["name"] == res_skill["name"] for s in used_skills):
            used_skills.append({"name": res_skill["name"], "title": res_skill["title"]})
        arg_summary = res_skill.get("title") or req_name
        msg = res_skill.get("message") or ""
        calls.append(
            {
                "step": step_no,
                "tool": "load_skill",
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "reason": reason,
                "source": "skill",
                "source_label": "技能库",
                "sample_size": None,
                "data_quality": "ok" if ok_flag else "unavailable",
                "available": ok_flag,
                "message": msg,
                "gaps": [],
                "duration_ms": duration_ms,
                "result": res_skill,
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": "load_skill",
                "label": label,
                "arg_summary": arg_summary,
                "status": "done" if ok_flag else "unavailable",
                "message": msg,
                "source_label": "技能库",
                "duration_ms": duration_ms,
            },
        )
        return json.dumps(res_skill, ensure_ascii=False)

    def _execute_ml_tool(raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> str:
        step_no = len(calls) + 1
        req_item = str(raw_args.get("check_item") or "").strip() or None
        req_equip = str(raw_args.get("equip_id") or "").strip() or None
        req_top = max(1, min(int(raw_args.get("top_k") or 8), 20))
        label = _tool_label("predict_quality_ml")
        parts = [req_item or "全部三项"]
        if req_equip:
            parts.append(f"机台 {req_equip}")
        else:
            parts.append(f"Top {req_top}")
        arg_summary = " · ".join(parts)
        t0 = time.monotonic()
        _emit_event(
            "tool_start",
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "round": round_no,
                "reason": reason,
            },
        )
        try:
            from app.core.ml.process_ml import run_live_ml_forecast, summarize_ml_forecast_status

            fc = run_live_ml_forecast(check_item=req_item, equip_id=req_equip, top_k=req_top)
            st = summarize_ml_forecast_status(fc)
            recs = fc.get("records") or []
            compact_models = {}
            for k, v in ((fc.get("summary") or {}).get("models") or {}).items():
                compact_models[k] = {
                    "n_total": v.get("n_total"),
                    "metrics": v.get("metrics"),
                    "verdict": v.get("verdict"),
                }
            note_txt = (
                "若记录附带 latest_feedback，请在分析中结合现场核查结论说明。"
                if st["can_ingest_as_new_risk"]
                else f"注意：当前快照状态为「{st['data_status_label']}」（{st['data_status_message'] or '非新鲜有效数据'}），仅作参考，禁止将过期历史告警作为当前新增风险入账。"
            )
            outcome = {
                "ok": st["available"],
                "trained": st["trained"],
                "model_available": st["model_available"],
                "data_status": st["data_status"],
                "data_status_label": st["data_status_label"],
                "data_status_message": st["data_status_message"],
                "is_stale": st["is_stale"],
                "can_ingest_as_new_risk": st["can_ingest_as_new_risk"],
                "snapshot_fetched_at": fc.get("snapshot_fetched_at"),
                "latest_record_time": fc.get("latest_record_time"),
                "stale_excluded_machines": int(fc.get("stale_excluded_machines") or 0),
                "equip_filter": req_equip,
                "total_machines": fc.get("total_machines"),
                "high_risk_count": fc.get("high_risk_count"),
                "active_high_risk_count": fc.get("active_high_risk_count"),
                "medium_risk_count": fc.get("medium_risk_count"),
                "dismissed_recent_count": fc.get("dismissed_recent_count"),
                "top_alerts": recs,
                "model_eval": compact_models,
                "note": note_txt,
            }
            if req_equip:
                results_map["predict_quality_ml_focused"] = outcome
            results_map["predict_quality_ml"] = outcome
            if st["data_status"] != "fresh":
                msg = st["data_status_message"] or f"过程预测状态：{st['data_status_label']}"
            elif req_equip:
                msg = (
                    f"定点查询机台 {req_equip} 命中 {len(recs)} 项检测记录"
                    if recs
                    else f"定点查询机台 {req_equip} 在近期有效缓存中样本不足（<3 卡）"
                )
            else:
                msg = f"监控 {fc.get('total_machines', 0)} 台次，高风险预警 {fc.get('active_high_risk_count', fc.get('high_risk_count', 0))} 台（近期已核查消警 {fc.get('dismissed_recent_count', 0)} 台）、关注漂移 {fc.get('medium_risk_count', 0)} 台"
            avail = st["available"]
            data_quality = st["data_quality"]
            gaps = st["gaps"]
            sample_size = fc.get("total_machines")
        except Exception as exc:  # noqa: BLE001
            from app.core.ml.real_dataset import sanitize_error_message

            safe_err = sanitize_error_message(exc)
            outcome = {
                "ok": False,
                "data_status": "unavailable",
                "is_stale": False,
                "can_ingest_as_new_risk": False,
                "message": f"机器学习预测调用失败：{safe_err}",
            }
            msg = outcome["message"]
            avail = False
            data_quality = "unavailable"
            gaps = [msg]
            sample_size = 0
        duration_ms = int((time.monotonic() - t0) * 1000)
        calls.append(
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "reason": reason,
                "source": "real_ml",
                "source_label": "真实 MOM 预测与漂移模型",
                "sample_size": sample_size,
                "data_quality": data_quality,
                "available": avail,
                "message": msg,
                "gaps": gaps,
                "duration_ms": duration_ms,
                "result": outcome,
            }
        )
        _emit_event(
            "tool_end",
            {
                "step": step_no,
                "tool": "predict_quality_ml",
                "label": label,
                "arg_summary": arg_summary,
                "status": "done" if avail else "unavailable",
                "message": msg,
                "source_label": "真实 MOM 预测与漂移模型",
                "sample_size": sample_size,
                "duration_ms": duration_ms,
            },
        )
        return json.dumps(outcome, ensure_ascii=False, default=str)

    def _execute_powder_ml_tool(raw_args: dict[str, Any], reason: str, *, round_no: int = 1) -> str:
        step_no = len(calls) + 1
        mode = str(raw_args.get("mode") or "forecast").strip().lower()
        req_order = str(raw_args.get("order_no") or "").strip() or None
        req_prod = str(raw_args.get("product_type") or "").strip() or None
        req_top = max(1, min(int(raw_args.get("top_k") or 8), 20))
        label = _tool_label("predict_powder_ml")
        arg_summary = (
            f"参考配方推荐 · {req_prod}"
            if mode == "recommend" and req_prod
            else (" · ".join([x for x in [f"工单 {req_order}" if req_order else "", f"型号 {req_prod}" if req_prod else "", f"Top {req_top}" if not req_order else ""] if x]) or "全量配粉扫描")
        )
        t0 = time.monotonic()
        _emit_event(
            "tool_start",
            {"step": step_no, "tool": "predict_powder_ml", "label": label, "arg_summary": arg_summary, "arguments": raw_args, "round": round_no, "reason": reason},
        )
        try:
            from app.core.ml.powder_ml import recommend_powder_recipe, run_powder_ml_forecast

            gaps: list[str] = []
            data_quality = "ok"
            if mode == "recommend" and req_prod:
                rec = recommend_powder_recipe(
                    product_type=req_prod,
                    holder_size=str(raw_args.get("holder_size") or ""),
                    glue_family=str(raw_args.get("glue_family") or ""),
                    chip_spec=str(raw_args.get("chip_spec") or ""),
                    plan_qty=raw_args.get("plan_qty"),
                )
                outcome = {"ok": True, "mode": "recommend", **rec}
                pg_val = rec.get("predicted_pg_ratio_pct")
                red_val = rec.get("predicted_red_share_pct")
                src = rec.get("recommendation_source")
                if src == "insufficient_info" or pg_val is None:
                    missing_labels = [
                        str(d.get("label") or d.get("field") or "")
                        for d in (rec.get("missing_field_details") or [])
                        if d.get("label") or d.get("field")
                    ] or [str(x) for x in (rec.get("missing_fields") or [])]
                    miss_txt = "、".join(missing_labels) if missing_labels else "芯片/支架/胶水"
                    msg = f"型号 {req_prod} 缺少必要 BOM 信息（{miss_txt}），暂不输出数值估算"
                    data_quality = "insufficient"
                    gaps = [rec.get("hint") or msg]
                elif src == "history_exact":
                    red_part = f"，红粉占比 {red_val}%" if red_val is not None else ""
                    msg = f"型号 {req_prod} 命中历史同款 {rec.get('exact_match_count', 0)} 单（粉胶总比中位数 {pg_val}%{red_part}）"
                else:
                    red_part = f"，红粉占比 {red_val}%" if red_val is not None else ""
                    msg = f"已基于 BOM 特征生成型号 {req_prod} ML 点估计（粉胶总比 {pg_val}%{red_part}）"
                sample_size = rec.get("exact_match_count") or len(rec.get("similar_recipes") or [])
            else:
                fc = run_powder_ml_forecast(order_no=req_order, product_type=req_prod, top_k=req_top)
                outcome = {
                    "ok": True,
                    "mode": "forecast",
                    "order_filter": req_order,
                    "total_orders": fc.get("total_orders"),
                    "high_risk_count": fc.get("high_risk_count"),
                    "medium_risk_count": fc.get("medium_risk_count"),
                    "multi_recipe_count": fc.get("multi_recipe_count"),
                    "top_alerts": fc.get("records") or [],
                    "material_drift": (fc.get("material_drift") or [])[:6],
                    "note": "仅基于实称用量与官方配方基准对比，不含分光/色温实测预测。",
                }
                msg = f"扫描 {fc.get('total_orders', 0)} 个配粉工单，高风险配比异常 {fc.get('high_risk_count', 0)} 单、关注偏移 {fc.get('medium_risk_count', 0)} 单"
                sample_size = fc.get("total_orders")
            results_map["predict_powder_ml"] = outcome
            avail = True
        except Exception as exc:  # noqa: BLE001
            from app.core.ml.real_dataset import sanitize_error_message

            safe_err = sanitize_error_message(exc)
            outcome = {"ok": False, "message": f"配粉 ML 调用失败：{safe_err}"}
            msg = outcome["message"]
            avail = False
            data_quality = "unavailable"
            gaps = [msg]
            sample_size = 0
        duration_ms = int((time.monotonic() - t0) * 1000)
        calls.append(
            {
                "step": step_no,
                "tool": "predict_powder_ml",
                "label": label,
                "arg_summary": arg_summary,
                "arguments": raw_args,
                "reason": reason,
                "source": "real_powder_ml",
                "source_label": "真实配粉看板 ML 模型",
                "sample_size": sample_size,
                "data_quality": data_quality,
                "available": avail,
                "message": msg,
                "gaps": gaps,
                "duration_ms": duration_ms,
                "result": outcome,
            }
        )
        _emit_event(
            "tool_end",
            {"step": step_no, "tool": "predict_powder_ml", "label": label, "arg_summary": arg_summary, "status": "done" if avail else "unavailable", "message": msg, "source_label": "真实配粉看板 ML 模型", "sample_size": sample_size, "duration_ms": duration_ms},
        )
        return json.dumps(outcome, ensure_ascii=False, default=str)

    def _execute_plan_tool(raw_args: dict[str, Any]) -> str:
        nonlocal current_plan
        steps = _normalize_plan_steps(raw_args.get("steps"), default_status="pending")
        if not steps:
            return json.dumps({"ok": False, "message": "未提供有效的 steps 列表"}, ensure_ascii=False)
        prev = current_plan or {}
        title = str(raw_args.get("title") or prev.get("title") or "排查进度清单").strip()[:60]
        current_plan = {
            "title": title,
            "goal": prev.get("goal") or "",
            "mode": prev.get("mode") or ("plan_mode" if plan_mode else "checklist"),
            "approved": prev.get("approved", True),
            "assumptions": prev.get("assumptions") or [],
            "user_constraints": prev.get("user_constraints") or "",
            "steps": steps,
        }
        _emit_plan_update()
        _emit_progress("update_plan", f"已更新排查清单（{sum(1 for s in steps if s['status'] == 'done')}/{len(steps)}）")
        return json.dumps(
            {
                "ok": True,
                "title": title,
                "total": len(steps),
                "done": sum(1 for s in steps if s["status"] == "done"),
                "message": "进度清单已同步至界面。",
            },
            ensure_ascii=False,
        )

    filtered_hitl_tools: list[dict[str, Any]] = []
    if callable(hitl_cb):
        for t in HITL_TOOLS:
            tname = ((t.get("function") or {}).get("name")) or ""
            if tname == "propose_scheduled_patrol" and not _u_has_perm("schedule:write"):
                continue
            if tname == "run_skill_script" and not _u_has_perm("skill:scripts_admin"):
                continue
            filtered_hitl_tools.append(t)
        if plan_mode:
            filtered_hitl_tools.extend(PLAN_HITL_TOOLS)

    active_tools = (
        OPENAI_TOOLS
        + (ML_TOOLS if norm_scenario == "led" else [])
        + SKILL_TOOLS
        + PLAN_TOOLS
        + MEMORY_READ_TOOLS
        + (MEMORY_WRITE_TOOLS if allow_memory_write else [])
        + filtered_hitl_tools
    )

    max_rounds = MAX_AGENT_ROUNDS + 2 if plan_mode else MAX_AGENT_ROUNDS
    with record_load_scope(max_pages=REAL_MAX_PAGES_PER_TYPE, cancel_event=cancel_event):
        for round_idx in range(max_rounds):
            if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                cancelled = True
                stop_reason = "分析已取消"
                break
            if time.monotonic() - started_at >= AGENT_TIMEOUT_SEC:
                stop_reason = f"已达到执行超时（{int(AGENT_TIMEOUT_SEC)} 秒）"
                break

            _emit_event(
                "status",
                {
                    "stage": "thinking" if round_idx == 0 else "composing",
                    "message": "正在理解问题并规划步骤…" if round_idx == 0 else "正在综合工具结果继续分析…",
                    "round": round_idx + 1,
                },
            )
            streamed_this_round = False

            def _on_delta(piece: str) -> None:
                nonlocal streamed_this_round
                streamed_this_round = True
                _emit_event("token", {"delta": piece})

            try:
                turn_tools = None if (plan_rejected or len(calls) >= MAX_TOOL_CALLS) else active_tools
                turn = chat_completion_turn(
                    base_url=settings.llm_base_url,
                    api_key=settings.llm_api_key,
                    model=settings.llm_model,
                    messages=messages,
                    tools=turn_tools,
                    temperature=0.2,
                    max_tokens=settings.llm_max_output_tokens,
                    on_delta=_on_delta,
                    cancel_event=cancel_event,
                )
            except LLMClientError as exc:
                err_low = str(exc).lower()
                is_empty_turn = ("空内容" in str(exc)) or ("empty" in err_low)
                is_ctx_overflow = any(
                    k in err_low
                    for k in ("context_length", "maximum context", "too many tokens", "token limit", "context window")
                )
                if is_empty_turn:
                    # 上游模型偶发空流时自动重试一次；若已调用过工具则直接进入收尾总结，不丢弃已查数据
                    _emit_event("reset_stream", {})
                    streamed_this_round = False
                    try:
                        turn = chat_completion_turn(
                            base_url=settings.llm_base_url,
                            api_key=settings.llm_api_key,
                            model=settings.llm_model,
                            messages=messages,
                            tools=active_tools if len(calls) < MAX_TOOL_CALLS else None,
                            temperature=0.3,
                            max_tokens=settings.llm_max_output_tokens,
                            on_delta=_on_delta,
                            cancel_event=cancel_event,
                        )
                    except LLMClientError:
                        if calls:
                            break
                        raise
                elif is_ctx_overflow and len(messages) > 4:
                    # 兜底：若上游模型实际窗口小于 1M 触发上下文超限，自动紧急压缩早期历史后重试一次
                    sys_msg = messages[0]
                    tail_msgs = messages[-4:]
                    older_text = [m for m in messages[1:-4] if m.get("role") in {"user", "assistant"} and m.get("content")]
                    from app.core.agent.memory import compact_messages

                    emergency_summary = compact_messages(rolling_summary or "", older_text)
                    context_compacted = True
                    messages = [
                        {"role": "system", "content": f"{sys_msg['content']}\n\n[上下文超限自动压缩摘要]\n{emergency_summary}"},
                        *tail_msgs,
                    ]
                    _emit_event("reset_stream", {})
                    streamed_this_round = False
                    turn = chat_completion_turn(
                        base_url=settings.llm_base_url,
                        api_key=settings.llm_api_key,
                        model=settings.llm_model,
                        messages=messages,
                        tools=active_tools if len(calls) < MAX_TOOL_CALLS else None,
                        temperature=0.2,
                        max_tokens=settings.llm_max_output_tokens,
                        on_delta=_on_delta,
                        cancel_event=cancel_event,
                    )
                else:
                    raise
            if turn.get("finish_reason") == "cancelled" or (cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)()):
                cancelled = True
                stop_reason = "分析已取消"
                break
            assistant_text = (turn.get("content") or "").strip()
            tool_calls = turn.get("tool_calls") or []

            if not tool_calls:
                final_content = assistant_text
                stop_reason = "模型判断已具备足够信息并完成回复" if calls else "模型直接对话回复，未触发数据分析"
                break

            if streamed_this_round:
                _emit_event("reset_stream", {})

            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_text or "",
                    "tool_calls": tool_calls,
                }
            )

            for tc in tool_calls:
                if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                    cancelled = True
                    stop_reason = "分析已取消"
                    break
                fn = tc.get("function") or {}
                tool_name = str(fn.get("name") or "").strip()
                raw_args = parse_tool_arguments(fn.get("arguments"))

                if tool_name in PLAN_TOOL_NAMES:
                    plan_out = _execute_plan_tool(raw_args)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": plan_out,
                        }
                    )
                    continue

                if len(calls) >= MAX_TOOL_CALLS:
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps({"message": "已达到单次最大工具调用次数，请根据已有结果直接总结。"}, ensure_ascii=False),
                        }
                    )
                    continue

                if tool_name in ML_TOOL_NAMES:
                    if tool_name == "predict_powder_ml":
                        ml_out = _execute_powder_ml_tool(
                            raw_args,
                            reason=f"第 {round_idx + 1} 轮调用真实配粉配比异常与配方推荐模型",
                            round_no=round_idx + 1,
                        )
                    else:
                        ml_out = _execute_ml_tool(
                            raw_args,
                            reason=f"第 {round_idx + 1} 轮调用真实 MOM 机器学习预测与漂移模型",
                            round_no=round_idx + 1,
                        )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": ml_out,
                        }
                    )
                    continue

                if tool_name in SKILL_TOOL_NAMES:
                    skill_out = _execute_skill_tool(
                        raw_args,
                        reason=f"第 {round_idx + 1} 轮加载技能 SOP",
                        round_no=round_idx + 1,
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": skill_out,
                        }
                    )
                    continue

                if tool_name in MEMORY_TOOL_NAMES:
                    mem_out = _execute_memory_tool(
                        tool_name,
                        raw_args,
                        reason=f"第 {round_idx + 1} 轮记忆操作",
                        round_no=round_idx + 1,
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": mem_out,
                        }
                    )
                    continue

                if tool_name in HITL_TOOL_NAMES:
                    hitl_out = _execute_hitl(
                        tool_name,
                        raw_args,
                        reason=f"第 {round_idx + 1} 轮发起人工确认",
                        round_no=round_idx + 1,
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": hitl_out,
                        }
                    )
                    if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                        cancelled = True
                        stop_reason = "分析已取消"
                        break
                    continue

                sig = f"{tool_name}:{json.dumps(raw_args, sort_keys=True, ensure_ascii=False)}"
                if sig in seen_signatures:
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps({"message": "该相同参数工具已经调用过，请勿重复调用，直接综合已有证据回答。"}, ensure_ascii=False),
                        }
                    )
                    continue
                seen_signatures.add(sig)

                _emit_progress(tool_name, f"正在调用 {_tool_label(tool_name)}")
                _payload, compact_text = _execute_one(
                    tool_name,
                    raw_args,
                    reason=f"第 {round_idx + 1} 轮自主调用",
                    round_no=round_idx + 1,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": compact_text,
                    }
                )

            if cancelled:
                break

        # 如果达到轮次上限还没给出最终正文，补一次不带 tools 的收尾总结
        if not final_content and not cancelled and calls:
            _emit_event("status", {"stage": "composing", "message": "正在生成最终结论…"})
            messages.append(
                {
                    "role": "user",
                    "content": "请根据以上已经获取的工具结果，直接给出简洁、准确的中文结论，不要再调用工具。",
                }
            )
            closing = chat_completion_turn(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=messages,
                tools=None,
                temperature=0.2,
                max_tokens=settings.llm_max_output_tokens,
                on_delta=lambda piece: _emit_event("token", {"delta": piece}),
                cancel_event=cancel_event,
            )
            final_content = (closing.get("content") or "").strip()

        data_tools_called = [c["tool"] for c in calls if c.get("tool") in (DATA_TOOLS | ML_TOOL_NAMES)]
        if current_plan:
            current_plan = _finalize_plan(current_plan, cancelled=cancelled, rejected=plan_rejected)
            _emit_plan_update()

        from app.core.agent.memory import estimate_tokens

        prompt_tokens_est = sum(
            estimate_tokens(str(m.get("content") or "")) for m in messages if isinstance(m, dict)
        )
        output_tokens_est = estimate_tokens(final_content or "")
        trace_metrics = {
            "duration_ms": int((time.monotonic() - started_at) * 1000),
            "prompt_tokens_est": prompt_tokens_est,
            "output_tokens_est": output_tokens_est,
            "context_compacted": context_compacted,
        }

        # 情况 1：纯对话、仅查知识库，或单点轻量查数/局部追问 -> 返回轻量 chat 对话，不弹出整套五层大报告
        if not data_tools_called or _is_light_single_lookup(task, data_tools_called, has_history=bool(history)):
            reply_text = final_content or "你好！我是质量分析助手，请问你想了解哪方面的质量情况或工艺知识？"
            # 轻量对话中清理掉可能误输出的“报告标题：”行
            reply_text = re.sub(r"^(?:\*\*)?报告标题(?:\*\*)?\s*[:：].*\n+", "", reply_text).strip()
            suggestions = _default_chat_suggestions(norm_scenario) if (not calls and not history and _is_greeting_like(task)) else []
            return {
                "response_type": "chat",
                "agent_mode": "llm_tool_calling",
                "plan_mode": bool(plan_mode),
                "plan": current_plan,
                "trace_metrics": trace_metrics,
                "thread_id": thread_id,
                "scenario": norm_scenario,
                "task": task,
                "case_id": None,
                "start_time": start_time or "",
                "end_time": end_time or "",
                "start_time_shanghai": to_shanghai_iso(start_time),
                "end_time_shanghai": to_shanghai_iso(end_time),
                "filters": filters or {},
                "reply": reply_text,
                "diagnosis": reply_text,
                "suggestions": suggestions,
                "tool_calls": calls,
                "tool_names": [c.get("tool") for c in calls],
                "steps": len(calls),
                "stop_reason": stop_reason,
                "evidence_sufficient": True,
                "recommendations": [],
                "hypotheses": [],
                "risks": [],
                "knowledge": knowledge_items,
                "recalled_memories": [
                    {
                        "id": m.get("id"),
                        "category": m.get("category"),
                        "category_label": m.get("category_label"),
                        "content": m.get("content"),
                    }
                    for m in recalled_memories
                ],
                "used_skills": used_skills,
                "categories": [],
                "llm_used": True,
                "degraded": False,
                "degrade_reason": "",
                "disclaimer": COPILOT_DISCLAIMER,
                "rule_disclaimer": "",
                "report": {},
                "coverage": None,
                "model_note": "由大模型自主工具调用（Function Calling）直接生成回复。",
                "cancelled": cancelled,
            }

        # 情况 2：调用了 MOM 质量数据工具 -> 若未查总体概况，自动补齐 get_yield_summary 保证报告指标与覆盖完整
        ml_outcome = (
            results_map.get("predict_quality_ml_focused")
            if isinstance(results_map.get("predict_quality_ml_focused"), dict)
            else (results_map.get("predict_quality_ml") if isinstance(results_map.get("predict_quality_ml"), dict) else None)
        )
        is_focused_ml = bool(ml_outcome and (ml_outcome.get("equip_filter") or "get_yield_summary" not in results_map))
        if (
            "get_yield_summary" not in results_map
            and not is_focused_ml
            and any(k in results_map for k in ("evaluate_quality_rules", "analyze_measurement_process"))
            and not cancelled
        ):
            _execute_one("get_yield_summary", {}, reason="补充窗口总体检验口径与数据覆盖说明")

    # 复用现有结构化报告组装、风险归并、图表生成与质量校验，并按本次实际调用的工具动态装配指标与章节
    from app.core.agent.analyze import (
        _build_report,
        _build_risks,
        _categories,
        _compose_template,
        _coverage_from_state,
        _sanitize_public_text,
    )
    from app.core.agent.report_quality import (
        fallback_executive,
        fallback_recommendations,
        quality_check,
    )

    state: dict[str, Any] = {
        "scenario": norm_scenario,
        "task": task,
        "start_time": start_time or "",
        "end_time": end_time or "",
        "filters": filters or {},
        "case_id": case_id or "",
        "steps": len(calls),
        "calls": calls,
        "results": results_map,
        "stop_reason": stop_reason,
        "evidence_sufficient": not cancelled,
        "categories": categories,
        "knowledge": knowledge_items,
        "cancelled": cancelled,
        "thread_id": thread_id,
    }
    state["risks"] = _build_risks(state)
    # 若本次调用了 predict_quality_ml 且快照新鲜有效（不可将过期历史快照作为新增风险入账），把 ML 检出机台装配为聚焦风险项
    if (
        ml_outcome
        and ml_outcome.get("ok")
        and ml_outcome.get("can_ingest_as_new_risk")
        and (ml_outcome.get("top_alerts") or [])
    ):
        ml_alerts = list(ml_outcome.get("top_alerts") or [])
        equip_f = (ml_outcome.get("equip_filter") or "").strip().lower()
        ml_risks: list[dict[str, Any]] = []
        for al in ml_alerts[:5]:
            lvl = al.get("risk_level") or "medium"
            sev = "high" if lvl == "high" else ("medium" if lvl == "medium" else "low")
            sigs = [str(s) for s in (al.get("signals") or []) if s]
            p50_v = al.get("pred_next_fmin_p50")
            p15_v = al.get("pred_next_fmin_p15")
            pred_disp = f"{p50_v} / {p15_v} g" if (p50_v is not None and p15_v is not None) else "未建模（仅漂移监控）"
            fallback_ev = (
                f"下卡保守下界 {p15_v}g（LSL {al.get('spec_low')}g）"
                if p15_v is not None
                else f"最近最弱点 {al.get('latest_f_min')}g（LSL {al.get('spec_low')}g）"
            )
            ml_risks.append(
                {
                    "title": f"{al.get('equip_id')}（{al.get('check_item')}）{al.get('risk_level_label') or '过程漂移风险'}",
                    "object": str(al.get("equip_id") or ""),
                    "check_item": str(al.get("check_item") or ""),
                    "kind": "潜在风险",
                    "level": sev,
                    "severity": sev,
                    "severity_label": {"high": "高", "medium": "中", "low": "低"}.get(sev, "中"),
                    "rule_label": "过程预测与漂移预警",
                    "evidence": "；".join(sigs[:2]) if sigs else fallback_ev,
                    "evidence_points": [
                        {"label": "风险评分", "value": f"{al.get('risk_score')} 分"},
                        {"label": "最近实测最低值", "value": f"{al.get('latest_f_min')} g"},
                        {"label": "下卡预测 / 保守下界", "value": pred_disp},
                        {"label": "规格下限 (LSL)", "value": f"≥ {al.get('spec_low')} g"},
                        {"label": "过程累计偏移", "value": f"{al.get('cusum_lower')}σ"},
                    ],
                    "signals": sigs,
                    "evidence_source": "过程预测与漂移模型",
                }
            )
        if equip_f:
            # 单机专项排查：优先保留匹配该机台的风险项，避免无关全厂风险喧宾夺主
            matched = [r for r in state["risks"] if equip_f in str(r.get("object") or "").lower() or equip_f in str(r.get("title") or "").lower()]
            state["risks"] = ml_risks + matched
        elif not state["risks"]:
            state["risks"] = ml_risks

    coverage = _coverage_from_state(state)
    summary = ((results_map.get("get_yield_summary") or {}).get("data") or {})
    groups = fallback_recommendations(state["risks"])
    _tpl_diag, template_recs, hypotheses = _compose_template(state)

    parsed_doc = _parse_report_markdown(final_content)
    llm_title = parsed_doc["title"]
    parsed_paras = parsed_doc["executive"]
    llm_recs = parsed_doc["recommendations"]
    body_markdown_raw = parsed_doc["body_markdown"]
    dynamic_sections = [
        {
            "heading": _clean_report_prose(_sanitize_public_text(sec["heading"])),
            "markdown": _clean_report_prose(_sanitize_public_text(sec["markdown"])),
        }
        for sec in (parsed_doc["sections"] or [])
        if (sec.get("markdown") or "").strip()
    ]
    body_markdown_clean = _clean_report_prose(_sanitize_public_text(body_markdown_raw)) if body_markdown_raw else ""

    exec_paras = [_clean_report_prose(_sanitize_public_text(p)) for p in parsed_paras if _sanitize_public_text(p)]
    if not exec_paras:
        exec_paras = fallback_executive(summary, coverage, state["risks"])
    if llm_recs:
        clean_llm_recs = [
            _clean_report_prose(_sanitize_public_text(r))
            for r in llm_recs
            if _clean_report_prose(_sanitize_public_text(r))
        ]
        # 过滤模型末尾误夹带的纯免责括号行或反问句
        clean_llm_recs = [
            r for r in clean_llm_recs
            if not r.startswith("（说明：") and not r.endswith("吗？") and not r.endswith("吗?")
        ]
        if clean_llm_recs:
            groups["methods"] = clean_llm_recs[:5]

    state["executive"] = exec_paras[:2]
    state["diagnosis"] = _sanitize_public_text("\n\n".join(exec_paras[:2]))
    state["recommendations"] = list(groups.get("methods") or template_recs)
    state["recommendation_groups"] = groups
    state["hypotheses"] = hypotheses
    state["llm_used"] = True
    state["degraded"] = False
    state["degrade_reason"] = ""
    state["model_note"] = "由大模型根据本次提问动态选择工具、组织报告章节并撰写结论；所有数值、风险信号与图表均来自确定性工具实测计算。"

    report = _build_report(state)
    if ml_outcome and not ml_outcome.get("can_ingest_as_new_risk"):
        ml_lim = (
            ml_outcome.get("data_status_message")
            or ml_outcome.get("message")
            or "过程预测快照非新鲜有效状态，历史告警未计入新增风险。"
        )
        lims = list(report.get("limitations") or [])
        if ml_lim not in lims:
            lims.append(ml_lim)
            report["limitations"] = lims
            if isinstance(report.get("conclusion"), dict):
                report["conclusion"]["limitations"] = lims
    formal_title = llm_title or _formal_fallback_title(norm_scenario, task)
    if isinstance(report.get("header"), dict):
        report["header"]["name"] = formal_title
        # 修复未调 get_yield_summary 时 header 缺少数据源与上海时间格式的问题
        if not report["header"].get("data_source"):
            report["header"]["data_source"] = getattr(active_provider, "source_label", "") or "真实 MOM（只读）"
            report["header"]["data_source_code"] = getattr(active_provider, "source", "") or "real"
        st_sh = to_shanghai_iso(start_time) if start_time else ""
        et_sh = to_shanghai_iso(end_time) if end_time else ""
        if st_sh and et_sh:
            report["header"]["time_range_label"] = f"{st_sh[:16].replace('T', ' ')} 至 {et_sh[:16].replace('T', ' ')}"
    # 挂载大模型动态组织的完整 Markdown 正文与结构化章节（不截断、不套死模板）
    if body_markdown_clean:
        report["body_markdown"] = body_markdown_clean
    if dynamic_sections:
        report["sections"] = dynamic_sections
    # 若已有真实工具正文，防止 _build_report 在未调 get_yield_summary 时用“没有可纳入的检验记录”覆盖 summary.executive
    if exec_paras and isinstance(report.get("summary"), dict):
        cur_exec = report["summary"].get("executive") or []
        if not cur_exec or any("没有可纳入的检验记录" in str(x) for x in cur_exec):
            report["summary"]["executive"] = exec_paras[:2]
            report["summary"]["narrative"] = "\n".join(exec_paras[:2])
            if isinstance(report.get("conclusion"), dict):
                report["conclusion"]["executive"] = exec_paras[:2]
                report["conclusion"]["narrative"] = report["summary"]["narrative"]

    # 动态指标装配：单机专项 / 纯 ML 预测 / 纯分组对比时，用本次实际工具指标替代无关的全厂 944 条概览
    if is_focused_ml and ml_outcome and ml_outcome.get("ok"):
        alerts = ml_outcome.get("top_alerts") or []
        if ml_outcome.get("equip_filter") and alerts:
            top = alerts[0]
            report["metrics"] = {
                "items": [
                    {"key": "risk_score", "label": "综合风险评分", "value": f"{top.get('risk_score')} 分", "kind": "text"},
                    {"key": "latest_f_min", "label": "最近实测最低值", "value": f"{top.get('latest_f_min')} g", "kind": "text"},
                    {"key": "pred_p50", "label": "下卡预测力值", "value": f"{top.get('pred_next_fmin_p50')} g" if top.get("pred_next_fmin_p50") is not None else "未建模", "kind": "text"},
                    {"key": "pred_p15", "label": "保守下界", "value": f"{top.get('pred_next_fmin_p15')} g" if top.get("pred_next_fmin_p15") is not None else "未建模", "kind": "text"},
                    {"key": "spec_low", "label": "规格下限 (LSL)", "value": f"≥ {top.get('spec_low')} g", "kind": "text"},
                    {"key": "cusum", "label": "过程累计偏移", "value": f"{top.get('cusum_lower')}σ", "kind": "text"},
                ]
            }
            if isinstance(report.get("header"), dict):
                report["header"]["completeness"] = f"单机专项 · {top.get('sample_count', 0)} 卡历史"
                report["header"]["completeness_class"] = "focused"
            if isinstance(report.get("summary"), dict):
                report["summary"]["headline"] = formal_title
        elif alerts and not summary.get("qty"):
            report["metrics"] = {
                "items": [
                    {"key": "total_machines", "label": "监控机台次", "value": ml_outcome.get("total_machines", 0), "kind": "number"},
                    {"key": "active_high", "label": "待处理高风险", "value": ml_outcome.get("active_high_risk_count", 0), "kind": "number"},
                    {"key": "medium_risk", "label": "过程漂移关注", "value": ml_outcome.get("medium_risk_count", 0), "kind": "number"},
                    {"key": "top_equip", "label": "最高风险机台", "value": str(alerts[0].get("equip_id") or "—"), "kind": "text"},
                ]
            }
            if isinstance(report.get("header"), dict):
                report["header"]["completeness"] = "真实 MOM 预测与漂移扫描"
                report["header"]["completeness_class"] = "focused"
            if isinstance(report.get("summary"), dict):
                report["summary"]["headline"] = formal_title
    elif not summary.get("qty") and any(k.startswith("group_quality_metrics") for k in results_map):
        gkey = next(k for k in results_map if k.startswith("group_quality_metrics"))
        grows = ((results_map.get(gkey) or {}).get("data") or {}).get("groups") or []
        if grows:
            tot_n = sum(int(g.get("qty") or g.get("count") or 0) for g in grows)
            report["metrics"] = {
                "items": [
                    {"key": "group_count", "label": "纳入对比对象", "value": len(grows), "kind": "number"},
                    {"key": "sample_qty", "label": "纳入检验样本", "value": tot_n, "kind": "number"},
                ]
            }
            if isinstance(report.get("summary"), dict):
                report["summary"]["headline"] = formal_title
    checked = quality_check(
        executive=list((report.get("summary") or {}).get("executive") or exec_paras[:2]),
        metrics=report.get("metrics") or {},
        risks=report.get("risks") or [],
        recommendations=report.get("recommendation_groups") or groups,
        limitations=list(report.get("limitations") or []),
    )
    if checked.get("executive"):
        report["summary"]["executive"] = checked["executive"]
        report["summary"]["narrative"] = "\n".join(checked["executive"])
        report["conclusion"]["executive"] = checked["executive"]
        report["conclusion"]["narrative"] = report["summary"]["narrative"]
        state["executive"] = checked["executive"]
        state["diagnosis"] = report["summary"]["narrative"]
    if checked.get("limitations") is not None:
        report["limitations"] = checked["limitations"]
        report["conclusion"]["limitations"] = checked["limitations"]
    if isinstance(checked.get("recommendations"), dict):
        report["recommendation_groups"] = checked["recommendations"]
        report["recommendations"] = checked["recommendations"].get("methods") or report.get("recommendations") or []
    report["quality_check"] = {
        "issues": checked.get("issues") or [],
        "fixes": checked.get("fixes") or [],
        "passed": bool(checked.get("passed")),
    }

    return {
        "response_type": "report",
        "agent_mode": "llm_tool_calling",
        "plan_mode": bool(plan_mode),
        "plan": current_plan,
        "trace_metrics": {
            **trace_metrics,
            "duration_ms": int((time.monotonic() - started_at) * 1000),
            "output_tokens_est": estimate_tokens(state["diagnosis"] or final_content or ""),
        },
        "thread_id": thread_id,
        "scenario": norm_scenario,
        "task": task,
        "case_id": case_id or None,
        "start_time": start_time or "",
        "end_time": end_time or "",
        "start_time_shanghai": to_shanghai_iso(start_time),
        "end_time_shanghai": to_shanghai_iso(end_time),
        "filters": filters or {},
        "tool_calls": [
            {k: v for k, v in c.items() if k != "result"} | {"result": c.get("result")}
            for c in calls
        ],
        "tool_names": [c.get("tool") for c in calls],
        "steps": len(calls),
        "stop_reason": stop_reason,
        "evidence_sufficient": not cancelled,
        "diagnosis": state["diagnosis"],
        "recommendations": state["recommendations"],
        "hypotheses": hypotheses,
        "risks": state["risks"],
        "knowledge": knowledge_items,
        "recalled_memories": [
            {
                "id": m.get("id"),
                "category": m.get("category"),
                "category_label": m.get("category_label"),
                "content": m.get("content"),
            }
            for m in recalled_memories
        ],
        "used_skills": used_skills,
        "categories": categories or list(_categories(state)),
        "llm_used": True,
        "degraded": False,
        "degrade_reason": "",
        "disclaimer": COPILOT_DISCLAIMER,
        "rule_disclaimer": DEMO_RULE_DISCLAIMER,
        "report": report,
        "coverage": report.get("coverage"),
        "model_note": state["model_note"],
        "cancelled": cancelled,
    }
