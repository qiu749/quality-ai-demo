"""真实 MOM 推拉力数据只读拉取、脱敏缓存与物理/因果特征工程。

硬性约束：
- 仅调用只读接口，绝不写 MOM；
- 本地缓存仅保留脱敏特征字段，不落盘 barcode/条码/账号密码；
- 所有滞后与滚动特征严格按时间因果计算（只使用当前时间点之前的历史），杜绝数据泄漏。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.config import get_settings
from app.core.providers.base import get_provider

CHECK_ITEMS = ("WP100g", "BS250G", "BS5KG")
CHECK_ITEM_LABELS = {
    "WP100g": "金线拉力 (WP100g)",
    "BS250G": "金球推力 (BS250G)",
    "BS5KG": "固晶推力 (BS5KG)",
}

# 安全保留字段（剔除 barcode / sn 等敏感条码）
_SAFE_KEEP_FIELDS = (
    "id",
    "check_time",
    "check_item",
    "check_method",
    "force",
    "force_values",
    "min_ok_value",
    "max_ok_value",
    "test_standard",
    "result",
    "part_model",
    "part_no",
    "product_spec",
    "machine_name",
    "produce_desc",
    "wire_spec",
    "oven_desc",
    "batch_no",
    "wo_no",
)


def parse_force_values(raw: Any) -> list[float]:
    if isinstance(raw, list):
        out: list[float] = []
        for x in raw:
            try:
                v = float(x)
                if np.isfinite(v):
                    out.append(v)
            except (TypeError, ValueError):
                continue
        return out
    if isinstance(raw, str):
        return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", raw)]
    return []


UNKNOWN_EQUIP = "UNKNOWN"
_MISSING_TEXT_TOKENS = frozenset(
    {"", "nan", "none", "null", "na", "<na>", "n/a", "nat", "nil", "undefined", "-", "—"}
)
_EQUIP_HISTORY_COLS = (
    "eq_prev_force",
    "eq_prev_f_min",
    "eq_prev_f_std",
    "eq_prev_margin",
    "eq_r5_force",
    "eq_r10_force",
    "eq_r5_f_min",
    "eq_r5_min_low",
    "eq_r5_std",
    "eq_r5_margin",
    "eq_delta_force",
    "eq_ewma_f_min",
    "eq_ewma_margin",
    "eq_hours_since_prev",
)


def _is_missing_value(val: Any) -> bool:
    """判定 None / NaN / pd.NA / 空字符串及常见序列化空占位符。"""
    if val is None:
        return True
    if isinstance(val, (float, np.floating)):
        return math.isnan(float(val))
    try:
        na_flag = pd.isna(val)
        if isinstance(na_flag, (bool, np.bool_)) and bool(na_flag):
            return True
    except (TypeError, ValueError):
        pass
    s = str(val).strip()
    return s.lower() in _MISSING_TEXT_TOKENS


def _clean_text_token(val: Any) -> str:
    if _is_missing_value(val):
        return ""
    return str(val).strip()


def is_known_equip(equip_id: Any) -> bool:
    token = _clean_text_token(equip_id)
    return bool(token) and token.upper() != UNKNOWN_EQUIP


def parse_wire_diameter_um(raw: Any) -> float:
    """从 wire_spec（如 HA6(Ф25μm)-1000m、JC204C(Φ18μm*1000m)、YF-G1-23）提取真实线径(μm)。"""
    s = _clean_text_token(raw)
    if not s:
        return float("nan")
    m = re.search(r"[ФΦφ]\s*(\d+(?:\.\d+)?)\s*(?:μm|um)?", s, re.I)
    if m:
        return float(m.group(1))
    m2 = re.search(r"-(\d{2})(?:\(|-|$|\s|（)", s)
    if m2:
        val = float(m2.group(1))
        if 15.0 <= val <= 50.0:
            return val
    return float("nan")


def parse_wire_family(raw: Any) -> str:
    s = _clean_text_token(raw)
    if not s:
        return "NONE"
    m = re.match(r"([A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)", s)
    return m.group(1).upper() if m else s[:12].upper()


def parse_package_geometry(part_model: Any) -> tuple[str, str, float, float, float]:
    """从产品型号（如 FM-4012WS-...、FM-P3528WNS-...、FM-DP7020WS-...）解析系列与封装尺寸(mm / mm²)。"""
    s_clean = _clean_text_token(part_model)
    if not s_clean:
        return "UNKNOWN", "UNKNOWN", float("nan"), float("nan"), float("nan")
    s = s_clean.upper()
    series = s.split("-", 1)[0][:8] if "-" in s else s[:4]
    # 匹配常见 4 位 LED 封装尺寸编码（如 1608, 1808, 2835, 3014, 3030, 3528, 4012, 5050, 7020）
    # 位于型号前半段（前两段内），避免误匹配尾部批次数字
    head = "-".join(s.split("-")[:2])
    m = re.search(r"(?<!\d)([1-9]\d)([0-5]\d)(?!\d)", head)
    if m:
        l_mm = int(m.group(1)) / 10.0
        w_mm = int(m.group(2)) / 10.0
        if 0.6 <= l_mm <= 9.0 and 0.4 <= w_mm <= 9.0:
            code = f"{m.group(1)}{m.group(2)}"
            return series, code, l_mm, w_mm, round(l_mm * w_mm, 2)
    return series, "OTHER", float("nan"), float("nan"), float("nan")


def normalize_primary_equip(machine_name: Any, produce_desc: Any) -> str:
    """统一主设备标识：优先有效 machine_name，缺失(None/NaN/pd.NA/空串)时回退 produce_desc 首个有效工位。"""
    m = _clean_text_token(machine_name)
    if m and m.upper() != UNKNOWN_EQUIP:
        return m
    p = _clean_text_token(produce_desc)
    if not p:
        return UNKNOWN_EQUIP
    # 多机位分隔列表如 "G20#,G13#," 或 "nan, G20#，G13#" 取首个有效工位
    for raw_seg in re.split(r"[,，;；]+", p):
        seg = _clean_text_token(raw_seg)
        if seg and seg.upper() != UNKNOWN_EQUIP:
            return seg
    return UNKNOWN_EQUIP


def parse_spec_lower_limit(test_standard: Any, min_ok_value: Any) -> float:
    """优先从更精细的 test_standard 提取真实规格下限，缺失时回退 min_ok_value。"""
    if test_standard:
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(test_standard))]
        pos = [v for v in nums if v > 0]
        if pos:
            return float(min(pos))
    try:
        v = float(min_ok_value)
        if np.isfinite(v) and v > 0:
            return v
    except (TypeError, ValueError):
        pass
    return float("nan")


def sanitize_record(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: rec.get(k) for k in _SAFE_KEEP_FIELDS}


def ml_cache_dir() -> Path:
    d = Path(get_settings().data_dir) / "ml_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def snapshot_path() -> Path:
    return ml_cache_dir() / "real_pull_force_snapshot.json"


_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.I)
_IP_PORT_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
_SENSITIVE_ERROR_RE = re.compile(
    r"(?:"
    r"\b(?:authorization|proxy-authorization|set-cookie|cookie|bearer|basic)\b"
    r"|\b(?:password|passwd|pwd|token|access[_-]?token|refresh[_-]?token|id[_-]?token|secret|client[_-]?secret|api[_-]?key|x-api-key|x-auth-token|session[_-]?id|qai_session|credential|private[_-]?key|account)\b"
    r")",
    re.I,
)


def sanitize_error_message(exc: Any, *, fallback: str = "上游数据源访问异常") -> str:
    """脱敏异常文本；若命中疑似认证字段、密钥或 Cookie 则直接返回通用安全提示，绝不透传秘密。"""
    if exc is None:
        return fallback
    name = exc.__class__.__name__ if isinstance(exc, BaseException) else ""
    raw = str(exc).strip()
    if name in {"TimeoutError", "ReadTimeout", "ConnectTimeout", "TimeoutException"}:
        return "上游数据源连接超时"
    if name in {"ConnectError", "ConnectionError", "ConnectionRefusedError"}:
        return "无法连接上游数据源"
    if not raw:
        return fallback
    if _SENSITIVE_ERROR_RE.search(raw):
        return "上游数据源认证或连接异常（已隐藏敏感明细）"
    cleaned = _URL_RE.sub("[内部地址]", raw)
    cleaned = _IP_PORT_RE.sub("[内部节点]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > 120:
        cleaned = cleaned[:117] + "..."
    return cleaned or fallback


def _is_complete_snapshot(snap: dict[str, Any] | None) -> bool:
    if not isinstance(snap, dict) or not (snap.get("records") or []):
        return False
    if snap.get("complete") is False or snap.get("partial") is True or snap.get("incomplete") is True:
        return False
    if snap.get("fetch_errors") or snap.get("missing_processes"):
        return False
    return True


def fetch_real_mom_snapshot(
    *,
    pages_per_process: int = 35,
    pb_pages: int | None = None,
    page_size: int = 100,
    provider=None,
    save_cache: bool = True,
) -> dict[str, Any]:
    """从真实 MOM 只读拉取焊线(1)与固晶(2)历史记录，去重脱敏后缓存至本地。
    若任一工序连接中断或返回空数据，明确标注缺失工序且不覆盖已有的完整缓存。
    """
    settings = get_settings()
    prov = provider or get_provider(settings)
    if getattr(prov, "source", settings.source_code) != "real" and provider is None:
        raise RuntimeError("当前 DATA_SOURCE 不是 real，无法拉取真实 MOM 训练样本")

    seen: set[str] = set()
    records: list[dict[str, Any]] = []
    totals: dict[str, int] = {}
    process_counts: dict[str, int] = {"WB": 0, "PB": 0}
    fetched_processes: list[str] = []
    missing_processes: list[str] = []
    fetch_errors: list[str] = []
    wb_limit = max(1, int(pages_per_process))
    pb_limit = max(1, int(pb_pages if pb_pages is not None else max(pages_per_process, 55)))

    for ptype, label, max_p in ((1, "WB", wb_limit), (2, "PB", pb_limit)):
        proc_ok = True
        for page in range(1, max_p + 1):
            try:
                res = prov.list_pull_force(process_type=ptype, current=page, size=page_size)
            except Exception as exc:  # noqa: BLE001
                proc_ok = False
                fetch_errors.append(f"{label} 第 {page} 页拉取异常：{sanitize_error_message(exc)}")
                break
            if not res.connected:
                proc_ok = False
                fetch_errors.append(f"{label} 第 {page} 页连接失败：{sanitize_error_message(res.message or '无法连接真实 MOM')}")
                break
            if page == 1:
                fetched_processes.append(label)
                totals[label] = int(res.total or len(res.records))
            if not res.records:
                break
            for rec in res.records:
                rid = str(rec.get("id") or "")
                if rid and rid in seen:
                    continue
                if rid:
                    seen.add(rid)
                records.append(sanitize_record(rec))
                process_counts[label] += 1
            if len(res.records) < page_size:
                break
        if (not proc_ok) or process_counts[label] == 0:
            missing_processes.append(label)
            if proc_ok and process_counts[label] == 0:
                fetch_errors.append(f"{label} 工序返回空记录")

    if not records and fetch_errors:
        raise RuntimeError(fetch_errors[0])

    is_complete = len(fetch_errors) == 0 and len(missing_processes) == 0 and len(fetched_processes) == 2
    cache_preserved = False
    if save_cache and records:
        existing = load_cached_snapshot()
        if (not is_complete) and _is_complete_snapshot(existing):
            cache_preserved = True
        else:
            payload_to_save = {
                "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "source": getattr(prov, "source", "real"),
                "source_label": getattr(prov, "source_label", "真实 MOM（只读）"),
                "reported_totals": totals,
                "process_counts": process_counts,
                "fetched_processes": fetched_processes,
                "missing_processes": missing_processes,
                "fetch_errors": fetch_errors,
                "complete": is_complete,
                "partial": not is_complete,
                "record_count": len(records),
                "records": records,
            }
            snapshot_path().write_text(json.dumps(payload_to_save, ensure_ascii=False), encoding="utf-8")

    return {
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": getattr(prov, "source", "real"),
        "source_label": getattr(prov, "source_label", "真实 MOM（只读）"),
        "reported_totals": totals,
        "process_counts": process_counts,
        "fetched_processes": fetched_processes,
        "missing_processes": missing_processes,
        "fetch_errors": fetch_errors,
        "complete": is_complete,
        "partial": not is_complete,
        "cache_preserved": cache_preserved,
        "record_count": len(records),
        "records": records,
    }


def load_cached_snapshot() -> dict[str, Any] | None:
    p = snapshot_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def build_feature_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """将原始 MOM 记录构造成严格时间排序 + 物理特征 + 因果滞后特征的 DataFrame。"""
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records)
    for col in _SAFE_KEEP_FIELDS:
        if col not in df.columns:
            df[col] = None

    df["ts"] = pd.to_datetime(df["check_time"], errors="coerce", utc=True)
    df["force_val"] = pd.to_numeric(df["force"], errors="coerce")
    fvals = df["force_values"].apply(parse_force_values)
    df["f_n"] = fvals.apply(len).astype(float)
    df["f_min"] = [min(xs) if xs else fv for xs, fv in zip(fvals, df["force_val"])]
    df["f_max"] = [max(xs) if xs else fv for xs, fv in zip(fvals, df["force_val"])]
    df["f_std"] = [float(np.std(xs, ddof=1)) if len(xs) > 1 else 0.0 for xs in fvals]
    df["f_cv"] = df["f_std"] / np.maximum(df["force_val"].abs(), 1e-3)
    df["f_spread"] = df["f_max"] - df["f_min"]

    df["spec_low"] = [
        parse_spec_lower_limit(ts_val, min_ok)
        for ts_val, min_ok in zip(df["test_standard"], df["min_ok_value"])
    ]
    df["has_fail"] = df["result"].fillna("").astype(str).str.contains("Fail", case=False).astype(int)
    df["wire_um"] = df["wire_spec"].apply(parse_wire_diameter_um)
    df["wire_family"] = df["wire_spec"].apply(parse_wire_family)

    # 统一设备标识：优先有效 machine_name，BS5KG 等缺失场景回退 produce_desc 首个有效工位
    df["equip_id"] = [normalize_primary_equip(m, p) for m, p in zip(df["machine_name"], df["produce_desc"])]
    df["equip_known"] = df["equip_id"].apply(is_known_equip)
    df["part_model_clean"] = [_clean_text_token(v) or "UNKNOWN" for v in df["part_model"]]
    df["produce_desc_clean"] = [_clean_text_token(v) or "UNKNOWN" for v in df["produce_desc"]]
    df["wire_spec_clean"] = [_clean_text_token(v) or "NONE" for v in df["wire_spec"]]
    df["oven_clean"] = [_clean_text_token(v) or "NONE" for v in df["oven_desc"]]
    df["wo_no_clean"] = [_clean_text_token(v) or "NONE" for v in df["wo_no"]]
    df["check_item_clean"] = [_clean_text_token(v) for v in df["check_item"]]

    # 解析物理封装尺寸与系列（使新/小样本料号也能按封装面积泛化）
    geom = [parse_package_geometry(pm) for pm in df["part_model_clean"]]
    df["prod_series"] = [g[0] for g in geom]
    df["pkg_code"] = [g[1] for g in geom]
    df["pkg_len_mm"] = [g[2] for g in geom]
    df["pkg_wid_mm"] = [g[3] for g in geom]
    df["pkg_area_mm2"] = [g[4] for g in geom]

    df = df.dropna(subset=["ts", "force_val", "f_min", "spec_low"]).copy()
    df = df[df["spec_low"] > 0].sort_values("ts").reset_index(drop=True)
    if df.empty:
        return df

    # 目标衍生量：单卡最弱点相对规格下限的裕量比
    df["margin_ratio"] = (df["f_min"] - df["spec_low"]) / np.maximum(df["spec_low"], 1.0)
    df["mean_margin_ratio"] = (df["force_val"] - df["spec_low"]) / np.maximum(df["spec_low"], 1.0)
    df["hour"] = df["ts"].dt.hour.astype(float)
    df["dow"] = df["ts"].dt.day_of_week.astype(float)
    df["shift"] = np.where((df["hour"] >= 8) & (df["hour"] < 20), "day", "night")
    df["spec_group"] = df["part_model_clean"] + "|" + df["check_item_clean"] + "|" + df["wire_family"]

    # 严格因果滞后与滚动统计（按时间排序后先 shift(1)，绝不使用当前行及未来行）
    # 无法辨识机台的记录每行独立分组，绝不把多台未知机台混成同一台计算漂移或历史滞后特征
    df["_eq_hist_key"] = [
        eq if known else f"__UNKNOWN_ROW_{idx}__"
        for idx, (eq, known) in enumerate(zip(df["equip_id"], df["equip_known"]))
    ]
    for grp_cols, prefix in (
        (["_eq_hist_key", "check_item_clean"], "eq"),
        (["part_model_clean", "check_item_clean"], "pm"),
        (["wo_no_clean", "check_item_clean"], "wo"),
    ):
        g = df.groupby(grp_cols, sort=False)
        df[f"{prefix}_prev_force"] = g["force_val"].shift(1)
        df[f"{prefix}_prev_f_min"] = g["f_min"].shift(1)
        df[f"{prefix}_prev_f_std"] = g["f_std"].shift(1)
        df[f"{prefix}_prev_margin"] = g["margin_ratio"].shift(1)
        df[f"{prefix}_r5_force"] = g["force_val"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).mean())
        df[f"{prefix}_r10_force"] = g["force_val"].transform(lambda s: s.shift(1).rolling(10, min_periods=1).mean())
        df[f"{prefix}_r5_f_min"] = g["f_min"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).mean())
        df[f"{prefix}_r5_min_low"] = g["f_min"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).min())
        df[f"{prefix}_r5_std"] = g["force_val"].transform(lambda s: s.shift(1).rolling(5, min_periods=2).std()).fillna(0.0)
        df[f"{prefix}_r5_margin"] = g["margin_ratio"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).mean())
        df[f"{prefix}_delta_force"] = df[f"{prefix}_prev_force"] - df[f"{prefix}_r10_force"]

    # 机台因果 EWMA（对缓慢漂移最敏感）
    df["eq_ewma_f_min"] = df.groupby(["_eq_hist_key", "check_item_clean"], sort=False)["f_min"].transform(
        lambda s: s.shift(1).ewm(alpha=0.3, min_periods=1).mean()
    )
    df["eq_ewma_margin"] = df.groupby(["_eq_hist_key", "check_item_clean"], sort=False)["margin_ratio"].transform(
        lambda s: s.shift(1).ewm(alpha=0.3, min_periods=1).mean()
    )

    # 距离该机台上一卡检验的小时差
    prev_ts = df.groupby(["_eq_hist_key", "check_item_clean"], sort=False)["ts"].shift(1)
    df["eq_hours_since_prev"] = ((df["ts"] - prev_ts).dt.total_seconds() / 3600.0).clip(lower=0.0, upper=720.0)

    unknown_mask = ~df["equip_known"]
    if bool(unknown_mask.any()):
        for col in _EQUIP_HISTORY_COLS:
            df.loc[unknown_mask, col] = np.nan

    df = df.drop(columns=["_eq_hist_key"])
    return df
