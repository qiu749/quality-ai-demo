"""面向 OpenAI Function Calling 的质量分析工具 Schema 与脱敏汇总。"""

from __future__ import annotations

import json
from typing import Any

from app.core.quality.types import ToolResult

# 属于 MOM 生产数据查询/统计类的工具；仅调用知识库检索不视为生产数据报表分析。
DATA_TOOLS = frozenset(
    {
        "get_yield_summary",
        "evaluate_quality_rules",
        "analyze_measurement_process",
        "get_yield_trend",
        "detect_trend_anomaly",
        "get_defect_distribution",
        "group_quality_metrics",
        "compare_quality_metrics",
        "get_batch_trace",
        "get_process_parameters",
    }
)

OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_yield_summary",
            "description": "获取当前时间窗口的检验数量、合格数、不合格数、检验合格率及与质量目标的对比。",
            "parameters": {
                "type": "object",
                "properties": {
                    "machine": {"type": "string", "description": "可选，按指定设备/机台筛选"},
                    "product": {"type": "string", "description": "可选，按指定产品型号筛选"},
                    "batch": {"type": "string", "description": "可选，按指定批次筛选"},
                    "process": {"type": "string", "description": "可选，按指定工序筛选"},
                    "line": {"type": "string", "description": "可选，按指定产线筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_quality_rules",
            "description": "执行质量预警规则，检查不良集中、设备异常、合格率下降、物料批次偏差等信号。",
            "parameters": {
                "type": "object",
                "properties": {
                    "machine": {"type": "string", "description": "可选，按设备筛选"},
                    "product": {"type": "string", "description": "可选，按产品筛选"},
                    "batch": {"type": "string", "description": "可选，按批次筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_measurement_process",
            "description": "分析连续测量值（金线拉力、管芯推力、金球推力等）的趋势、波动、离群点、设备/产品差异、距规格下限裕量与过程能力估算（Cpk）。即使合格率 100% 也应调用以排查潜在过程风险。",
            "parameters": {
                "type": "object",
                "properties": {
                    "machine": {"type": "string", "description": "可选，按设备筛选"},
                    "product": {"type": "string", "description": "可选，按产品筛选"},
                    "batch": {"type": "string", "description": "可选，按批次筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_yield_trend",
            "description": "按天（day）或小时（hour）查看检验合格率与检验量随时间变化的趋势。",
            "parameters": {
                "type": "object",
                "properties": {
                    "grain": {
                        "type": "string",
                        "enum": ["day", "hour"],
                        "description": "时间粒度：day（按天，适合近7天）或 hour（按小时，适合近24小时）",
                    },
                    "machine": {"type": "string", "description": "可选，按设备筛选"},
                    "product": {"type": "string", "description": "可选，按产品筛选"},
                    "batch": {"type": "string", "description": "可选，按批次筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "detect_trend_anomaly",
            "description": "使用统计规则检测合格率趋势是否存在显著下降或阶段偏移（统计检测，非机器学习预测）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "grain": {"type": "string", "enum": ["day", "hour"], "description": "时间粒度"},
                    "machine": {"type": "string", "description": "可选，按设备筛选"},
                    "product": {"type": "string", "description": "可选，按产品筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_defect_distribution",
            "description": "统计不合格记录的不良类型分布（柏拉图），用于定位主要不良项。",
            "parameters": {
                "type": "object",
                "properties": {
                    "machine": {"type": "string", "description": "可选，按设备筛选"},
                    "product": {"type": "string", "description": "可选，按产品筛选"},
                    "batch": {"type": "string", "description": "可选，按批次筛选"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "group_quality_metrics",
            "description": "按设备、产品、批次、工序或产线分组统计检验量与合格率，定位异常对象范围。",
            "parameters": {
                "type": "object",
                "properties": {
                    "group_by": {
                        "type": "string",
                        "enum": ["equipment", "product", "batch", "process", "line"],
                        "description": "分组维度：equipment(设备/机台)、product(产品型号)、batch(批次)、process(工序)、line(产线)",
                    },
                    "machine": {"type": "string", "description": "可选，额外设备筛选"},
                    "product": {"type": "string", "description": "可选，额外产品筛选"},
                    "batch": {"type": "string", "description": "可选，额外批次筛选"},
                },
                "required": ["group_by"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_quality_metrics",
            "description": "进行横向同类对比（peers，如机台之间对比）或时间环比对比（previous_window，与上一同等时长窗口对比）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "dimension": {
                        "type": "string",
                        "enum": ["equipment", "product", "batch", "process", "line"],
                        "description": "对比维度",
                    },
                    "compare": {
                        "type": "string",
                        "enum": ["peers", "previous_window"],
                        "description": "peers 为同类横向对比，previous_window 为上一窗口环比",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_batch_trace",
            "description": "对异常批次做有限的过站记录与配粉对齐追溯（仅基于已核实接口，非完整全链路物料图谱）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "batch": {"type": "string", "description": "可选，指定要追溯的批次号；不传则自动选取异常最明显的批次"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_quality_knowledge",
            "description": "检索质量知识库（包含内置 LED/SMT SOP、历史案例以及用户上传的 PDF/文档），用于解答工艺标准、异常排查方法或辅助解释已发现的质量信号。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索关键词或自然语言问题描述"},
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选，补充关键词列表",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_process_parameters",
            "description": "查询机台工艺设定参数（仅当用户明确询问焊线/固晶机台参数、SPI/炉温设定时调用，工具会诚实返回现场是否具备数采数据）。",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
]

HITL_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ask_user_clarification",
            "description": "向用户发起一次人工确认或澄清（Human-in-the-Loop）。仅在用户需求明显模糊、缺少关键对象（如未指明具体机台/产品/排查方向）或发现多个重要分支需要用户决定先查哪项时调用；明确的分析指令不要多此一举。",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "简短标题，如：请选择优先排查方向"},
                    "question": {"type": "string", "description": "向用户提出的清晰、简洁的中文问题"},
                    "context": {"type": "string", "description": "可选，简短补充已发现的背景信息"},
                    "options": {
                        "type": "array",
                        "description": "供用户一键点击的 2～4 个具体选项",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "label": {"type": "string", "description": "选项短文案"},
                                "description": {"type": "string", "description": "可选说明"},
                            },
                            "required": ["label"],
                        },
                    },
                    "allow_free_text": {"type": "boolean", "description": "是否允许用户输入自定义补充说明，默认 true"},
                },
                "required": ["question", "options"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_scheduled_patrol",
            "description": "提议创建一条自动定时巡检任务，并交由用户人工审批确认（Human-in-the-Loop）。当用户要求建立定期/每天/每周自动巡检任务时，必须调用本工具展示方案并等待用户批准后再真正写入系统。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "巡检任务名称，如：LED 每日推拉力巡检"},
                    "scenario": {"type": "string", "enum": ["led", "smt"], "description": "业务场景"},
                    "instruction": {"type": "string", "description": "巡检分析指令，如：分析近 24 小时推拉力过程波动与设备差异"},
                    "frequency": {"type": "string", "enum": ["daily", "weekly", "hourly"], "description": "执行频率：daily(每天)、weekly(每周)、hourly(每隔几小时)"},
                    "run_time": {"type": "string", "description": "每日/每周执行时间，HH:MM 格式，如 08:30"},
                    "interval_hours": {"type": "integer", "description": "当 frequency=hourly 时的间隔小时数（1-24）"},
                    "window_spec": {"type": "string", "enum": ["last_24h", "last_7d"], "description": "每次巡检的数据窗口"},
                },
                "required": ["name", "instruction", "frequency"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_skill_script",
            "description": "请求执行某个已获安装授权的技能脚本（Human-in-the-Loop 高风险操作）。调用后会暂停并向用户展示脚本源码预览与参数，仅在用户明确点击「授权并执行脚本」后才会在脱敏环境下运行。",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "已安装且已授权脚本的技能 slug 名称"},
                    "script_name": {"type": "string", "description": "要执行的脚本文件名，如 calc.py 或 check.sh"},
                    "args": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选的命令行参数列表",
                    },
                    "reason": {"type": "string", "description": "向用户说明为何需要执行该脚本"},
                },
                "required": ["skill_name", "script_name"],
            },
        },
    },
]

HITL_TOOL_NAMES = frozenset({"ask_user_clarification", "propose_scheduled_patrol", "run_skill_script", "propose_analysis_plan"})

PLAN_HITL_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "propose_analysis_plan",
            "description": (
                "在规划模式（Plan Mode）下，先向质量工程师提交结构化的排查计划卡片等待人工审批确认（支持一键按计划执行或补充约束条件）。"
                "在用户开启规划模式时，第 1 轮应优先调用本工具展示 3～6 步排查方案，获批后再按计划逐步调用数据工具。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "简短计划标题，如：G02022474 拉力漂移专项排查计划"},
                    "goal": {"type": "string", "description": "1～2 句说明本次排查目标与数据口径"},
                    "steps": {
                        "type": "array",
                        "description": "3～6 步结构化排查步骤",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "description": "步骤标识，如 step_1"},
                                "title": {"type": "string", "description": "简洁中文步骤名（6～24字）"},
                                "tool_hint": {"type": "string", "description": "可选：拟调用的主要工具或数据来源说明"},
                                "rationale": {"type": "string", "description": "可选：这一步要验证什么假设"},
                            },
                            "required": ["title"],
                        },
                    },
                    "assumptions": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选：排查前提与边界提示（如时间窗口、不包含机台数采等）",
                    },
                },
                "required": ["title", "goal", "steps"],
            },
        },
    },
]

