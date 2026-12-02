"""从已有 DataProvider 或模拟 SMT 表装载检验记录。不编造未核实的接口。"""

from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from typing import Any, Iterator

from app.config import get_settings
from app.constants import SCENARIO_LED, SCENARIO_SMT, normalize_scenario
from app.core.providers.base import ProviderResult, get_provider
from app.timeutil import SHANGHAI, parse_utc, to_shanghai_iso, to_utc_z

REAL_PAGE_SIZE = 100
REAL_MAX_PAGES_PER_TYPE = 8  # 完整窗口扫描上限，约 1600 条，并在结果中声明可能不完整
OVERVIEW_MAX_PAGES_PER_TYPE = 3  # 工作台首屏抽样，约 600 条
PASS_TOKENS = {"OK", "PASS", "合格", "良", "PASSING", "1", "true", "TRUE"}

_record_cache: ContextVar[dict[tuple[Any, ...], ProviderResult] | None] = ContextVar(
    "quality_record_cache", default=None
)
_load_opts: ContextVar[dict[str, Any]] = ContextVar("quality_load_opts", default={})


def default_quality_window(scenario: str) -> tuple[str, str]:
    """LED 默认近 7 天，SMT 默认近 24 小时，按 Asia/Shanghai 计算后转为 UTC Z。"""
    now = datetime.now(SHANGHAI).replace(second=0, microsecond=0)
    if normalize_scenario(scenario) == SCENARIO_SMT:
        start = now - timedelta(hours=24)
    else:
        start = now - timedelta(days=7)
    return to_utc_z(start), to_utc_z(now)


@contextmanager
def record_load_scope(*, max_pages: int | None = None, cancel_event: Any = None) -> Iterator[None]:
    """同一请求内复用 load_records 结果，避免概览/分析反复分页拉取。"""
    token_cache = _record_cache.set({})
    opts = dict(_load_opts.get() or {})
    if max_pages is not None:
        opts["max_pages"] = int(max_pages)
    if cancel_event is not None:
        opts["cancel_event"] = cancel_event
    token_opts = _load_opts.set(opts)
    try:
        yield
    finally:
        _record_cache.reset(token_cache)
        _load_opts.reset(token_opts)


def current_max_pages(explicit: int | None = None) -> int:
    if explicit is not None:
        return max(1, int(explicit))
    opts = _load_opts.get() or {}
    if opts.get("max_pages") is not None:
        return max(1, int(opts["max_pages"]))
    return REAL_MAX_PAGES_PER_TYPE


def _is_pass(rec: dict[str, Any]) -> bool | None:
    result = rec.get("result")
    if result is not None and str(result).strip() != "":
        tokens = [p.strip().upper() for p in str(result).replace(";", ",").split(",") if p.strip()]
        pass_set = {x.upper() for x in PASS_TOKENS} | {"OK", "PASS"}
        fail_set = {"NG", "FAIL", "不合格", "不良", "0", "FALSE"}
        if tokens and all(token in pass_set for token in tokens):
            return True
        if tokens and any(token in fail_set for token in tokens):
            return False
    force = rec.get("force")
    mn, mx = rec.get("min_ok_value"), rec.get("max_ok_value")
    if force is not None and mn is not None and mx is not None:
        try:
            return float(mn) <= float(force) <= float(mx)
        except (TypeError, ValueError):
            return None
    return None


def _decorate_led(rec: dict[str, Any]) -> dict[str, Any]:
    passed = _is_pass(rec)
    rec = dict(rec)
    rec["passed"] = passed
    rec["inspect_time"] = rec.get("check_time")
    rec["process_name"] = rec.get("process_type_label") or rec.get("process_name")
    rec["defect_type"] = rec.get("defect_type") or rec.get("break_point") or ("超规格" if passed is False else "")
    rec["scene"] = SCENARIO_LED
    return rec


def _in_window(ts_raw: Any, start: Any, end: Any) -> bool:
    ts = parse_utc(ts_raw)
    if start:
        start_dt = parse_utc(start)
        if start_dt and ts and ts < start_dt:
            return False
        if start_dt and ts is None:
            return False
    if end:
        end_dt = parse_utc(end)
        if end_dt and ts and ts > end_dt:
            return False
    return True


