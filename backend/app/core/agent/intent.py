"""对话意图分流：区分日常寒暄/能力咨询/闲聊与正式质量数据分析任务。"""

from __future__ import annotations

import re
from typing import Any

from app.config import get_settings
from app.core.agent.llm_client import LLMClientError, chat_completion

_PUNCT_RE = re.compile(r"[\s,，.。!！?？~～、；;：:\"'“”‘’()（）\[\]【】]+")

# 命中任意质量/生产/数据排查信号词时，视为质量分析任务（除非仅在问“你能做什么”这类泛功能介绍）
_ANALYSIS_KEYWORDS = (
    "分析",
    "质量",
    "良率",
    "合格率",
    "不合格",
    "不良",
    "异常",
    "风险",
    "拉力",
    "推力",
    "金线",
    "金球",
    "管芯",
    "焊线",
    "固晶",
    "配粉",
    "点胶",
    "胶材",
    "锡膏",
    "桥连",
    "少锡",
    "虚焊",
    "偏焊",
    "立碑",
    "机台",
    "设备",
    "产线",
    "线体",
    "工序",
    "批次",
    "批号",
    "工单",
    "条码",
    "型号",
    "产品",
    "趋势",
    "波动",
    "离群",
    "偏移",
    "规格",
    "下限",
    "上限",
    "裕量",
    "cpk",
    "ppk",
    "spc",
    "mom",
    "led",
    "smt",
    "wb",
    "pb",
    "巡检",
    "排查",
    "对比",
    "统计",
    "报告",
    "数据",
    "检验",
    "抽检",
    "超限",
    "下降",
    "升高",
    "恶化",
    "原因",
    "追溯",
    "wp100",
    "bs250",
    "bs5k",
    "force",
    "yield",
    "defect",
    "batch",
    "machine",
    "equipment",
    "查一下",
    "查下",
    "看一下",
    "看下",
    "看看",
    "最近",
    "近期",
    "昨天",
    "今天",
    "本周",
    "这周",
    "上周",
    "近一周",
    "近7天",
    "近24小时",
    "时间窗口",
    "有什么问题",
    "有啥问题",
    "正常吗",
    "表现",
    "状况",
    "sop",
    "知识库",
)

# 纯寒暄 / 礼貌用语 / 简短确认 / 连通性测试
_GREETING_EXACT = {
    "你好",
    "您好",
    "你好呀",
    "你好啊",
    "您好呀",
    "嗨",
    "哈喽",
    "哈罗",
    "喂",
    "hi",
    "hello",
    "hey",
    "yo",
    "早上好",
    "早安",
    "上午好",
    "中午好",
    "下午好",
    "晚上好",
    "晚安",
    "在吗",
    "在不在",
    "有人吗",
    "你好在吗",
    "测试",
    "test",
    "ping",
    "1",
    "123",
}

_THANKS_EXACT = {
    "谢谢",
    "谢谢你",
    "非常感谢",
    "感谢",
    "多谢",
    "辛苦了",
    "好的",
    "好滴",
    "好哒",
    "好",
    "行",
    "ok",
    "okay",
    "收到",
    "知道了",
    "明白",
    "明白了",
    "了解",
    "清楚了",
    "嗯",
    "嗯嗯",
    "哦",
    "哦哦",
    "哈哈",
    "哈哈哈",
    "再见",
    "拜拜",
    "bye",
    "byebye",
    "88",
}

_CAPABILITY_PATTERNS = (
    r"你是谁",
    r"你是什么",
    r"你是干嘛的",
    r"你是做什么的",
    r"你能做什么",
    r"你会做什么",
    r"你能干什么",
    r"你能干嘛",
    r"你能帮我做什么",
    r"你能帮我干什么",
    r"有什么功能",
    r"有哪些功能",
    r"怎么用",
    r"如何使用",
    r"介绍一下你自己",
    r"自我介绍",
    r"^help$",
    r"^帮助$",
)

_CHAT_SYSTEM_PROMPT = (
    "你是制造现场的「质量分析助手（Quality AI Copilot）」，熟悉 LED 封装（拉推力检验、配粉、过站追溯）与 SMT 演示场景的质量分析。\n"
    "当前用户只是在打招呼、询问功能或日常对话，不需要生成质量分析报告。\n"
    "请用简洁、自然、专业的中文直接回复用户（2-4 句以内）：\n"
    "1. 自然回应用户的打招呼或提问；\n"
    "2. 简明说明你可以帮忙分析近期质量状况、排查设备/产品差异、识别测量值波动与潜在风险，或追溯异常批次；\n"
    "3. 严禁编造任何检验数据、良率数字、机台名称或风险结论。"
)


def _normalize(text: str) -> str:
    return _PUNCT_RE.sub("", (text or "").strip().lower())


def _has_analysis_signal(text: str) -> bool:
    lower = (text or "").strip().lower()
    if not lower:
        return False
    return any(kw in lower for kw in _ANALYSIS_KEYWORDS)