PLAN_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "update_plan",
            "description": (
                "创建或更新本次复杂质量分析的实时排查进度清单（Checklist），在界面上同步展示每步状态（pending / in_progress / done / skipped）。"
                "仅用于多步复杂任务（如 8D 异常报告、深度根因排查、已加载多步分析技能或已获批的规划方案）；简单寒暄或单步查数不要调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "排查清单标题"},
                    "steps": {
                        "type": "array",
                        "description": "完整有序的 2～8 步清单，每次调用发送最新全量状态",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "description": "步骤标识，如 step_1"},
                                "title": {"type": "string", "description": "步骤名称"},
                                "status": {
                                    "type": "string",
                                    "enum": ["pending", "in_progress", "done", "skipped"],
                                    "description": "当前状态",
                                },
                                "note": {"type": "string", "description": "可选：该步的关键发现或跳过原因（简短）"},
                            },
                            "required": ["title", "status"],
                        },
                    },
                },
                "required": ["steps"],
            },
        },
    },
]

PLAN_TOOL_NAMES = frozenset({"update_plan"})

MEMORY_READ_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_historical_risks",
            "description": "查询历史风险事件台账（跨会话情景记忆），了解某对象/检验项/机台之前是否已发现过风险、累计出现次数、当前处理状态（待确认/跟踪中/已关闭）及历史证据。",
            "parameters": {
                "type": "object",
                "properties": {
                    "scenario": {"type": "string", "enum": ["led", "smt"], "description": "可选：按业务场景筛选"},
                    "status": {"type": "string", "enum": ["pending", "tracking", "closed"], "description": "可选：按风险状态筛选"},
                    "query": {"type": "string", "description": "可选：搜索风险标题、对象名或检验项（如 BS250G、WP100g、WB-01）"},
                    "limit": {"type": "integer", "description": "返回条数上限（1-20），默认 8"},
                },
                "required": [],
            },
        },
    },
]