def _apply_filters(records: list[dict[str, Any]], filters: dict[str, Any] | None) -> list[dict[str, Any]]:
    filters = filters or {}
    out = []
    for rec in records:
        if filters.get("process") and str(rec.get("process_name") or rec.get("process_type_label") or "") != str(filters["process"]):
            if str(rec.get("process_type") or "") != str(filters["process"]):
                continue
        if filters.get("line") and str(rec.get("line_name") or "") != str(filters["line"]):
            continue
        if filters.get("product") and str(rec.get("part_model") or "") != str(filters["product"]):
            continue
        if filters.get("machine") and str(rec.get("machine_name") or "") != str(filters["machine"]):
            continue
        if filters.get("batch") and str(rec.get("batch_no") or rec.get("material_lot") or "") != str(filters["batch"]):
            continue
        out.append(rec)
    return out


def load_smt_records(
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
) -> ProviderResult:
    settings = get_settings()
    path = settings.mock_mom_db
    gaps = [
        "SMT 无已核实的 SPI/AOI 只读接口，本结果来自明确标注的模拟 MOM 数据，不能当作现场真实 SMT 结果",
    ]
    try:
        conn = sqlite3.connect(str(path))
        conn.row_factory = sqlite3.Row
    except Exception as exc:  # noqa: BLE001
        return ProviderResult(
            records=[],
            source="mock",
            source_label="模拟 MOM（SMT 数据不具备真实接口）",
            connected=False,
            message=f"模拟 SMT 库不可用: {exc.__class__.__name__}",
            gaps=gaps + ["模拟 SMT 表未初始化"],
        )
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "smt_inspection" not in tables:
            return ProviderResult(
                records=[],
                source="mock",
                source_label="模拟 MOM（SMT 数据不具备真实接口）",
                connected=True,
                message="模拟 SMT 表不存在，数据不具备",
                gaps=gaps + ["请运行 python -m scripts.seed_quality_cases"],
            )
        rows = [dict(r) for r in conn.execute("SELECT * FROM smt_inspection ORDER BY inspect_time").fetchall()]
    finally:
        conn.close()
    records = []
    for row in rows:
        if not _in_window(row.get("inspect_time"), start_time, end_time):
            continue
        rec = dict(row)
        rec["passed"] = str(rec.get("result") or "").upper() in {"OK", "PASS"}
        rec["process_type_label"] = rec.get("process_name")
        rec["check_time"] = rec.get("inspect_time")
        rec["scene"] = SCENARIO_SMT
        if rec["passed"]:
            rec["defect_type"] = rec.get("defect_type") or ""
        records.append(rec)
    records = _apply_filters(records, filters)
    return ProviderResult(
        records=records,
        source="mock",
        source_label="模拟 MOM（SMT 无已核实真实接口，本页为演示数据）",
        connected=True,
        total=len(records),
        message="已读取模拟 SMT 检验数据",
        gaps=gaps,
        extras={
            "scene": SCENARIO_SMT,
            "truncated": False,
            "sampled": False,
            "server_time_filter": "local_mock",
            "sort_observed": "inspect_time_asc",
            "duplicates_removed": 0,
            "included_time_min_shanghai": to_shanghai_iso(records[0]["inspect_time"]) if records else None,
            "included_time_max_shanghai": to_shanghai_iso(records[-1]["inspect_time"]) if records else None,
            "window_start_shanghai": time_range_meta(start_time, end_time).get("start_shanghai"),
            "window_end_shanghai": time_range_meta(start_time, end_time).get("end_shanghai"),
        },
    )