def classify_user_intent(
    task: str,
    *,
    case_id: str | None = None,
    filters: dict[str, Any] | None = None,
    force_analysis: bool = False,
) -> tuple[str, str]:
    """返回 (mode, subtype)：mode 为 'chat' 或 'analysis'。"""
    if force_analysis or case_id:
        return "analysis", "forced"
    if filters and any(v not in (None, "", []) for v in filters.values()):
        return "analysis", "filtered"

    raw = (task or "").strip()
    # 空任务（例如直接调 API 跑默认窗口）保持原有分析行为，避免破坏兼容
    if not raw:
        return "analysis", "default"

    norm = _normalize(raw)
    if not norm:
        return "chat", "greeting"

    # 按标点/空白拆成短语，处理“好的，明白了”“你好，在吗”这类组合短句
    parts = [p for p in _PUNCT_RE.split(raw.strip().lower()) if p]

    # 1. 纯寒暄 / 礼貌回复 / 测试词
    if norm in _GREETING_EXACT or (parts and all(p in _GREETING_EXACT for p in parts)):
        return "chat", "greeting"
    if norm in _THANKS_EXACT or (parts and all(p in _THANKS_EXACT for p in parts)):
        return "chat", "thanks"

    # 2. 询问助手身份/能力/用法（如果句子里没要求马上查某批数据，就走对话介绍）
    if any(re.search(pat, norm) for pat in _CAPABILITY_PATTERNS):
        if not any(kw in raw.lower() for kw in ("分析一下", "帮我分析", "帮我查", "查一下", "看看近期", "近一周", "近24小时", "昨天", "今天")):
            return "chat", "help"

    # 3. 含有质量/生产/排查关键词 -> 走分析工作流
    if _has_analysis_signal(raw):
        return "analysis", "quality_task"

    # 4. 其他明显不含生产质量分析意图的短句/闲聊 -> 不触发 MOM 查询和整套报告
    if len(norm) <= 40:
        return "chat", "general"

    return "analysis", "quality_task"


def _default_suggestions(scenario: str) -> list[str]:
    if scenario == "smt":
        return [
            "分析近期 SMT 生产质量",
            "对比不同贴片设备的质量表现",
            "识别近期潜在质量风险",
        ]
    return [
        "分析近期生产质量",
        "识别潜在质量风险",
        "对比不同设备质量表现",
        "分析拉力、推力质量趋势",
    ]


def _fallback_chat_reply(subtype: str, scenario: str, task: str) -> str:
    scene_name = "SMT 演示" if scenario == "smt" else "LED 封装"
    if subtype == "greeting":
        return (
            f"你好！我是质量分析助手，当前已切换至「{scene_name}」场景。\n"
            "你可以直接告诉我你想查的质量问题，例如查看近期检验合格率、排查设备/产品差异、检查拉力推力是否逼近规格下限，或识别潜在过程波动。需要我现在帮你查哪一块？"
        )
    if subtype == "help":
        return (
            f"我是质量分析助手，目前支持围绕「{scene_name}」等场景的 MOM 只读质量数据进行分析，包括：\n"
            "1. 汇总指定时间窗口的检验合格率、趋势变化与不良分布；\n"
            "2. 在合格率较高时进一步分析测量值波动、离群点、规格裕量与过程能力；\n"
            "3. 对比不同机台/产品的表现，并对异常批次做有限过站与配粉追溯。\n"
            "你可以直接输入具体问题，或点击下方快捷问题开始分析。"
        )
    if subtype == "thanks":
        return "不客气！如果还需要继续排查某台设备、某个产品型号或特定时间窗口的质量表现，随时告诉我即可。"
    return (
        f"收到你的消息（「{task.strip()[:30]}」）。不过这个问题里暂时没有明确的质量分析目标，所以我没有直接拉取 MOM 数据生成报告。\n"
        f"如果你需要分析「{scene_name}」的质量数据，可以告诉我关注的时间范围、设备、产品或异常现象，或者直接点击下方推荐问题开始。"
    )


def build_chat_reply(
    *,
    scenario: str,
    task: str,
    subtype: str,
    thread_id: str,
) -> dict[str, Any]:
    """生成普通对话响应，不触发 MOM 查询、规则引擎、报告组装或风险入库。"""
    settings = get_settings()
    reply = _fallback_chat_reply(subtype, scenario, task)
    llm_used = False
    if settings.llm_api_key and settings.llm_base_url and settings.llm_model:
        scene_name = "SMT 演示" if scenario == "smt" else "LED 封装"
        try:
            text = chat_completion(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": _CHAT_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": f"当前场景：{scene_name}\n用户输入：{task}",
                    },
                ],
                temperature=0.4,
            )
            if text and text.strip():
                reply = text.strip()
                llm_used = True
        except (LLMClientError, Exception):  # noqa: BLE001
            pass

    suggestions = [] if subtype == "thanks" else _default_suggestions(scenario)
    return {
        "response_type": "chat",
        "chat_subtype": subtype,
        "thread_id": thread_id,
        "scenario": scenario,
        "task": task,
        "case_id": None,
        "reply": reply,
        "diagnosis": reply,
        "suggestions": suggestions,
        "tool_calls": [],
        "tool_names": [],
        "steps": 0,
        "stop_reason": "日常对话直接回复，未触发数据分析",
        "evidence_sufficient": True,
        "recommendations": [],
        "hypotheses": [],
        "risks": [],
        "knowledge": [],
        "categories": [],
        "llm_used": llm_used,
        "degraded": not llm_used,
        "degrade_reason": "" if llm_used else "当前未配置外部模型，使用助手内置回复。",
        "report": {},
        "coverage": None,
        "model_note": "",
        "cancelled": False,
    }