MEMORY_WRITE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": "保存一条跨会话长期记忆（如用户的分析习惯/偏好、产线停机维护等临时背景、人工已核实的长期结论）。仅在用户明确要求“记住……”或陈述明确、可复用的产线前提/偏好时调用，绝不把未经核实的推测或单次临时指标写入长期记忆。",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "简洁明确的单条记忆正文（建议 10-80 字，包含具体型号/机台/规则名）"},
                    "category": {
                        "type": "string",
                        "enum": ["preference", "line_context", "verified_note"],
                        "description": "分类：preference(分析偏好/关注重点)、line_context(产线临时背景如停机维护/试产)、verified_note(人工已确认的历史结论)",
                    },
                    "scenario": {
                        "type": "string",
                        "enum": ["led", "smt", "general"],
                        "description": "适用场景：led、smt 或 general（跨场景通用）",
                    },
                    "ttl_days": {
                        "type": "integer",
                        "description": "可选有效天数（1-365）。对于临时停机、本周检修等时效性产线背景，强烈建议设置 7～30 天自动过期；长期偏好可不填。",
                    },
                },
                "required": ["content", "category"],
            },
        },
    },
]

MEMORY_TOOL_NAMES = frozenset({"search_historical_risks", "save_memory"})

SKILL_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "按需加载一项已启用的专业质量分析技能（SKILL.md），获取该场景的标准排查步骤、推荐工具顺序与输出口径规范。仅当用户问题与技能目录中的某项技能高度匹配时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "技能标识 slug，如 pull-force-audit、yield-drop-rootcause、equipment-benchmark、shift-handover-brief",
                    },
                },
                "required": ["name"],
            },
        },
    },
]

