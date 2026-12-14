"""自动质量巡检：执行计划、时间窗口、状态分层与文案。不含消息推送。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.timeutil import SHANGHAI, to_shanghai_iso, to_utc_z

TIMEZONE_NAME = "Asia/Shanghai"

WEEKDAY_ORDER = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_LABELS = {
    "mon": "周一",
    "tue": "周二",
    "wed": "周三",
    "thu": "周四",
    "fri": "周五",
    "sat": "周六",
    "sun": "周日",
}
WINDOW_LABELS = {
    "24h": "最近 24 小时",
    "1d": "最近 24 小时",
    "7d": "最近 7 天",
    "week": "最近 7 天",
    "30d": "最近 30 天",
    "month": "最近 30 天",
}

RUN_STATUS_CANON = {
    "pending": "pending",
    "queued": "pending",
    "waiting": "pending",
    "running": "running",
    "succeeded": "succeeded",
    "completed": "succeeded",
    "success": "succeeded",
    "failed": "failed",
    "error": "failed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}
RUN_STATUS_LABEL = {
    "pending": "等待执行",
    "running": "执行中",
    "succeeded": "执行成功",
    "failed": "执行失败",
    "cancelled": "已取消",
}
RISK_RESULT_LABEL = {
    "no_new": "未发现新增风险",
    "no_new_risk": "未发现新增风险",
    "new_found": "发现新增风险",
    "worsened": "已有风险恶化",
    "insufficient": "数据不足，暂无法判断",
}
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}
NOTIFY_POLICY_LABEL = {
    "new_or_worsened": "仅在发现新增风险或已有风险恶化时提醒",
    "none": "不产生提醒",
}


def parse_run_time(value: str | None) -> tuple[int, int]:
    text = (value or "08:00").strip()
    try:
        hour_s, minute_s = text.split(":", 1)
        hour = max(0, min(23, int(hour_s)))
        minute = max(0, min(59, int(minute_s)))
        return hour, minute
    except (TypeError, ValueError):
        return 8, 0


def format_run_time(value: str | None) -> str:
    hour, minute = parse_run_time(value)
    return f"{hour:02d}:{minute:02d}"


def parse_weekdays(value: Any) -> list[str]:
    raw = value
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raw = []
        elif text.startswith("["):
            import json

            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                raw = [p.strip() for p in text.split(",") if p.strip()]
        else:
            raw = [p.strip() for p in text.split(",") if p.strip()]
    if not raw:
        return ["mon"]
    mapped: list[str] = []
    aliases = {
        "0": "mon",
        "1": "tue",
        "2": "wed",
        "3": "thu",
        "4": "fri",
        "5": "sat",
        "6": "sun",
        "monday": "mon",
        "tuesday": "tue",
        "wednesday": "wed",
        "thursday": "thu",
        "friday": "fri",
        "saturday": "sat",
        "sunday": "sun",
        "周一": "mon",
        "周二": "tue",
        "周三": "wed",
        "周四": "thu",
        "周五": "fri",
        "周六": "sat",
        "周日": "sun",
    }
    for item in raw:
        key = str(item).strip().lower()
        key = aliases.get(key, key)
        if key in WEEKDAY_LABELS and key not in mapped:
            mapped.append(key)
    return [d for d in WEEKDAY_ORDER if d in mapped] or ["mon"]


def window_spec_of(task: dict[str, Any]) -> str:
    return (task.get("window_spec") or "7d").strip().lower()


def window_label(task: dict[str, Any] | str) -> str:
    spec = window_spec_of(task) if isinstance(task, dict) else (task or "").strip().lower()
    if spec in WINDOW_LABELS:
        return WINDOW_LABELS[spec]
    if isinstance(task, dict) and (task.get("start_time") or task.get("end_time")):
        return "指定时间范围"
    return "最近 7 天"


def compute_window(task: dict[str, Any], *, now: datetime | None = None) -> tuple[str | None, str | None]:
    """每次执行按相对范围重新计算，不沿用创建时冻结的绝对窗口。"""
    spec = window_spec_of(task)
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    end = moment.astimezone(timezone.utc).replace(second=0, microsecond=0)
    start = None
    if spec in {"24h", "1d"}:
        start = end - timedelta(hours=24)
    elif spec in {"7d", "week"}:
        start = end - timedelta(days=7)
    elif spec in {"30d", "month"}:
        start = end - timedelta(days=30)
    if start is not None:
        return to_utc_z(start), to_utc_z(end)
    return task.get("start_time"), task.get("end_time")


def frequency_of(task: dict[str, Any]) -> str:
    freq = (task.get("frequency") or "daily").strip().lower()
    if freq == "hourly":
        return "interval"
    return freq or "daily"


def interval_hours_of(task: dict[str, Any]) -> int:
    freq = (task.get("frequency") or "").strip().lower()
    raw = task.get("interval_hours")
    if raw is None and freq == "hourly":
        return 1
    try:
        hours = int(raw or 1)
    except (TypeError, ValueError):
        hours = 1
    return max(1, min(168, hours))


def trigger_for(task: dict[str, Any]):
    tz = ZoneInfo((task.get("timezone") or TIMEZONE_NAME).strip() or TIMEZONE_NAME)
    freq = frequency_of(task)
    hour, minute = parse_run_time(task.get("run_time"))
    if freq == "interval":
        return IntervalTrigger(hours=interval_hours_of(task), timezone=tz)
    if freq == "weekly":
        days = ",".join(parse_weekdays(task.get("weekdays")))
        return CronTrigger(day_of_week=days, hour=hour, minute=minute, timezone=tz)
    if freq.startswith("cron:"):
        expr = freq.split(":", 1)[1].strip()
        return CronTrigger.from_crontab(expr, timezone=tz)
    return CronTrigger(hour=hour, minute=minute, timezone=tz)


def compute_next_run(task: dict[str, Any], *, now: datetime | None = None) -> datetime | None:
    if not task.get("enabled", True):
        return None
    tz = ZoneInfo((task.get("timezone") or TIMEZONE_NAME).strip() or TIMEZONE_NAME)
    moment = now or datetime.now(tz)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=tz)
    else:
        moment = moment.astimezone(tz)
    if frequency_of(task) == "interval":
        return moment + timedelta(hours=interval_hours_of(task))
    trigger = trigger_for(task)
    nxt = trigger.get_next_fire_time(None, moment)
    return nxt


def next_run_iso(task: dict[str, Any], *, now: datetime | None = None) -> str | None:
    nxt = compute_next_run(task, now=now)
    if nxt is None:
        return None
    return to_utc_z(nxt)


def schedule_label(task: dict[str, Any]) -> str:
    freq = frequency_of(task)
    clock = format_run_time(task.get("run_time"))
    if freq == "interval":
        hours = interval_hours_of(task)
        return "每隔 1 小时" if hours == 1 else f"每隔 {hours} 小时"
    if freq == "weekly":
        days = "、".join(WEEKDAY_LABELS[d] for d in parse_weekdays(task.get("weekdays")))
        return f"每周{days} {clock}"
    if freq.startswith("cron:"):
        return "按自定义周期"
    return f"每天 {clock}"


def scene_label(scenario: str | None) -> str:
    if (scenario or "").strip().lower() == "smt":
        return "SMT 演示"
    return "LED 封装"


def task_status_label(enabled: Any) -> str:
    return "已启用" if enabled else "已暂停"


def canonicalize_run_status(status: str | None) -> str:
    return RUN_STATUS_CANON.get((status or "").strip().lower(), "pending")


def run_status_label(status: str | None) -> str:
    return RUN_STATUS_LABEL.get(canonicalize_run_status(status), "等待执行")


def trigger_label(trigger: str | None) -> str:
    if (trigger or "").strip().lower() in {"manual", "retry"}:
        return "手动"
    return "定时"


def risk_result_label(code: str | None) -> str:
    return RISK_RESULT_LABEL.get(code or "", code or "—")


def notify_policy_of(task: dict[str, Any]) -> str:
    policy = (task.get("notify_policy") or "new_or_worsened").strip()
    return policy if policy in NOTIFY_POLICY_LABEL else "new_or_worsened"


def notify_note(policy: str | None = "new_or_worsened") -> str:
    if policy == "none":
        return "不产生提醒。风险仍可在站内风险事件中查看。"
    return "发现新增风险或已有风险恶化时，将写入站内风险事件。当前尚未开通消息推送。"


def plan_summary(task: dict[str, Any], *, now: datetime | None = None) -> str:
    nxt = compute_next_run({**task, "enabled": True}, now=now)
    nxt_text = to_shanghai_iso(nxt) if nxt else "—"
    return (
        f"{schedule_label(task)}执行，分析{window_label(task)}的数据。"
        f"预计下次执行：{nxt_text}（{TIMEZONE_NAME}）。"
        f"{notify_note(notify_policy_of(task))}"
    )


def classify_risk_result(
    *,
    coverage: dict[str, Any] | None,
    new_count: int,
    worsened_count: int,
    insufficient: bool = False,
) -> str:
    cov_class = str((coverage or {}).get("class") or "").lower()
    cov_label = str((coverage or {}).get("label") or "")
    data_gap = insufficient or cov_class in {"unavailable", "insufficient", "empty"} or "暂无法判断" in cov_label or "数据不足" in cov_label
    if data_gap and new_count <= 0 and worsened_count <= 0:
        return "insufficient"
    if new_count > 0:
        return "new_found"
    if worsened_count > 0:
        return "worsened"
    return "no_new"


def duration_ms(started_at: str | None, finished_at: str | None) -> int | None:
    from app.timeutil import parse_utc

    a = parse_utc(started_at)
    b = parse_utc(finished_at)
    if not a or not b:
        return None
    return max(0, int((b - a).total_seconds() * 1000))


def format_duration(ms: int | None) -> str | None:
    if ms is None:
        return None
    seconds = max(0, int(round(ms / 1000)))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, rem = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {rem} 秒" if rem else f"{minutes} 分钟"
    hours, rem_m = divmod(minutes, 60)
    return f"{hours} 小时 {rem_m} 分"


def humanize_error(error: str | None, *, fallback: str = "分析失败，请稍后重试。") -> str | None:
    if not error:
        return None
    text = str(error).strip()
    mapping = {
        "TimeoutError": "分析超时，请稍后重试。",
        "ConnectError": "无法连接分析服务，请稍后重试。",
        "ConnectionError": "无法连接分析服务，请稍后重试。",
        "HTTPStatusError": "数据服务返回异常，请稍后重试。",
        "ValueError": "任务配置或数据范围无效，请检查后重试。",
    }
    if text in mapping:
        return mapping[text]
    if text.startswith("分析失败") or "请" in text or "失败" in text:
        return text
    if text.isidentifier() or (text and text[0].isupper() and " " not in text and len(text) < 40):
        return f"分析失败：{text}。请稍后重试。"
    return text or fallback