def _plan_strided_pages(
    *,
    page1_times: list[datetime],
    reported_total: int,
    start_dt: datetime | None,
    end_dt: datetime | None,
    max_pages: int,
) -> tuple[list[int], str]:
    """当所选时间窗口跨越远超顺序分页能力时，保留最新 2 页并按步长跨时段采样剩余页，消除“7天趋势只看最后几小时”的偏差。"""
    if max_pages <= 1:
        return [], "sequential"
    total_pages = max(1, (int(reported_total or 0) + REAL_PAGE_SIZE - 1) // REAL_PAGE_SIZE)
    if total_pages <= max_pages or max_pages < 4 or not start_dt or len(page1_times) < 2:
        return list(range(2, min(total_pages, max_pages) + 1)), "sequential"

    newest = max(page1_times)
    oldest_p1 = min(page1_times)
    # 仅在明显为从新到旧排列且第 1 页尚未触及窗口起点时启用跨时段采样
    if oldest_p1 <= start_dt:
        return list(range(2, min(total_pages, max_pages) + 1)), "sequential"
    p1_span_sec = max(60.0, (newest - oldest_p1).total_seconds())
    target_end = end_dt if (end_dt and end_dt < newest) else newest
    req_span_sec = max(3600.0, (target_end - start_dt).total_seconds())
    # 估算覆盖所选窗口大约需要多少页（保守不超过总页数）
    est_pages = min(total_pages, max(max_pages, int(round(req_span_sec / p1_span_sec)) + 1))
    if est_pages <= max_pages + 1:
        return list(range(2, min(total_pages, max_pages) + 1)), "sequential"

    # 保留第 2 页紧贴最新记录，剩余 (max_pages - 2) 页在 [3..est_pages] 内均匀采样
    slots = max_pages - 2
    planned = [2]
    if slots == 1:
        planned.append(est_pages)
    else:
        for idx in range(slots):
            p = int(round(3 + idx * (est_pages - 3) / max(1, slots - 1)))
            p = max(3, min(est_pages, p))
            if p not in planned:
                planned.append(p)
    # 若因取整去重不足 max_pages-1，顺次补足
    cur = 3
    while len(planned) < max_pages - 1 and cur <= est_pages:
        if cur not in planned:
            planned.append(cur)
        cur += 1
    planned.sort()
    return planned, "time_strided"


def _fetch_led_pages(
    provider,
    *,
    ptype: int,
    filters: dict[str, Any],
    start_time: str | None,
    end_time: str | None,
    max_pages: int,
    gaps: list[str],
) -> dict[str, Any]:
    collected: list[dict[str, Any]] = []
    fetched_times: list[Any] = []
    truncated = False
    reported_total = 0
    last_message = ""
    pages_fetched = 0
    first_page_first = None
    first_page_last = None
    last_page_first = None
    last_page_last = None
    sampling_strategy = "sequential"
    cancel_event = (_load_opts.get() or {}).get("cancel_event")
    start_dt = parse_utc(start_time) if start_time else None
    end_dt = parse_utc(end_time) if end_time else None

    def _consume_page(page_no: int) -> tuple[bool, Any, list[datetime]]:
        nonlocal reported_total, last_message, pages_fetched, first_page_first, first_page_last, last_page_first, last_page_last
        result = provider.list_pull_force(
            process_type=ptype,
            wo_no=filters.get("wo_no"),
            current=page_no,
            size=REAL_PAGE_SIZE,
        )
        last_message = result.message or last_message
        if not result.connected:
            return False, result, []
        reported_total = max(reported_total, result.total or 0)
        if not result.records:
            return True, result, []
        pages_fetched += 1
        page_times = [rec.get("check_time") for rec in result.records if rec.get("check_time")]
        parsed_pts = [t for t in (parse_utc(x) for x in page_times) if t is not None]
        if page_times:
            fetched_times.extend(page_times)
            if page_no == 1:
                first_page_first, first_page_last = page_times[0], page_times[-1]
            last_page_first, last_page_last = page_times[0], page_times[-1]
        for rec in result.records:
            if not _in_window(rec.get("check_time"), start_time, end_time):
                continue
            collected.append(_decorate_led(rec))
        return True, result, parsed_pts

    if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
        return {
            "ok": True,
            "records": [],
            "truncated": True,
            "reported_total": 0,
            "last_message": "任务已取消，已停止分页拉取",
            "pages_fetched": 0,
            "fetched_times": [],
            "first_page_first": None,
            "first_page_last": None,
            "last_page_first": None,
            "last_page_last": None,
            "sampling_strategy": "sequential",
        }

    ok1, res1, p1_parsed = _consume_page(1)
    if not ok1:
        return {"ok": False, "result": res1, "gaps": list(res1.gaps or []) + gaps}
    if res1.records and len(res1.records) >= REAL_PAGE_SIZE and max_pages > 1:
        next_pages, sampling_strategy = _plan_strided_pages(
            page1_times=p1_parsed,
            reported_total=reported_total,
            start_dt=start_dt,
            end_dt=end_dt,
            max_pages=max_pages,
        )
        if sampling_strategy == "time_strided":
            truncated = True
        for idx, page in enumerate(next_pages):
            if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                truncated = True
                last_message = "任务已取消，已停止分页拉取"
                break
            ok_p, res_p, pts = _consume_page(page)
            if not ok_p:
                return {"ok": False, "result": res_p, "gaps": list(res_p.gaps or []) + gaps}
            if not res_p.records or len(res_p.records) < REAL_PAGE_SIZE:
                break
            # 顺序从新到旧翻页时，若整页最新时间已早于所选窗口起点，提前停止节省请求
            if sampling_strategy == "sequential" and start_dt and pts and max(pts) < start_dt:
                break
            if idx == len(next_pages) - 1:
                truncated = True
    return {
        "ok": True,
        "records": collected,
        "truncated": truncated,
        "reported_total": reported_total,
        "last_message": last_message,
        "pages_fetched": pages_fetched,
        "fetched_times": fetched_times,
        "first_page_first": first_page_first,
        "first_page_last": first_page_last,
        "last_page_first": last_page_first,
        "last_page_last": last_page_last,
        "sampling_strategy": sampling_strategy,
    }


def load_led_records(
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
    max_pages: int | None = None,
) -> ProviderResult:
    provider = provider or get_provider()
    settings = get_settings()
    filters = filters or {}
    max_pages = current_max_pages(max_pages)
    process_type = None
    if filters.get("process") in (1, 2, "1", "2"):
        process_type = int(filters["process"])
    elif filters.get("process") in {"WB 焊线", "焊线"}:
        process_type = 1
    elif filters.get("process") in {"PB 固晶", "固晶"}:
        process_type = 2

    gaps = [
        "未找到独立的组件良率分析 / GetFGYieldRate 接口，LED 合格率由拉力/推力检验记录推导",
        "现场未做焊线/固晶机台数采，本结果不是「机台设定值→质量」分析",
    ]
    if provider.source == "mock":
        result = provider.list_pull_force(
            process_type=process_type,
            wo_no=filters.get("wo_no"),
            barcode=None,
            test_type=None,
            current=1,
            size=20000,
            start_time=start_time,
            end_time=end_time,
        )
        records = [_decorate_led(r) for r in result.records]
        records = _apply_filters(records, {k: v for k, v in filters.items() if k != "process" or process_type is None})
        return ProviderResult(
            records=records,
            source=result.source,
            source_label=result.source_label,
            connected=result.connected,
            total=len(records),
            message=result.message or "已读取模拟 LED 检验数据",
            gaps=list(result.gaps or []) + gaps,
            extras={"scene": SCENARIO_LED, "truncated": False, "sampled": False},
        )

    # 真实模式：接口未核实时间窗口参数，分页拉取后在本地筛选，并声明可能不完整。
    types = (process_type,) if process_type in (1, 2) else (1, 2)
    collected: list[dict[str, Any]] = []
    truncated = False
    reported_total = 0
    last_message = ""
    pages_by_type: dict[int, int] = {}

    def _run(ptype: int) -> dict[str, Any]:
        return _fetch_led_pages(
            provider,
            ptype=ptype,
            filters=filters,
            start_time=start_time,
            end_time=end_time,
            max_pages=max_pages,
            gaps=gaps,
        )

    # 两个工序类型并行，页内仍顺序拉取；并发上限 2。
    if len(types) == 1:
        parts = {types[0]: _run(types[0])}
    else:
        parts = {}
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="led-pages") as pool:
            futures = {pool.submit(_run, ptype): ptype for ptype in types}
            for fut, ptype in futures.items():
                parts[ptype] = fut.result()

    for ptype in types:
        part = parts[ptype]
        if not part.get("ok"):
            result = part["result"]
            return ProviderResult(
                records=[],
                source=provider.source,
                source_label=provider.source_label,
                connected=False,
                message=result.message,
                gaps=part.get("gaps") or (list(result.gaps or []) + gaps),
                extras={"scene": SCENARIO_LED, "truncated": False, "sampled": False},
            )
        collected.extend(part.get("records") or [])
        truncated = truncated or bool(part.get("truncated"))
        reported_total = max(reported_total, int(part.get("reported_total") or 0))
        last_message = part.get("last_message") or last_message
        pages_by_type[ptype] = int(part.get("pages_fetched") or 0)

    records = _apply_filters(collected, {k: v for k, v in filters.items() if k != "process" or process_type is None})
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    duplicates_removed = 0
    for rec in records:
        key = str(rec.get("id") or rec.get("object_id") or "")
        if key and key in seen:
            duplicates_removed += 1
            continue
        if key:
            seen.add(key)
        deduped.append(rec)
    records = deduped

    fetched_times: list[Any] = []
    for part in parts.values():
        fetched_times.extend(part.get("fetched_times") or [])
    fetched_parsed = [t for t in (parse_utc(x) for x in fetched_times) if t is not None]
    included_parsed = [t for t in (parse_utc(r.get("check_time")) for r in records) if t is not None]
    window_meta = time_range_meta(start_time, end_time)
    sort_observed = "unknown"
    # 若连续页的首条时间递减，观察为从新到旧（已在真实接口核实过该形态，仍按当次结果记录）
    desc_hints = 0
    asc_hints = 0
    for part in parts.values():
        a, b = part.get("first_page_first"), part.get("last_page_last") or part.get("first_page_last")
        ta, tb = parse_utc(a), parse_utc(b)
        if ta and tb:
            if ta >= tb:
                desc_hints += 1
            if ta <= tb:
                asc_hints += 1
    if desc_hints and not (asc_hints and not desc_hints):
        if desc_hints >= asc_hints:
            sort_observed = "check_time_desc"
    elif asc_hints and not desc_hints:
        sort_observed = "check_time_asc"

    window_start_dt = parse_utc(start_time)
    oldest_fetched = min(fetched_parsed) if fetched_parsed else None
    if not truncated and oldest_fetched and window_start_dt and oldest_fetched <= window_start_dt and sort_observed == "check_time_desc":
        sampled = False
    else:
        sampled = truncated or (max_pages < REAL_MAX_PAGES_PER_TYPE and reported_total > max_pages * REAL_PAGE_SIZE * len(types))
        if sort_observed == "check_time_desc" and oldest_fetched and window_start_dt and oldest_fetched > window_start_dt:
            truncated = True
            sampled = True

    included_min = min(included_parsed) if included_parsed else None
    included_max = max(included_parsed) if included_parsed else None
    fetched_min = min(fetched_parsed) if fetched_parsed else None
    fetched_max = max(fetched_parsed) if fetched_parsed else None
    window_end_dt = parse_utc(end_time)
    requested_hours = (
        round((window_end_dt - window_start_dt).total_seconds() / 3600.0, 1)
        if (window_start_dt and window_end_dt and window_end_dt > window_start_dt)
        else None
    )
    covered_hours = (
        round((included_max - included_min).total_seconds() / 3600.0, 1)
        if (included_min and included_max and included_max >= included_min)
        else 0.0
    )
    time_coverage_ratio = (
        round(min(1.0, covered_hours / requested_hours), 3)
        if (requested_hours and requested_hours > 0 and included_min and included_max)
        else None
    )
    used_strided = any(part.get("sampling_strategy") == "time_strided" for part in parts.values())
    sampling_strategy = "time_strided" if used_strided else "sequential"

    if truncated or sampled:
        strat_note = "已采用跨时段均匀分页抽样覆盖所选窗口" if used_strided else "已按最近记录顺序分页后在本地筛选"
        ratio_note = f"（实际时间跨度约占所选窗口 {round(time_coverage_ratio * 100)}%）" if time_coverage_ratio is not None else ""
        gaps.append(
            f"统计可能不完整 / 部分数据：{strat_note}{ratio_note}。"
            f"本次最多 {max_pages} 页/工序，接口声明总量约 {reported_total}，本窗口实际纳入 {len(records)} 条。"
            "不能把该样本统计直接推广为整段窗口全量结果。"
        )
    else:
        gaps.append("真实拉力列表的时间筛选在本地完成（请求体未传未核实的时间字段）；本次已拉完全部分页。")
    if duplicates_removed:
        gaps.append(f"已去除重复检验记录 {duplicates_removed} 条")
    if settings.is_real:
        gaps.append("当前模型若被同时使用，仍是模拟数据训练产物，不能当作产线正式精度")
    return ProviderResult(
        records=records,
        source=provider.source,
        source_label=provider.source_label,
        connected=True,
        total=len(records),
        message=last_message or "已读取真实 LED 检验数据（本地时间筛选）",
        gaps=gaps,
        extras={
            "scene": SCENARIO_LED,
            "truncated": truncated,
            "sampled": sampled,
            "sampling_strategy": sampling_strategy,
            "requested_hours": requested_hours,
            "covered_hours": covered_hours,
            "time_coverage_ratio": time_coverage_ratio,
            "reported_total": reported_total,
            "pages_per_type": max_pages,
            "pages_by_type": pages_by_type,
            "server_time_filter": "unverified_not_used",
            "sort_observed": sort_observed,
            "duplicates_removed": duplicates_removed,
            "included_time_min": included_min.strftime("%Y-%m-%dT%H:%M:%SZ") if included_min else None,
            "included_time_max": included_max.strftime("%Y-%m-%dT%H:%M:%SZ") if included_max else None,
            "included_time_min_shanghai": to_shanghai_iso(included_min) if included_min else None,
            "included_time_max_shanghai": to_shanghai_iso(included_max) if included_max else None,
            "fetched_time_min": fetched_min.strftime("%Y-%m-%dT%H:%M:%SZ") if fetched_min else None,
            "fetched_time_max": fetched_max.strftime("%Y-%m-%dT%H:%M:%SZ") if fetched_max else None,
            "window_start_shanghai": window_meta.get("start_shanghai"),
            "window_end_shanghai": window_meta.get("end_shanghai"),
        },
    )