SKILL_TOOL_NAMES = frozenset({"load_skill"})


def parse_tool_arguments(raw_args: str | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return dict(raw_args)
    text = (raw_args or "").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def build_tool_kwargs(
    name: str,
    raw_args: dict[str, Any],
    *,
    scenario: str,
    start_time: str | None,
    end_time: str | None,
    base_filters: dict[str, Any] | None,
) -> dict[str, Any]:
    """将模型传入的工具参数与当前上下文（场景、窗口、基础筛选）合并为安全的 run_tool 参数。"""
    filters = dict(base_filters or {})
    for key in ("machine", "product", "batch", "process", "line"):
        val = raw_args.get(key)
        if isinstance(val, str) and val.strip():
            filters[key] = val.strip()

    kwargs: dict[str, Any] = {
        "scenario": scenario,
        "start_time": start_time,
        "end_time": end_time,
        "filters": filters,
    }
    if name in {"get_yield_trend", "detect_trend_anomaly"}:
        grain = str(raw_args.get("grain") or "").strip().lower()
        if grain in {"day", "hour"}:
            kwargs["grain"] = grain
    elif name == "group_quality_metrics":
        group_by = str(raw_args.get("group_by") or "equipment").strip().lower()
        kwargs["group_by"] = group_by if group_by in {"equipment", "product", "batch", "process", "line"} else "equipment"
    elif name == "compare_quality_metrics":
        dim = str(raw_args.get("dimension") or "equipment").strip().lower()
        cmp_mode = str(raw_args.get("compare") or "peers").strip().lower()
        kwargs["dimension"] = dim if dim in {"equipment", "product", "batch", "process", "line"} else "equipment"
        kwargs["compare"] = cmp_mode if cmp_mode in {"peers", "previous_window"} else "peers"
    elif name == "get_batch_trace":
        batch = raw_args.get("batch")
        if isinstance(batch, str) and batch.strip():
            kwargs["batch"] = batch.strip()
    elif name == "search_quality_knowledge":
        kwargs["query"] = str(raw_args.get("query") or "").strip()
        kws = raw_args.get("keywords")
        if isinstance(kws, list):
            kwargs["keywords"] = [str(x).strip() for x in kws if str(x).strip()][:8]
    return kwargs


def compact_tool_result_for_llm(result: ToolResult, *, max_chars: int = 32000) -> str:
    """生成给 LLM 阅读的脱敏工具汇总 JSON（适配 1M 上下文，去掉图表密集点数组但保留完整统计与证据）。"""
    summary = result.llm_summary()
    # 去掉 ECharts 绘图用的密集点/柱状分箱，减少无意义坐标噪音
    summary.pop("charts", None)
    if isinstance(summary.get("series"), list):
        slim_series = []
        for s in summary["series"][:24]:
            if not isinstance(s, dict):
                continue
            slim_series.append(
                {
                    k: s[k]
                    for k in (
                        "label",
                        "n",
                        "mean",
                        "std",
                        "min",
                        "max",
                        "lsl",
                        "usl",
                        "margin_to_lsl",
                        "near_lsl_share",
                        "capability",
                        "outlier_count",
                    )
                    if k in s and s[k] is not None
                }
            )
        summary["series"] = slim_series
    if isinstance(summary.get("knowledge"), list):
        slim_kb = []
        for k in summary["knowledge"][:10]:
            if not isinstance(k, dict):
                continue
            snippet = str(k.get("snippet") or "")
            slim_kb.append(
                {
                    "title": k.get("title"),
                    "source_label": k.get("source_label"),
                    "page": k.get("page"),
                    "snippet": snippet[:1500],
                }
            )
        summary["knowledge"] = slim_kb
    if isinstance(summary.get("findings"), list):
        summary["findings"] = summary["findings"][:25]
    if isinstance(summary.get("hits"), list):
        summary["hits"] = summary["hits"][:25]

    text = json.dumps(summary, ensure_ascii=False, default=str)
    if len(text) > max_chars:
        text = text[: max_chars - 20] + "...(已截断)"
    return text