_PLACEHOLDER_TITLES = {"", "新的分析", "新对话"}
_TITLE_SYSTEM_PROMPT = (
    "你是会话标题生成助手。请根据用户问题和助手回复，提炼一个简洁、具体的中文会话标题（6～14个字）。"
    "要求：只输出标题本身，不要加引号、书名号、句号、序号、前缀或解释；聚焦具体的质量主题（如产品/工序/指标/风险）。"
)


def _fallback_title(text: str) -> str:
    clean = (text or "").strip().replace("\n", " ")
    clean = re.sub(r"\s+", " ", clean)
    if not clean:
        return "新的分析"
    return clean[:20] + ("…" if len(clean) > 20 else "")


def _is_placeholder_or_greeting_title(title: str) -> bool:
    clean = (title or "").strip()
    if clean in _PLACEHOLDER_TITLES:
        return True
    norm = _normalize(clean)
    return norm in _GREETING_EXACT or norm in _THANKS_EXACT


def summarize_conversation_title(
    *,
    user_text: str,
    assistant_text: str = "",
    scenario: str = "led",
) -> str:
    """调用 LLM 为会话提炼 6～14 字的中文标题；未配置或失败时回退为截断标题。"""
    settings = get_settings()
    fallback = _fallback_title(user_text)
    if not (settings.llm_api_key and settings.llm_base_url and settings.llm_model):
        return fallback
    scene_name = "SMT 演示" if scenario == "smt" else "LED 封装"
    try:
        raw = chat_completion(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _TITLE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"场景：{scene_name}\n用户问题：{(user_text or '').strip()[:300]}\n助手回复摘要：{(assistant_text or '').strip()[:400]}",
                },
            ],
            timeout=15.0,
            temperature=0.2,
        )
        line = (raw or "").strip().splitlines()[0].strip()
        line = re.sub(r'^[「『"“\'《【\s]+|[」』"”\'》】。.!！?？:：\s]+$', "", line)
        line = re.sub(r"^标题[:：]\s*", "", line).strip()
        if 2 <= len(line) <= 28:
            return line
        if len(line) > 28:
            return line[:24]
    except (LLMClientError, Exception):  # noqa: BLE001
        pass
    return fallback


def maybe_update_conversation_title(
    conversation_id: str | None,
    *,
    user_text: str,
    assistant_text: str = "",
    scenario: str = "led",
    response_type: str = "report",
    preferred_title: str | None = None,
    background: bool = False,
) -> str | None:
    """当会话仍是默认/寒暄/未概括的原始截断标题时，用 LLM 概括并更新标题；绝不覆盖用户手动重命名。"""
    if not conversation_id:
        return None
    raw_user = (user_text or "").strip()
    if not raw_user:
        return None
    mode, subtype = classify_user_intent(raw_user)
    if response_type == "chat" and mode == "chat" and subtype in {"greeting", "thanks"}:
        return None

    from app.db import copilot as conv_store

    conv = conv_store.get_conversation(conversation_id)
    if not conv:
        return None
    cur_title = (conv.get("title") or "").strip()
    msgs = conv.get("messages") or []
    first_user = next(((m.get("text") or "").strip() for m in msgs if m.get("role") == "user" and (m.get("text") or "").strip()), "")
    raw_auto = first_user[:28] + ("…" if len(first_user) > 28 else "") if first_user else ""
    cur_auto = raw_user[:28] + ("…" if len(raw_user) > 28 else "")

    should_update = (
        _is_placeholder_or_greeting_title(cur_title)
        or (raw_auto and cur_title == raw_auto)
        or (cur_auto and cur_title == cur_auto)
    )
    if not should_update:
        return None

    pref = (preferred_title or "").strip()
    if pref and pref != raw_user and pref not in {"质量分析报告", "LED 质量分析报告", "SMT 质量分析报告"} and 3 <= len(pref) <= 28:
        conv_store.touch_conversation(conversation_id, title=pref, scenario=scenario)
        return pref

    def _apply() -> str:
        title = summarize_conversation_title(
            user_text=raw_user,
            assistant_text=assistant_text,
            scenario=scenario,
        )
        if title and title != cur_title:
            conv_store.touch_conversation(conversation_id, title=title, scenario=scenario)
        return title

    if background:
        import threading

        threading.Thread(target=_apply, name=f"title-{conversation_id[:8]}", daemon=True).start()
        return None
    return _apply()