def _cache_key(
    scenario: str,
    start_time: str | None,
    end_time: str | None,
    filters: dict[str, Any] | None,
    provider: Any,
    max_pages: int | None,
) -> tuple[Any, ...]:
    return (
        scenario,
        start_time or "",
        end_time or "",
        json.dumps(filters or {}, sort_keys=True, default=str, ensure_ascii=False),
        getattr(provider, "source", None) if provider is not None else None,
        id(provider) if provider is not None else None,
        current_max_pages(max_pages),
    )


def load_records(
    scenario: str,
    *,
    start_time: str | None = None,
    end_time: str | None = None,
    filters: dict[str, Any] | None = None,
    provider=None,
    max_pages: int | None = None,
) -> ProviderResult:
    scenario = normalize_scenario(scenario)
    cache = _record_cache.get()
    key = _cache_key(scenario, start_time, end_time, filters, provider, max_pages)
    if cache is not None and key in cache:
        return cache[key]
    if scenario == SCENARIO_SMT:
        result = load_smt_records(start_time=start_time, end_time=end_time, filters=filters)
    elif scenario == SCENARIO_LED:
        result = load_led_records(
            start_time=start_time,
            end_time=end_time,
            filters=filters,
            provider=provider,
            max_pages=max_pages,
        )
    else:
        result = ProviderResult(
            records=[],
            source="unknown",
            source_label="未知场景",
            connected=False,
            message=f"不支持的分析场景: {scenario}",
            gaps=["未知场景"],
        )
    if cache is not None:
        cache[key] = result
    return result


def time_range_meta(start_time: str | None, end_time: str | None) -> dict[str, Any]:
    return {
        "start": start_time,
        "end": end_time,
        "start_shanghai": to_shanghai_iso(start_time) if start_time else None,
        "end_shanghai": to_shanghai_iso(end_time) if end_time else None,
    }


def provider_for(*, case_id: str | None = None, force_mock: bool = False):
    """演示案例始终读取模拟库，并在结果中标明来源，不是悄悄用 mock 冒充真实。"""
    if case_id or force_mock:
        from app.core.providers.mock_mom import MockMOMProvider
        return MockMOMProvider(get_settings())
    return get_provider()
