"""真实配粉看板机器学习引擎 v2（全量历史数据 + 芯片/支架 BOM 物理特征，严格只读，不编造分光/色温标签）：
1. 配粉比例异常与单耗漂移预警（NNLS 多配方分解 + 物理超差校验 + IsolationForest 无监督异常评分）
   - 精准对齐每笔工单的实称用量（ActuralNum）与官方配方基准（BaseNum / Accuracy）；
   - 自动识别粉胶总比偏离、A/B 胶比例超差、单项荧光粉（红粉/黄粉/KSF）超差、单工单多次中途调粉与单耗异常。
2. 智能参考配方预测模型（HistGradientBoostingRegressor + 80/20 严格时间留出集盲测 + 全量历史最相似配方检索）
   - 基于产品型号编码、芯片 BOM（尺寸/主波段/亮度档）、支架 BOM（杯型/杯深/材质）与胶水系列，
     预测「粉胶总比（%）」与「红粉占比（%）」，并从全量真实历史工单中检索 Top-3 最相似配方明细。
"""

from __future__ import annotations

import calendar
import json
import math
import re
import statistics
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import joblib
import numpy as np
import pandas as pd
from scipy.optimize import nnls
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder, RobustScaler

from app.config import get_settings
from app.timeutil import SHANGHAI, to_shanghai_iso

POWDER_MODEL_VERSION = "real-powder-ml-v2"

POWDER_CAT_FEATURES = [
    "prod_prefix",
    "pkg_size",
    "color_series",
    "color_tone",
    "cri_code",
    "wave_band",
    "glue_family",
    "holder_mat",
    "cup_shape",
    "chip_size",
    "chip_series",
    "work_center",
]
POWDER_NUM_FEATURES = [
    "cup_height_mm",
    "chip_wave_nm",
    "chip_power_bin",
    "chip_bin_count",
    "target_cct_k",
    "plan_qty_log",
    "phosphor_count",
]


def _snapshot_path() -> Path:
    return get_settings().data_dir / "ml_cache" / "real_powder_snapshot.json"


def _full_jsonl_path() -> Path:
    return get_settings().data_dir / "ml_cache" / "powder_orders_all.jsonl"


def _full_meta_path() -> Path:
    return get_settings().data_dir / "ml_cache" / "powder_orders_all.meta.json"


def _model_dir() -> Path:
    d = get_settings().models_dir / "powder_ml"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _summary_path() -> Path:
    return _model_dir() / "eval_summary.json"


def _bundle_path() -> Path:
    return _model_dir() / "powder_models.joblib"


def _index_path() -> Path:
    return _model_dir() / "orders_index.joblib"


def _is_glue(mat_no: str, mtype: str, mdef: str) -> bool:
    txt = f"{mtype} {mdef}"
    if any(k in txt for k in ("A胶", "B胶", "胶水", "母液", "硅胶")):
        return True
    u = mat_no.upper()
    return bool(re.match(r"^G[A-Z]\d+[AB]-", u))


def _glue_side(mat_no: str, mtype: str, mdef: str) -> str | None:
    txt = f"{mtype} {mdef}"
    u = mat_no.upper()
    if "A胶" in txt or re.search(r"A-[A-Z0-9]+$", u):
        return "A"
    if "B胶" in txt or "母液" in txt or re.search(r"B-[A-Z0-9]+$", u):
        return "B"
    return None


def _is_phosphor(mat_no: str, mtype: str, mdef: str) -> bool:
    txt = f"{mtype} {mdef}"
    if "抗沉淀" in txt:
        return False
    if any(k in txt for k in ("荧光粉", "红粉", "黄粉", "绿粉", "KSF")):
        return True
    return False


def _is_red_phosphor(mat_no: str, mtype: str, mdef: str) -> bool:
    txt = f"{mtype} {mdef}"
    if any(k in txt for k in ("红粉", "KSF")):
        return True
    u = mat_no.upper()
    return bool(re.search(r"(?:62[0-9]|63[0-9]|64[0-9]|65[0-9]|KSF)", u) and _is_phosphor(mat_no, mtype, mdef))


def _parse_bom_details(prd_task_details: list[dict[str, Any]] | None) -> dict[str, Any]:
    """从 GetOrderNoDetail.prdTaskDetails 中提取真实芯片规格（尺寸/波段/亮度档）与支架规格（杯型/杯深/材质）。"""
    chip_sizes: list[str] = []
    chip_series_list: list[str] = []
    chip_waves: list[float] = []
    chip_powers: list[float] = []
    holder_spec = ""

    for item in prd_task_details or []:
        if not isinstance(item, dict):
            continue
        mname = str(item.get("MaterialName") or "").strip()
        mspec = str(item.get("MaterialSpec") or "").strip()
        if "芯片" in mname or "晶圆" in mname:
            sz_m = re.search(r"(\d{4})", mname) or re.search(r"(\d{4})", mspec)
            if sz_m:
                chip_sizes.append(sz_m.group(1))
            u_spec = mspec.upper()
            ser_m = re.match(r"^([A-Z0-9]+(?:-[A-Z0-9]+)?)", u_spec)
            if ser_m:
                chip_series_list.append(ser_m.group(1)[:14])
            # 典型格式: F1530J-C-452-280 / MTC-FB1024D-AOB-452-195 / CL-35A1WHF-445-275
            wb_m = re.search(r"-(4[3-7]\d)(?:-(\d{2,4}))?", u_spec)
            if wb_m:
                try:
                    chip_waves.append(float(wb_m.group(1)))
                except ValueError:
                    pass
                if wb_m.group(2):
                    try:
                        p = float(wb_m.group(2))
                        if 20.0 <= p <= 2000.0:
                            chip_powers.append(p)
                    except ValueError:
                        pass
        elif "支架" in mname or "基板" in mname:
            if mspec and len(mspec) > len(holder_spec):
                holder_spec = mspec

    return {
        "chip_size": chip_sizes[0] if chip_sizes else "UNK",
        "chip_series": chip_series_list[0] if chip_series_list else "UNK",
        "chip_wave_nm": round(float(np.mean(chip_waves)), 1) if chip_waves else None,
        "chip_power_bin": round(float(np.mean(chip_powers)), 1) if chip_powers else None,
        "chip_bin_count": len(chip_waves) if chip_waves else len(chip_sizes),
        "holder_spec_bom": holder_spec,
    }


def _parse_color_tone(material_name: str, product_type: str, remark: str = "") -> tuple[str, float | None]:
    txt = f"{material_name or ''} {remark or ''}"
    pt = (product_type or "").upper()
    tone = "OTHER"
    if "全光谱" in txt or "SUN" in pt:
        tone = "全光谱"
    elif "暖白" in txt:
        tone = "暖白"
    elif "自然白" in txt:
        tone = "自然白"
    elif "中性白" in txt:
        tone = "中性白"
    elif "正白" in txt:
        tone = "正白"
    elif "冷白" in txt:
        tone = "冷白"
    elif any(k in txt for k in ("红光", "蓝光", "绿光", "黄光", "紫光", "植物")):
        tone = "单色/特光"

    cct_k: float | None = None
    # 从产品编码或备注提取目标色温（如 27W / 30W / 40W / 50W / 65W / 3000K / 30R5）
    m_k = re.search(r"(2[0-9]00|3[0-9]00|4[0-9]00|5[0-9]00|6[0-9]00|7[0-9]00)\s*K", txt.upper())
    if m_k:
        cct_k = float(m_k.group(1))
    else:
        m_pt = re.search(r"-(18|22|24|27|30|35|40|45|50|57|60|65)W", pt)
        if m_pt:
            cct_k = float(m_pt.group(1)) * 100.0
        else:
            m_rm = re.search(r"(?:^|[，,\s])(22|24|27|30|35|40|50|57|60|65)R[0-9]", txt.upper())
            if m_rm:
                cct_k = float(m_rm.group(1)) * 100.0
    return tone, cct_k


def parse_product_and_holder(
    product_type: str,
    holder_size: str = "",
    glue_codes: list[str] | None = None,
    work_center: str = "",
    plan_qty: float = 0.0,
    phosphor_count: int = 2,
    material_name: str = "",
    remark: str = "",
    prd_task_details: list[dict[str, Any]] | None = None,
    chip_spec: str = "",
) -> dict[str, Any]:
    pt = (product_type or "").strip().upper()
    bom = _parse_bom_details(prd_task_details)
    hs_raw = bom["holder_spec_bom"] or (holder_size if holder_size and holder_size != "None" else "")
    hs = hs_raw.strip().upper()

    if chip_spec and bom["chip_size"] == "UNK":
        bom_manual = _parse_bom_details([{"MaterialName": "蓝光芯片", "MaterialSpec": chip_spec}])
        for k in ("chip_size", "chip_series", "chip_wave_nm", "chip_power_bin", "chip_bin_count"):
            if bom_manual[k] not in ("UNK", 0, None):
                bom[k] = bom_manual[k]

    prefix_m = re.match(r"^([A-Z]{2}-[A-Z0-9]{2,6})", pt)
    prod_prefix = prefix_m.group(1) if prefix_m else (pt[:6] or "UNK")

    pkg_m = re.search(r"(2835|3528|5050|3030|3014|4014|5730|4012|5215|28TAF|28TAY|28PBF)", pt + " " + hs + " " + (material_name or "").upper())
    pkg_size = pkg_m.group(1) if pkg_m else "OTHER"

    color_m = re.search(r"(WLS|WNS|WWS|WES|WGS|WDS|WFS|WRS|NW|CW|WW|65W|60W|57W|50W|40W|35W|30W|27W|22W)", pt)
    color_series = color_m.group(1) if color_m else "OTHER"

    cri_m = re.search(r"(R97|R95|R90|R82|R809|R80|R70|809|909|959)", pt)
    cri_code = cri_m.group(1) if cri_m else "OTHER"

    wave_m = re.search(r"-(4[3-7][0-9])", pt)
    wave_band = wave_m.group(1) if wave_m else (str(int(round(bom["chip_wave_nm"]))) if bom["chip_wave_nm"] is not None else "455")

    cup_m = re.search(r"(\d+\.\d+)H", hs)
    cup_height_mm: float | None = float(cup_m.group(1)) if cup_m else None

    holder_mat = "PCT" if "PCT" in hs else ("EMC" if "EMC" in hs else ("PPA" if "PPA" in hs else ("陶瓷" if "陶瓷" in hs_raw else "OTHER")))
    cup_shape = (
        "方杯"
        if "方杯" in hs_raw
        else ("圆杯" if "圆杯" in hs_raw else ("中杯" if "中杯" in hs_raw else ("大杯" if "大杯" in hs_raw else ("小杯" if "小杯" in hs_raw else "OTHER"))))
    )

    glue_family = "OTHER"
    for gc in glue_codes or []:
        gm = re.match(r"^([A-Z]{2}\d{2}|[A-Z]{2}\d{3}|\d{4})", str(gc or "").upper())
        if gm:
            glue_family = gm.group(1)
            break

    color_tone, target_cct_k = _parse_color_tone(material_name, pt, remark)

    return {
        "prod_prefix": prod_prefix,
        "pkg_size": pkg_size,
        "color_series": color_series,
        "color_tone": color_tone,
        "cri_code": cri_code,
        "wave_band": wave_band,
        "glue_family": glue_family,
        "holder_mat": holder_mat,
        "cup_shape": cup_shape,
        "chip_size": bom["chip_size"],
        "chip_series": bom["chip_series"],
        "work_center": (work_center or "UNK").strip() or "UNK",
        "cup_height_mm": cup_height_mm,
        "chip_wave_nm": bom["chip_wave_nm"],
        "chip_power_bin": bom["chip_power_bin"],
        "chip_bin_count": int(bom["chip_bin_count"] or 0),
        "target_cct_k": target_cct_k,
        "plan_qty_log": math.log10(max(1.0, float(plan_qty or 1.0))),
        "phosphor_count": int(phosphor_count or 0),
    }


def _compact_master(m: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(m, dict):
        return None
    keep = (
        "OrderID",
        "OrderNo",
        "PlanQty",
        "WorkCenter",
        "CreateTime",
        "HolderSize",
        "MaterialName",
        "MaterialCode",
        "MaterialSpec",
        "Remark",
        "OrderType",
        "strOrderType",
        "WorkDepartId",
    )
    return {k: m.get(k) for k in keep if m.get(k) not in (None, "", "None")}


def _compact_detail(d: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(d, dict):
        return None
    ptd_compact = []
    for p in d.get("prdTaskDetails") or []:
        if not isinstance(p, dict):
            continue
        ptd_compact.append(
            {
                "MaterialCode": p.get("MaterialCode"),
                "MaterialName": p.get("MaterialName"),
                "MaterialSpec": p.get("MaterialSpec"),
                "StdQty": p.get("StdQty"),
                "ProcessName": p.get("ProcessName"),
            }
        )
    ol_compact = []
    for r in d.get("orderList") or []:
        if not isinstance(r, dict):
            continue
        ods = []
        for od in r.get("orderDetails") or []:
            if not isinstance(od, dict):
                continue
            ods.append(
                {
                    "MaterialNo": od.get("MaterialNo") or od.get("MaterialName"),
                    "MaterialTypeName": od.get("MaterialTypeName"),
                    "MaterialDef": od.get("MaterialDef"),
                    "BaseNum": od.get("BaseNum"),
                    "Accuracy": od.get("Accuracy"),
                }
            )
        ol_compact.append({"OrderNo": r.get("OrderNo"), "orderDetails": ods})
    return {"prdTaskDetails": ptd_compact, "orderList": ol_compact}


def _month_windows(start_ym: str, end_dt: datetime) -> list[tuple[str, str, str]]:
    sy, sm = [int(x) for x in start_ym.split("-")]
    ey, em = end_dt.year, end_dt.month
    out = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        last_day = calendar.monthrange(y, m)[1]
        s = f"{y:04d}-{m:02d}-01 00:00:00"
        e = f"{y:04d}-{m:02d}-{last_day:02d} 23:59:59"
        out.append((f"{y:04d}-{m:02d}", s, e))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def fetch_full_powder_history(
    start_ym: str = "2023-01",
    max_workers: int = 16,
    resume: bool = True,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """按月只读全量拉取配粉看板历史（支持断点续拉与增量追加），压缩保存至 powder_orders_all.jsonl。"""
    settings = get_settings()
    base = settings.powder_base
    now = datetime.now(SHANGHAI)
    jsonl_p = _full_jsonl_path()
    jsonl_p.parent.mkdir(parents=True, exist_ok=True)

    existing_orders: dict[str, dict[str, Any]] = {}
    if resume and jsonl_p.is_file():
        with jsonl_p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    ono = str(rec.get("OrderNo") or "").strip()
                    if ono:
                        existing_orders[ono] = rec
                except Exception:
                    continue

    def _log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)

    limits = httpx.Limits(max_connections=max_workers + 6, max_keepalive_connections=max_workers + 4)
    with httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0), limits=limits) as client:

        def call(method: str, data: dict[str, Any], retries: int = 2) -> Any:
            params = {"Class": "KanBanApi", "Method": method, "Data": json.dumps(data, ensure_ascii=False)}
            last_err: Exception | None = None
            for attempt in range(retries + 1):
                try:
                    resp = client.get(base, params=params)
                    resp.raise_for_status()
                    return resp.json()
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    if attempt == retries:
                        raise last_err

        windows = _month_windows(start_ym, now)
        ab_cache_p = jsonl_p.parent / "powder_stage_ab.json"
        masters_by_order: dict[str, dict[str, Any]] = {}
        usage_by_order: dict[str, dict[str, Any]] = {}

        if resume and ab_cache_p.is_file():
            try:
                ab_data = json.loads(ab_cache_p.read_text(encoding="utf-8"))
                masters_by_order = ab_data.get("masters_by_order") or {}
                usage_by_order = ab_data.get("usage_by_order") or {}
                _log(f"Loaded Stage A+B cache: {len(masters_by_order)} masters, {len(usage_by_order)} weighed orders.")
            except Exception:
                masters_by_order, usage_by_order = {}, {}

        if not masters_by_order:
            _log(f"Stage A: fetching GetOrderNo across {len(windows)} months ({start_ym}..{now.strftime('%Y-%m')})...")

            def _fetch_master_month(win: tuple[str, str, str]) -> tuple[str, list[dict[str, Any]]]:
                ym, s, e = win
                out_items: list[dict[str, Any]] = []
                pg = 1
                while pg <= 30:
                    try:
                        res = call(
                            "GetOrderNo",
                            {"StartTime": s, "EndTime": e, "OrderNo": "", "ProductType": "", "MaterialNo": "", "pageIndex": pg, "pageSize": 1000},
                        )
                    except Exception as exc:  # noqa: BLE001
                        _log(f"  [GetOrderNo {ym} p{pg}] warn: {exc}")
                        break
                    d = res.get("Data") if isinstance(res, dict) else None
                    oset = (d.get("orderSet") or []) if isinstance(d, dict) else []
                    total = int((d.get("Count") or 0)) if isinstance(d, dict) else 0
                    for item in oset:
                        if isinstance(item, dict) and str(item.get("OrderNo") or "").strip():
                            out_items.append(item)
                    if not oset or pg * 1000 >= total or len(oset) < 1000:
                        break
                    pg += 1
                return ym, out_items

            with ThreadPoolExecutor(max_workers=6) as ex:
                for ym, items in ex.map(_fetch_master_month, windows):
                    for item in items:
                        masters_by_order[str(item.get("OrderNo")).strip()] = item
            _log(f"Stage A done: {len(masters_by_order)} master orders indexed.")

        if not usage_by_order:
            _log(f"Stage B: fetching GetOrderOperToOrderNo across {len(windows)} months (6 parallel workers)...")

            def _fetch_oper_month(win: tuple[str, str, str]) -> tuple[str, list[dict[str, Any]]]:
                ym, s, e = win
                month_rows: list[dict[str, Any]] = []
                pg = 1
                while pg <= 40:
                    try:
                        res = call(
                            "GetOrderOperToOrderNo",
                            {"StartTime": s, "EndTime": e, "OrderNo": "", "ProductType": "", "MaterialNo": "", "pageIndex": pg, "pageSize": 1000},
                        )
                    except Exception as exc:  # noqa: BLE001
                        _log(f"  [Oper {ym} p{pg}] warn: {exc}")
                        break
                    d = res.get("Data") if isinstance(res, dict) else None
                    rows = (d.get("data") or []) if isinstance(d, dict) else []
                    if not rows:
                        break
                    total = int((rows[0].get("Count") or d.get("Count") or 0)) if isinstance(d, dict) else 0
                    month_rows.extend([r for r in rows if isinstance(r, dict)])
                    if total <= 0 or pg * 1000 >= total:
                        break
                    pg += 1
                return ym, month_rows

            b_done = 0
            with ThreadPoolExecutor(max_workers=6) as ex:
                futs_b = [ex.submit(_fetch_oper_month, w) for w in windows]
                for f in as_completed(futs_b):
                    ym, rows = f.result()
                    for row in rows:
                        ono = str(row.get("OrderNo") or "").strip()
                        if not ono:
                            continue
                        slot = usage_by_order.setdefault(
                            ono,
                            {"OrderNo": ono, "ProductType": str(row.get("ProductType") or "").strip(), "items": [], "_ids": set()},
                        )
                        if not slot["ProductType"] and row.get("ProductType"):
                            slot["ProductType"] = str(row.get("ProductType")).strip()
                        for m in row.get("httpMtrs") or [row]:
                            if not isinstance(m, dict):
                                continue
                            mid = m.get("ID")
                            if mid is not None and mid in slot["_ids"]:
                                continue
                            if mid is not None:
                                slot["_ids"].add(mid)
                            slot["items"].append(
                                {
                                    "ID": mid,
                                    "MaterialNo": str(m.get("MaterialNo") or "").strip(),
                                    "ActuralNum": m.get("ActuralNum"),
                                }
                            )
                    b_done += 1
                    if b_done % 8 == 0 or b_done == len(windows):
                        _log(f"  Stage B progress: {b_done}/{len(windows)} months, {len(usage_by_order)} unique orders")

            # 持久化 Stage A+B 缓存（去掉不可序列化的 _ids 集合，仅保留精简 master）
            compact_masters = {k: _compact_master(v) for k, v in masters_by_order.items()}
            clean_usage = {k: {"OrderNo": v["OrderNo"], "ProductType": v["ProductType"], "items": v["items"]} for k, v in usage_by_order.items()}
            ab_cache_p.write_text(json.dumps({"masters_by_order": compact_masters, "usage_by_order": clean_usage}, ensure_ascii=False), encoding="utf-8")
            masters_by_order = compact_masters
            usage_by_order = clean_usage
            _log(f"Stage B done & cached: {len(usage_by_order)} unique weighed orders found.")

        # 筛选尚未拉取过 detail 或称重明细有更新的工单
        to_fetch: list[str] = []
        for ono, slot in usage_by_order.items():
            prev = existing_orders.get(ono)
            if prev is None:
                to_fetch.append(ono)
            elif len(slot["items"]) > len(prev.get("items") or []):
                to_fetch.append(ono)
            elif not ((prev.get("detail") or {}).get("orderList")):
                to_fetch.append(ono)

        _log(f"Stage C: fetching GetOrderNoDetail for {len(to_fetch)} orders (already cached: {len(existing_orders)})...")

        def enrich_one(ono: str) -> dict[str, Any]:
            slot = usage_by_order[ono]
            master = masters_by_order.get(ono)
            if master is None:
                try:
                    r_ord = call(
                        "GetOrderNo",
                        {"StartTime": "2020-01-01 00:00:00", "EndTime": "2099-12-31 23:59:59", "OrderNo": ono, "ProductType": "", "MaterialNo": "", "pageIndex": 1, "pageSize": 5},
                    )
                    oset = ((r_ord.get("Data") or {}).get("orderSet") or []) if isinstance(r_ord, dict) else []
                    master = next((x for x in oset if str(x.get("OrderNo") or "").strip() == ono), oset[0] if oset else None)
                except Exception:
                    master = None

            detail = None
            if isinstance(master, dict) and master.get("OrderID"):
                try:
                    r_det = call("GetOrderNoDetail", {"OrderID": master["OrderID"], "OrderNo": ono})
                    if isinstance(r_det, dict) and isinstance(r_det.get("Data"), dict):
                        detail = r_det["Data"]
                except Exception:
                    detail = None

            return {
                "OrderNo": ono,
                "ProductType": slot["ProductType"] or str((master or {}).get("MaterialSpec") or "").strip(),
                "items": slot["items"],
                "master": _compact_master(master),
                "detail": _compact_detail(detail),
            }

        done_cnt = 0
        batch_buf: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            futs = [ex.submit(enrich_one, ono) for ono in to_fetch]
            for f in as_completed(futs):
                rec = f.result()
                existing_orders[rec["OrderNo"]] = rec
                batch_buf.append(rec)
                done_cnt += 1
                if len(batch_buf) >= 500:
                    with jsonl_p.open("a", encoding="utf-8") as af:
                        for b_rec in batch_buf:
                            af.write(json.dumps(b_rec, ensure_ascii=False) + "\n")
                    batch_buf.clear()
                    _log(f"  Stage C progress: {done_cnt}/{len(to_fetch)} ({done_cnt * 100.0 / max(1, len(to_fetch)):.1f}%)")

        if batch_buf:
            with jsonl_p.open("a", encoding="utf-8") as af:
                for b_rec in batch_buf:
                    af.write(json.dumps(b_rec, ensure_ascii=False) + "\n")
            batch_buf.clear()

    # 去重写回干净的 JSONL（按工单号去重，保留最新）
    tmp_p = jsonl_p.with_suffix(".jsonl.tmp")
    with_recipe = 0
    with tmp_p.open("w", encoding="utf-8") as wf:
        for rec in existing_orders.values():
            if isinstance(rec.get("detail"), dict) and (rec["detail"].get("orderList") or []):
                with_recipe += 1
            wf.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp_p.replace(jsonl_p)

    meta = {
        "fetched_at": to_shanghai_iso(datetime.now(SHANGHAI)),
        "start_time": f"{start_ym}-01 00:00:00",
        "end_time": now.strftime("%Y-%m-%d 23:59:59"),
        "order_count": len(existing_orders),
        "with_recipe_count": with_recipe,
        "source": "full_history_jsonl",
    }
    _full_meta_path().write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"Full sync complete: {len(existing_orders)} total orders, {with_recipe} with recipes.")
    return meta


def fetch_real_powder_snapshot(days: int = 35, max_orders: int = 1200) -> dict[str, Any]:
    """只读拉取近期配粉看板真实历史用量与配方明细快照；当 days >= 180 时自动走全量按月增量同步。"""
    if days >= 180:
        meta = fetch_full_powder_history(start_ym="2023-01", resume=True)
        return load_cached_powder_snapshot() or {**meta, "orders": []}

    settings = get_settings()
    base = settings.powder_base
    now = datetime.now(SHANGHAI)
    start_str = (now - timedelta(days=days)).strftime("%Y-%m-%d 00:00:00")
    end_str = now.strftime("%Y-%m-%d 23:59:59")

    def call(method: str, data: dict[str, Any], timeout: float = 18.0) -> Any:
        params = urllib.parse.urlencode({"Class": "KanBanApi", "Method": method, "Data": json.dumps(data, ensure_ascii=False)})
        with urllib.request.urlopen(f"{base}?{params}", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    usage_by_order: dict[str, dict[str, Any]] = {}
    for pg in range(1, 30):
        res = call(
            "GetOrderOperToOrderNo",
            {"StartTime": start_str, "EndTime": end_str, "OrderNo": "", "ProductType": "", "MaterialNo": "", "pageIndex": pg, "pageSize": 500},
        )
        d = res.get("Data") if isinstance(res, dict) else None
        rows = (d.get("data") or []) if isinstance(d, dict) else []
        if not rows:
            break
        for row in rows:
            ono = str(row.get("OrderNo") or "").strip()
            if not ono:
                continue
            slot = usage_by_order.setdefault(
                ono, {"OrderNo": ono, "ProductType": str(row.get("ProductType") or "").strip(), "items": []}
            )
            sub = row.get("httpMtrs") or [row]
            existing_ids = {x.get("ID") for x in slot["items"] if x.get("ID") is not None}
            for m in sub:
                if not isinstance(m, dict):
                    continue
                mid = m.get("ID")
                if mid is not None and mid in existing_ids:
                    continue
                if mid is not None:
                    existing_ids.add(mid)
                slot["items"].append(
                    {
                        "ID": mid,
                        "MaterialNo": str(m.get("MaterialNo") or "").strip(),
                        "ActuralNum": m.get("ActuralNum"),
                    }
                )
        total = rows[0].get("Count") or (d.get("Count") if isinstance(d, dict) else 0) or 0
        if total <= 0 or pg * 500 >= total:
            break

    order_nos = list(usage_by_order.keys())[:max_orders]

    def enrich(ono: str) -> tuple[str, Any, Any]:
        try:
            r_ord = call(
                "GetOrderNo",
                {"StartTime": "2020-01-01 00:00:00", "EndTime": "2099-12-31 23:59:59", "OrderNo": ono, "ProductType": "", "MaterialNo": "", "pageIndex": 1, "pageSize": 5},
                timeout=10.0,
            )
            oset = ((r_ord.get("Data") or {}).get("orderSet") or []) if isinstance(r_ord, dict) else []
            master = next((x for x in oset if str(x.get("OrderNo") or "").strip() == ono), oset[0] if oset else None)
            detail = None
            if isinstance(master, dict) and master.get("OrderID"):
                r_det = call("GetOrderNoDetail", {"OrderID": master["OrderID"], "OrderNo": ono}, timeout=10.0)
                if isinstance(r_det, dict) and isinstance(r_det.get("Data"), dict):
                    detail = r_det["Data"]
            return ono, master, detail
        except Exception:
            return ono, None, None

    enriched: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(enrich, ono) for ono in order_nos]
        for f in as_completed(futs):
            ono, master, detail = f.result()
            rec = dict(usage_by_order[ono])
            rec["master"] = _compact_master(master)
            rec["detail"] = _compact_detail(detail)
            enriched.append(rec)

    # 若已有全量 JSONL，则把新拉取的工单增量合并进全量库，避免覆盖掉多年历史
    if _full_jsonl_path().is_file():
        existing_map: dict[str, dict[str, Any]] = {}
        with _full_jsonl_path().open("r", encoding="utf-8") as rf:
            for line in rf:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("OrderNo"):
                        existing_map[rec["OrderNo"]] = rec
                except Exception:
                    continue
        for rec in enriched:
            existing_map[rec["OrderNo"]] = rec
        tmp_p = _full_jsonl_path().with_suffix(".jsonl.tmp")
        with_recipe = 0
        with tmp_p.open("w", encoding="utf-8") as wf:
            for rec in existing_map.values():
                if isinstance(rec.get("detail"), dict) and (rec["detail"].get("orderList") or []):
                    with_recipe += 1
                wf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        tmp_p.replace(_full_jsonl_path())
        meta = {
            "fetched_at": to_shanghai_iso(datetime.now(SHANGHAI)),
            "start_time": "2023-01-01 00:00:00",
            "end_time": end_str,
            "order_count": len(existing_map),
            "with_recipe_count": with_recipe,
            "source": "full_history_jsonl",
        }
        _full_meta_path().write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {**meta, "orders": list(existing_map.values())}

    snap = {
        "fetched_at": to_shanghai_iso(datetime.now(SHANGHAI)),
        "start_time": start_str,
        "end_time": end_str,
        "order_count": len(enriched),
        "with_recipe_count": sum(1 for r in enriched if isinstance(r.get("detail"), dict) and (r["detail"].get("orderList") or [])),
        "orders": enriched,
    }
    p = _snapshot_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    return snap


def load_cached_powder_snapshot() -> dict[str, Any] | None:
    """优先读取全量历史库（powder_orders_all.jsonl），不存在时回退到单文件快照（real_powder_snapshot.json）。"""
    jp = _full_jsonl_path()
    if jp.is_file():
        orders: list[dict[str, Any]] = []
        try:
            with jp.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        orders.append(json.loads(line))
                    except Exception:
                        continue
            meta = {}
            if _full_meta_path().is_file():
                meta = json.loads(_full_meta_path().read_text(encoding="utf-8"))
            return {
                "fetched_at": meta.get("fetched_at"),
                "start_time": meta.get("start_time"),
                "end_time": meta.get("end_time"),
                "order_count": len(orders),
                "source": "full_history_jsonl",
                "orders": orders,
            }
        except Exception:
            pass

    p = _snapshot_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _analyze_order(order: dict[str, Any]) -> dict[str, Any] | None:
    """对单笔真实配粉工单执行 NNLS 多配方分解、比例偏差计算与全维度 BOM 特征提取。"""
    order_no = str(order.get("OrderNo") or "").strip()
    master = order.get("master") or {}
    product_type = str(order.get("ProductType") or master.get("MaterialSpec") or "").strip()
    detail = order.get("detail") or {}
    order_list = detail.get("orderList") or []
    if not order_no or not order_list:
        return None

    actual_by_mat: dict[str, float] = {}
    for it in order.get("items") or []:
        m = str(it.get("MaterialNo") or "").strip()
        v = it.get("ActuralNum")
        if m and v is not None:
            try:
                fv = float(v)
                if fv >= 0:
                    actual_by_mat[m] = actual_by_mat.get(m, 0.0) + fv
            except (TypeError, ValueError):
                pass
    if not actual_by_mat:
        return None

    mat_meta: dict[str, dict[str, Any]] = {}
    valid_recipes: list[dict[str, float]] = []
    primary_recipe_items: list[dict[str, Any]] = []
    for r_idx, r in enumerate(order_list):
        if not isinstance(r, dict):
            continue
        rmap: dict[str, float] = {}
        r_items: list[dict[str, Any]] = []
        for od in r.get("orderDetails") or []:
            if not isinstance(od, dict):
                continue
            m = str(od.get("MaterialNo") or od.get("MaterialName") or "").strip()
            bn = float(od.get("BaseNum") or 0.0)
            if not m or bn <= 0:
                continue
            mt = str(od.get("MaterialTypeName") or "").strip()
            md = str(od.get("MaterialDef") or "").strip()
            acc = float(od.get("Accuracy") or 0.001)
            rmap[m] = rmap.get(m, 0.0) + bn
            mat_meta[m] = {
                "type_name": mt,
                "def_name": md,
                "accuracy": acc,
                "is_glue": _is_glue(m, mt, md),
                "glue_side": _glue_side(m, mt, md),
                "is_phosphor": _is_phosphor(m, mt, md),
                "is_red": _is_red_phosphor(m, mt, md),
            }
            r_items.append({"material_no": m, "type_name": mt, "def_name": md or mt, "base_num": round(bn, 4), "accuracy": acc})
        if rmap:
            valid_recipes.append(rmap)
            if r_idx == len(order_list) - 1 or not primary_recipe_items:
                primary_recipe_items = r_items

    if not valid_recipes:
        return None

    all_mats = sorted(set(actual_by_mat.keys()) | set(mat_meta.keys()))
    A = np.zeros((len(all_mats), len(valid_recipes)), dtype=float)
    b = np.zeros(len(all_mats), dtype=float)
    for i, m in enumerate(all_mats):
        b[i] = actual_by_mat.get(m, 0.0)
        for j, rmap in enumerate(valid_recipes):
            A[i, j] = rmap.get(m, 0.0)

    col_scale = np.maximum(1.0, b)
    weights, _ = nnls(A / col_scale[:, None], b / col_scale)
    if float(np.sum(weights)) <= 1e-6:
        r0 = valid_recipes[0]
        ratios = [actual_by_mat[m] / bn for m, bn in r0.items() if bn > 0 and actual_by_mat.get(m, 0.0) > 0]
        if not ratios:
            return None
        weights = np.zeros(len(valid_recipes), dtype=float)
        weights[0] = float(statistics.median(ratios))

    expected = A @ weights
    exp_by_mat = {m: float(expected[i]) for i, m in enumerate(all_mats)}

    act_glue = exp_glue = act_phos = exp_phos = 0.0
    act_a = exp_a = act_b = exp_b = 0.0
    act_red = exp_red = 0.0
    glue_codes: list[str] = []
    phosphor_items: list[dict[str, Any]] = []
    components_detail: list[dict[str, Any]] = []

    for m in all_mats:
        meta = mat_meta.get(m, {"type_name": "", "def_name": "", "accuracy": 0.001, "is_glue": False, "glue_side": None, "is_phosphor": False, "is_red": False})
        av = actual_by_mat.get(m, 0.0)
        ev = exp_by_mat.get(m, 0.0)
        dev_pct = ((av - ev) / ev * 100.0) if ev > 1e-6 else (100.0 if av > 0 else 0.0)
        components_detail.append(
            {
                "material_no": m,
                "role": meta["def_name"] or meta["type_name"] or "原料",
                "actual_g": round(av, 4),
                "expected_g": round(ev, 4),
                "dev_pct": round(dev_pct, 2),
                "accuracy_pct": round(float(meta["accuracy"]) * 100.0, 2),
            }
        )
        if meta["is_glue"]:
            glue_codes.append(m)
            act_glue += av
            exp_glue += ev
            if meta["glue_side"] == "A":
                act_a += av
                exp_a += ev
            elif meta["glue_side"] == "B":
                act_b += av
                exp_b += ev
        elif meta["is_phosphor"]:
            act_phos += av
            exp_phos += ev
            if meta["is_red"]:
                act_red += av
                exp_red += ev
            phosphor_items.append(
                {
                    "material_no": m,
                    "role": meta["def_name"] or "荧光粉",
                    "actual_g": av,
                    "expected_g": ev,
                    "dev_pct": dev_pct,
                    "is_micro_dose": ev < 0.5,
                    "accuracy_pct": float(meta["accuracy"]) * 100.0,
                }
            )

    if act_glue <= 0 or exp_glue <= 0 or act_phos <= 0 or exp_phos <= 0:
        return None

    act_pg_ratio = (act_phos / act_glue) * 100.0
    exp_pg_ratio = (exp_phos / exp_glue) * 100.0
    # 剔除极端脏配方（例如总粉胶比 > 300% 属于单位录入错位）
    if exp_pg_ratio > 300.0 or act_pg_ratio > 500.0:
        return None

    pg_dev_pct = ((act_pg_ratio / exp_pg_ratio) - 1.0) * 100.0

    ab_dev_pct: float | None = None
    act_ab_ratio: float | None = None
    if act_a > 0 and act_b > 0 and exp_a > 0 and exp_b > 0:
        act_ab_ratio = act_b / act_a
        exp_ab_ratio = exp_b / exp_a
        ab_dev_pct = ((act_ab_ratio / exp_ab_ratio) - 1.0) * 100.0

    regular_p = [x for x in phosphor_items if not x["is_micro_dose"]] or phosphor_items
    worst_p = max(regular_p, key=lambda x: abs(x["dev_pct"]))
    max_phos_dev_pct = abs(worst_p["dev_pct"])
    micro_overdose = [x for x in phosphor_items if x["is_micro_dose"] and abs(x["dev_pct"]) >= 50.0]

    red_share_pct = (act_red / act_phos) * 100.0 if act_phos > 0 else 0.0
    exp_red_share_pct = (exp_red / exp_phos) * 100.0 if exp_phos > 0 else 0.0
    total_actual_g = act_glue + act_phos
    plan_qty = float(master.get("PlanQty") or 0.0)
    unit_g_per_10k = (total_actual_g / (plan_qty / 10000.0)) if plan_qty >= 1000 else None

    create_time = str(master.get("CreateTime") or "").strip()
    holder_size = str(master.get("HolderSize") or "").strip()
    work_center = str(master.get("WorkCenter") or "").strip()
    material_name = str(master.get("MaterialName") or "").strip()
    remark = str(master.get("Remark") or "").strip()
    ptd = detail.get("prdTaskDetails") or []

    feats = parse_product_and_holder(
        product_type,
        holder_size=holder_size,
        glue_codes=glue_codes,
        work_center=work_center,
        plan_qty=plan_qty,
        phosphor_count=len(phosphor_items),
        material_name=material_name,
        remark=remark,
        prd_task_details=ptd,
    )
    bom_holder = _parse_bom_details(ptd).get("holder_spec_bom") or (holder_size if holder_size and holder_size != "None" else "")

    return {
        "order_no": order_no,
        "product_type": product_type,
        "material_name": material_name,
        "create_time": create_time,
        "holder_size": bom_holder,
        "work_center": work_center,
        "plan_qty": plan_qty,
        "recipe_versions": len(valid_recipes),
        "total_actual_g": round(total_actual_g, 2),
        "actual_glue_g": round(act_glue, 2),
        "actual_phosphor_g": round(act_phos, 2),
        "phosphor_glue_ratio_pct": round(act_pg_ratio, 3),
        "expected_pg_ratio_pct": round(exp_pg_ratio, 3),
        "pg_dev_pct": round(pg_dev_pct, 2),
        "ab_ratio": round(act_ab_ratio, 3) if act_ab_ratio is not None else None,
        "ab_dev_pct": round(ab_dev_pct, 2) if ab_dev_pct is not None else None,
        "red_share_pct": round(red_share_pct, 2),
        "expected_red_share_pct": round(exp_red_share_pct, 2),
        "max_phosphor_dev_pct": round(max_phos_dev_pct, 2),
        "worst_phosphor_material": worst_p["material_no"],
        "worst_phosphor_role": worst_p["role"],
        "worst_phosphor_signed_dev_pct": round(worst_p["dev_pct"], 2),
        "micro_overdose": [
            {"material_no": x["material_no"], "role": x["role"], "actual_g": round(x["actual_g"], 3), "expected_g": round(x["expected_g"], 3), "dev_pct": round(x["dev_pct"], 1)}
            for x in micro_overdose
        ],
        "unit_g_per_10k": round(unit_g_per_10k, 3) if unit_g_per_10k is not None else None,
        "components": components_detail,
        "primary_recipe": primary_recipe_items,
        "features": feats,
    }


def _score_order(
    r: dict[str, Any],
    iso_scaler: Any,
    iso_model: Any,
    pkg_unit_stats: dict[str, tuple[float, float]],
    iso_raw_override: float | None = None,
) -> dict[str, Any]:
    u = r.get("unit_g_per_10k")
    med, sd = pkg_unit_stats.get(r["features"]["pkg_size"], (1.0, 1.0))
    u_z = abs((u - med) / sd) if (u is not None and sd > 0) else 0.0
    if iso_raw_override is not None:
        iso_raw = float(iso_raw_override)
    else:
        vec = np.asarray(
            [
                [
                    abs(r["pg_dev_pct"]),
                    abs(r["ab_dev_pct"]) if r["ab_dev_pct"] is not None else 0.0,
                    math.log1p(min(200.0, r["max_phosphor_dev_pct"])),
                    float(max(0, r["recipe_versions"] - 1)),
                    min(6.0, u_z),
                    float(len(r["micro_overdose"])),
                ]
            ],
            dtype=float,
        )
        iso_raw = float(-iso_model.decision_function(iso_scaler.transform(vec))[0])
    iso_score = max(0.0, min(100.0, 45.0 + iso_raw * 130.0))

    phys_score = 10.0
    signals: list[str] = []

    abs_pg = abs(r["pg_dev_pct"])
    if abs_pg >= 3.0:
        phys_score += min(45.0, 22.0 + abs_pg * 1.8)
        signals.append(f"总粉胶比偏离配方 {r['pg_dev_pct']:+.2f}%")
    elif abs_pg >= 1.2:
        phys_score += 14.0 + abs_pg * 2.5
        signals.append(f"总粉胶比轻度偏移 {r['pg_dev_pct']:+.2f}%")

    if r["ab_dev_pct"] is not None:
        abs_ab = abs(r["ab_dev_pct"])
        if abs_ab >= 1.0:
            phys_score += min(38.0, 20.0 + abs_ab * 3.0)
            signals.append(f"A/B 胶比例异常 {r['ab_dev_pct']:+.2f}%")
        elif abs_ab >= 0.35:
            phys_score += 12.0
            signals.append(f"A/B 胶比例略偏 {r['ab_dev_pct']:+.2f}%")

    if r["max_phosphor_dev_pct"] >= 5.0:
        phys_score += min(35.0, 18.0 + math.log1p(r["max_phosphor_dev_pct"]) * 5.0)
        signals.append(f"{r['worst_phosphor_role']} {r['worst_phosphor_material']} 偏离配方 {r['worst_phosphor_signed_dev_pct']:+.1f}%")
    elif r["max_phosphor_dev_pct"] >= 2.0:
        phys_score += 12.0
        signals.append(f"{r['worst_phosphor_role']} {r['worst_phosphor_material']} 偏移 {r['worst_phosphor_signed_dev_pct']:+.1f}%")

    if r["micro_overdose"]:
        m0 = r["micro_overdose"][0]
        phys_score += 24.0
        signals.append(f"微量粉 {m0['material_no']} 实称 {m0['actual_g']}g 显著高于基准 {m0['expected_g']}g")

    if r["recipe_versions"] >= 2:
        phys_score += min(18.0, (r["recipe_versions"] - 1) * 10.0)
        signals.append(f"单工单中途换配方 {r['recipe_versions']} 次（调粉频次偏高）")

    if u_z >= 2.5 and u is not None:
        phys_score += min(14.0, (u_z - 2.0) * 5.0)
        signals.append(f"单耗 {u:.2f}g/万颗 偏离同封装中位 {med:.2f}g")

    risk_score = round(min(98.0, max(5.0, 0.72 * min(98.0, phys_score) + 0.28 * iso_score)), 1)
    if risk_score >= 60.0:
        risk_level, risk_label = "high", "高风险配比异常"
    elif risk_score >= 38.0:
        risk_level, risk_label = "medium", "关注偏移/调粉"
    else:
        risk_level, risk_label = "low", "配比受控"
    if not signals:
        signals.append("各组分称重与官方配方吻合")

    return {
        "order_no": r["order_no"],
        "product_type": r["product_type"],
        "material_name": r.get("material_name") or "",
        "create_time": r["create_time"],
        "work_center": r["work_center"],
        "holder_size": r["holder_size"],
        "plan_qty": r["plan_qty"],
        "recipe_versions": r["recipe_versions"],
        "total_actual_g": r["total_actual_g"],
        "phosphor_glue_ratio_pct": r["phosphor_glue_ratio_pct"],
        "expected_pg_ratio_pct": r["expected_pg_ratio_pct"],
        "pg_dev_pct": r["pg_dev_pct"],
        "ab_dev_pct": r["ab_dev_pct"],
        "red_share_pct": r["red_share_pct"],
        "max_phosphor_dev_pct": r["max_phosphor_dev_pct"],
        "worst_phosphor_material": r["worst_phosphor_material"],
        "worst_phosphor_role": r["worst_phosphor_role"],
        "unit_g_per_10k": r["unit_g_per_10k"],
        "risk_score": risk_score,
        "risk_level": risk_level,
        "risk_level_label": risk_label,
        "signals": signals,
        "components": r["components"],
    }


def _compute_material_drift(analyzed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mat_devs: dict[str, list[float]] = {}
    mat_roles: dict[str, str] = {}
    for r in analyzed:
        for c in r["components"]:
            if c["expected_g"] >= 0.5 and abs(c["dev_pct"]) <= 80.0:
                mat_devs.setdefault(c["material_no"], []).append(c["dev_pct"])
                mat_roles[c["material_no"]] = c["role"]
    material_drift = []
    for mat, devs in mat_devs.items():
        if len(devs) < 5:
            continue
        mean_d = float(np.mean(devs))
        std_d = float(np.std(devs))
        over_1pct = int(sum(1 for d in devs if abs(d) >= 1.0))
        material_drift.append(
            {
                "material_no": mat,
                "role": mat_roles.get(mat, "原料"),
                "order_count": len(devs),
                "mean_dev_pct": round(mean_d, 2),
                "std_dev_pct": round(std_d, 2),
                "over_1pct_count": over_1pct,
                "bias_label": "持续偏多" if mean_d >= 0.8 else ("持续偏少" if mean_d <= -0.8 else "均值居中"),
            }
        )
    material_drift.sort(key=lambda x: (-abs(x["mean_dev_pct"]) - x["std_dev_pct"] * 0.4, -x["order_count"]))
    return material_drift


def train_powder_ml_models(refresh_snapshot: bool = False, days: int = 35) -> dict[str, Any]:
    """训练配粉无监督异常检测模型 + 监督学习参考配方预测模型，并预计算检索索引实现毫秒级在线推理。"""
    snap = fetch_real_powder_snapshot(days=days) if refresh_snapshot else (load_cached_powder_snapshot() or fetch_real_powder_snapshot(days=days))
    raw_orders = snap.get("orders") or []
    analyzed = [x for x in (_analyze_order(o) for o in raw_orders) if x is not None]
    analyzed.sort(key=lambda r: (r.get("create_time") or "", r.get("order_no") or ""))
    if len(analyzed) < 20:
        raise RuntimeError(f"有效真实配粉工单仅 {len(analyzed)} 单，不足以训练模型（需 ≥ 20 单）。")

    # 1. 计算同封装尺寸的单耗中位基线（用于单耗浪费 Z-score）
    pkg_units: dict[str, list[float]] = {}
    for r in analyzed:
        u = r.get("unit_g_per_10k")
        if u is not None and u > 0:
            pkg_units.setdefault(r["features"]["pkg_size"], []).append(u)
    pkg_unit_stats: dict[str, tuple[float, float]] = {}
    for pk, vals in pkg_units.items():
        med = float(statistics.median(vals))
        mad = float(statistics.median([abs(v - med) for v in vals])) * 1.4826
        pkg_unit_stats[pk] = (med, max(mad, med * 0.25, 0.05))

    # 2. 无监督 IsolationForest（异常配比与称重偏差评分）
    iso_rows = []
    for r in analyzed:
        u = r.get("unit_g_per_10k")
        med, sd = pkg_unit_stats.get(r["features"]["pkg_size"], (1.0, 1.0))
        u_z = abs((u - med) / sd) if (u is not None and sd > 0) else 0.0
        r["unit_z"] = round(min(10.0, u_z), 2)
        iso_rows.append(
            [
                abs(r["pg_dev_pct"]),
                abs(r["ab_dev_pct"]) if r["ab_dev_pct"] is not None else 0.0,
                math.log1p(min(200.0, r["max_phosphor_dev_pct"])),
                float(max(0, r["recipe_versions"] - 1)),
                min(6.0, u_z),
                float(len(r["micro_overdose"])),
            ]
        )
    X_iso = np.asarray(iso_rows, dtype=float)
    iso_scaler = RobustScaler()
    X_iso_scaled = iso_scaler.fit_transform(X_iso)
    iso_model = IsolationForest(n_estimators=200, contamination=0.06, random_state=42)
    iso_model.fit(X_iso_scaled)

    # 3. 监督学习：配方粉胶总比（%）与红粉占比（%）预测（严格时间切分 80/20 盲测）
    df_rows = []
    for r in analyzed:
        row = dict(r["features"])
        row["y_pg_ratio"] = r["expected_pg_ratio_pct"]
        row["y_red_share"] = r["expected_red_share_pct"]
        df_rows.append(row)
    df = pd.DataFrame(df_rows)
    for nc in POWDER_NUM_FEATURES:
        df[nc] = pd.to_numeric(df[nc], errors="coerce")

    large_ds = len(df) >= 2000

    def _build_reg() -> Pipeline:
        pre = ColumnTransformer(
            [
                (
                    "cat",
                    OrdinalEncoder(
                        handle_unknown="use_encoded_value",
                        unknown_value=np.nan,
                        max_categories=200,
                    ),
                    POWDER_CAT_FEATURES,
                ),
                (
                    "num",
                    SimpleImputer(strategy="constant", fill_value=-1.0, keep_empty_features=True),
                    POWDER_NUM_FEATURES,
                ),
            ]
        )
        reg = HistGradientBoostingRegressor(
            max_depth=7 if large_ds else 4,
            max_iter=350 if large_ds else 160,
            learning_rate=0.04 if large_ds else 0.05,
            min_samples_leaf=15 if large_ds else 8,
            l2_regularization=2.0 if large_ds else 1.5,
            categorical_features=list(range(len(POWDER_CAT_FEATURES))),
            random_state=42,
        )
        return Pipeline([("pre", pre), ("reg", reg)])

    split_idx = max(15, int(len(df) * 0.8))
    X_all = df[POWDER_CAT_FEATURES + POWDER_NUM_FEATURES]
    X_tr, X_te = X_all.iloc[:split_idx], X_all.iloc[split_idx:]

    # Target 1: Phosphor-to-Glue ratio (%)
    y_pg_tr, y_pg_te = df["y_pg_ratio"].iloc[:split_idx].to_numpy(), df["y_pg_ratio"].iloc[split_idx:].to_numpy()
    pg_eval_pipe = _build_reg()
    pg_eval_pipe.fit(X_tr, y_pg_tr)
    pg_pred_te = np.clip(pg_eval_pipe.predict(X_te), 0.1, 250.0)
    pg_mae = float(mean_absolute_error(y_pg_te, pg_pred_te))
    pg_mape = float(np.mean(np.abs(y_pg_te - pg_pred_te) / np.maximum(1.0, y_pg_te)) * 100.0)
    pg_within_20 = float(np.mean(np.abs(y_pg_te - pg_pred_te) / np.maximum(1.0, y_pg_te) <= 0.20) * 100.0)
    pg_r2 = float(r2_score(y_pg_te, pg_pred_te))
    pg_base_mae = float(mean_absolute_error(y_pg_te, np.full_like(y_pg_te, float(np.median(y_pg_tr)))))
    pg_full_pipe = _build_reg()
    pg_full_pipe.fit(X_all, df["y_pg_ratio"].to_numpy())

    # Target 2: Red phosphor share (%)
    y_red_tr, y_red_te = df["y_red_share"].iloc[:split_idx].to_numpy(), df["y_red_share"].iloc[split_idx:].to_numpy()
    red_eval_pipe = _build_reg()
    red_eval_pipe.fit(X_tr, y_red_tr)
    red_pred_te = np.clip(red_eval_pipe.predict(X_te), 0.0, 100.0)
    red_mae = float(mean_absolute_error(y_red_te, red_pred_te))
    red_r2 = float(r2_score(y_red_te, red_pred_te))
    red_base_mae = float(mean_absolute_error(y_red_te, np.full_like(y_red_te, float(np.median(y_red_tr)))))
    red_full_pipe = _build_reg()
    red_full_pipe.fit(X_all, df["y_red_share"].to_numpy())

    # 4. 预计算全量评分表（批量向量化 IsolationForest 推理）、物料漂移与历史配方库索引
    iso_raw_all = -iso_model.decision_function(X_iso_scaled)
    scored_all = [
        _score_order(r, iso_scaler, iso_model, pkg_unit_stats, iso_raw_override=float(iso_raw_all[i]))
        for i, r in enumerate(analyzed)
    ]
    scored_all.sort(key=lambda x: (-x["risk_score"], -(len(x.get("create_time") or "")), x.get("create_time") or ""))

    # 近 60 天窗口用于「当前物料漂移监控」（若样本不足 50 单则退回全量）
    cutoff_iso = (datetime.now(SHANGHAI) - timedelta(days=60)).strftime("%Y-%m-%d")
    recent_analyzed = [r for r in analyzed if (r.get("create_time") or "") >= cutoff_iso]
    drift_source = recent_analyzed if len(recent_analyzed) >= 50 else analyzed
    material_drift = _compute_material_drift(drift_source)

    # 构建精简历史配方检索库（按产品型号+胶水+芯片去重，保留最近且克重最稳的真实配方）
    recipe_library: list[dict[str, Any]] = []
    for r in reversed(analyzed):  # 最新优先
        recipe_library.append(
            {
                "order_no": r["order_no"],
                "product_type": r["product_type"],
                "material_name": r.get("material_name") or "",
                "create_time": r["create_time"],
                "holder_size": r["holder_size"],
                "total_actual_g": r["total_actual_g"],
                "expected_pg_ratio_pct": r["expected_pg_ratio_pct"],
                "expected_red_share_pct": r["expected_red_share_pct"],
                "primary_recipe": r["primary_recipe"],
                "features": r["features"],
            }
        )

    valid_times = [r.get("create_time") for r in analyzed if r.get("create_time")]
    trained_at = to_shanghai_iso(datetime.now(SHANGHAI))
    summary = {
        "model_version": POWDER_MODEL_VERSION,
        "trained_at": trained_at,
        "snapshot_fetched_at": snap.get("fetched_at"),
        "time_start": min(valid_times) if valid_times else "",
        "time_end": max(valid_times) if valid_times else "",
        "order_count": len(analyzed),
        "recent_60d_orders": len(recent_analyzed),
        "unique_products": len({r["product_type"] for r in analyzed}),
        "n_train": int(split_idx),
        "n_test_future": int(len(df) - split_idx),
        "feature_count": len(POWDER_CAT_FEATURES) + len(POWDER_NUM_FEATURES),
        "recipe_models": {
            "phosphor_glue_ratio": {
                "label": "配方粉胶总比预测（粉/胶 %）",
                "mae_pp": round(pg_mae, 2),
                "baseline_mae_pp": round(pg_base_mae, 2),
                "mae_gain_pct": round((1.0 - pg_mae / max(pg_base_mae, 1e-6)) * 100.0, 1),
                "mape_pct": round(pg_mape, 1),
                "within_20_pct": round(pg_within_20, 1),
                "r2": round(pg_r2, 3),
            },
            "red_phosphor_share": {
                "label": "红粉占总荧光粉比例预测（%）",
                "mae_pp": round(red_mae, 2),
                "baseline_mae_pp": round(red_base_mae, 2),
                "mae_gain_pct": round((1.0 - red_mae / max(red_base_mae, 1e-6)) * 100.0, 1),
                "r2": round(red_r2, 3),
            },
        },
        "data_boundary": "基于真实配粉看板全量历史实称用量、芯片/支架 BOM 与官方配方基准训练；分光落 BIN / 色温实测数据暂未采集，本模块用于配粉配比防错、称重漂移预警与历史参考配方推荐，不冒充色温预测。",
    }

    joblib.dump(
        {
            "iso_scaler": iso_scaler,
            "iso_model": iso_model,
            "pg_pipe": pg_full_pipe,
            "red_pipe": red_full_pipe,
            "pkg_unit_stats": pkg_unit_stats,
            "summary": summary,
        },
        _bundle_path(),
    )
    joblib.dump(
        {
            "snapshot_fetched_at": snap.get("fetched_at"),
            "scored_all": scored_all,
            "material_drift": material_drift,
            "recipe_library": recipe_library,
        },
        _index_path(),
        compress=3,
    )
    _summary_path().write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def load_powder_ml_summary() -> dict[str, Any] | None:
    p = _summary_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


_MEM_CACHE: dict[str, tuple[float, Any]] = {}


def _load_joblib_cached(path: Path) -> Any:
    key = str(path.resolve())
    mtime = path.stat().st_mtime
    hit = _MEM_CACHE.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    obj = joblib.load(path)
    _MEM_CACHE[key] = (mtime, obj)
    return obj


def _load_or_build_index(bundle: dict[str, Any]) -> dict[str, Any]:
    if _index_path().is_file():
        return _load_joblib_cached(_index_path())
    snap = load_cached_powder_snapshot()
    if not snap:
        raise RuntimeError("暂无本地配粉快照，请连接内网后点击刷新配粉数据。")
    analyzed = [x for x in (_analyze_order(o) for o in (snap.get("orders") or [])) if x is not None]
    scored_all = [_score_order(r, bundle["iso_scaler"], bundle["iso_model"], bundle["pkg_unit_stats"]) for r in analyzed]
    scored_all.sort(key=lambda x: (-x["risk_score"], x.get("create_time") or ""))
    material_drift = _compute_material_drift(analyzed)
    recipe_library = [
        {
            "order_no": r["order_no"],
            "product_type": r["product_type"],
            "material_name": r.get("material_name") or "",
            "create_time": r["create_time"],
            "holder_size": r["holder_size"],
            "total_actual_g": r["total_actual_g"],
            "expected_pg_ratio_pct": r["expected_pg_ratio_pct"],
            "expected_red_share_pct": r["expected_red_share_pct"],
            "primary_recipe": r["primary_recipe"],
            "features": r["features"],
        }
        for r in reversed(analyzed)
    ]
    return {
        "snapshot_fetched_at": snap.get("fetched_at"),
        "scored_all": scored_all,
        "material_drift": material_drift,
        "recipe_library": recipe_library,
    }


def run_powder_ml_forecast(
    *,
    order_no: str | None = None,
    product_type: str | None = None,
    risk_level: str | None = None,
    top_k: int = 50,
    recent_days: int | None = None,
) -> dict[str, Any]:
    """对真实配粉历史/近期工单返回配比异常预警榜与物料系统性偏移统计（基于预计算索引毫秒级响应）。"""
    if not _bundle_path().is_file():
        train_powder_ml_models(refresh_snapshot=False)
    bundle = _load_joblib_cached(_bundle_path())
    idx = _load_or_build_index(bundle)
    scored_all: list[dict[str, Any]] = idx["scored_all"]
    material_drift: list[dict[str, Any]] = idx["material_drift"]

    # 默认若无精确工单/型号检索，且总量 > 1000 单，则排行榜默认聚焦近 60 天活跃工单，避免被几年前的历史霸屏
    scope_records = scored_all
    window_label = "全量历史"
    if not order_no and not product_type:
        days_filter = recent_days if recent_days is not None else (60 if len(scored_all) > 1000 else None)
        if days_filter:
            cutoff = (datetime.now(SHANGHAI) - timedelta(days=days_filter)).strftime("%Y-%m-%d")
            recent_sub = [x for x in scored_all if (x.get("create_time") or "") >= cutoff]
            if len(recent_sub) >= 30:
                scope_records = recent_sub
                window_label = f"近 {days_filter} 天活跃工单"

    filtered = scope_records
    if order_no:
        oq = order_no.strip().lower()
        filtered = [x for x in scored_all if oq in x["order_no"].lower()]
        window_label = "全量历史检索"
    if product_type:
        pq = product_type.strip().lower()
        base_src = filtered if order_no else scored_all
        filtered = [x for x in base_src if pq in x["product_type"].lower()]
        window_label = "全量历史检索"
    if risk_level and risk_level in {"high", "medium", "low"}:
        filtered = [x for x in filtered if x["risk_level"] == risk_level]

    high_cnt = sum(1 for x in scope_records if x["risk_level"] == "high")
    med_cnt = sum(1 for x in scope_records if x["risk_level"] == "medium")
    multi_recipe_cnt = sum(1 for x in scope_records if x["recipe_versions"] >= 2)

    return {
        "model_version": POWDER_MODEL_VERSION,
        "snapshot_fetched_at": idx.get("snapshot_fetched_at"),
        "window_label": window_label,
        "total_orders": len(scope_records),
        "all_history_orders": len(scored_all),
        "high_risk_count": high_cnt,
        "medium_risk_count": med_cnt,
        "multi_recipe_count": multi_recipe_cnt,
        "unique_products": len({x["product_type"] for x in scored_all}),
        "summary": bundle.get("summary"),
        "material_drift": material_drift[:10],
        "records": filtered[:top_k],
    }


def recommend_powder_recipe(
    *,
    product_type: str,
    holder_size: str = "",
    glue_family: str = "",
    plan_qty: float = 100000.0,
    chip_spec: str = "",
) -> dict[str, Any]:
    """根据产品型号/支架/胶水/芯片规格，输出 ML 预测粉胶总比、红粉占比及全量历史 Top-3 最相似真实配方。"""
    if not _bundle_path().is_file():
        train_powder_ml_models(refresh_snapshot=False)
    bundle = _load_joblib_cached(_bundle_path())
    idx = _load_or_build_index(bundle)
    recipe_library: list[dict[str, Any]] = idx["recipe_library"]

    feats = parse_product_and_holder(
        product_type,
        holder_size=holder_size,
        glue_codes=[glue_family] if glue_family else [],
        plan_qty=plan_qty,
        phosphor_count=2,
        chip_spec=chip_spec,
    )
    X_q = pd.DataFrame([feats])[POWDER_CAT_FEATURES + POWDER_NUM_FEATURES]
    for nc in POWDER_NUM_FEATURES:
        X_q[nc] = pd.to_numeric(X_q[nc], errors="coerce")
    pred_pg = float(np.clip(bundle["pg_pipe"].predict(X_q)[0], 0.5, 220.0))
    pred_red = float(np.clip(bundle["red_pipe"].predict(X_q)[0], 0.0, 100.0))

    pt_u = (product_type or "").strip().upper()
    scored_hist = []
    for r in recipe_library:
        sim = 0.0
        rp = r["product_type"].upper()
        rf = r["features"]
        if pt_u and pt_u == rp:
            sim += 100.0
        elif pt_u and (pt_u in rp or rp in pt_u):
            sim += 60.0
        if rf["prod_prefix"] == feats["prod_prefix"]:
            sim += 18.0
        if rf["pkg_size"] == feats["pkg_size"] and feats["pkg_size"] != "OTHER":
            sim += 14.0
        if rf["color_series"] == feats["color_series"] and feats["color_series"] != "OTHER":
            sim += 18.0
        if rf["cri_code"] == feats["cri_code"] and feats["cri_code"] != "OTHER":
            sim += 14.0
        if rf["wave_band"] == feats["wave_band"]:
            sim += 10.0
        if glue_family and rf["glue_family"] == feats["glue_family"]:
            sim += 12.0
        if feats["chip_size"] != "UNK" and rf["chip_size"] == feats["chip_size"]:
            sim += 10.0
        if feats["cup_shape"] != "OTHER" and rf["cup_shape"] == feats["cup_shape"]:
            sim += 8.0
        if sim >= 20.0:
            scored_hist.append((sim, r))
    if not scored_hist:
        scored_hist = [(10.0, r) for r in recipe_library[:30]]
    scored_hist.sort(key=lambda x: (x[0], x[1].get("create_time") or ""), reverse=True)

    seen_pt: set[str] = set()
    similar_recipes = []
    for sim, r in scored_hist:
        if r["product_type"] in seen_pt and len(seen_pt) >= 1 and sim < 95:
            continue
        seen_pt.add(r["product_type"])
        similar_recipes.append(
            {
                "similarity_score": round(min(99.0, sim), 1),
                "order_no": r["order_no"],
                "create_time": r.get("create_time") or "",
                "product_type": r["product_type"],
                "material_name": r.get("material_name") or "",
                "holder_size": r["holder_size"],
                "expected_pg_ratio_pct": r["expected_pg_ratio_pct"],
                "red_share_pct": r["expected_red_share_pct"],
                "recipe_items": r["primary_recipe"],
            }
        )
        if len(similar_recipes) >= 3:
            break

    return {
        "query": {"product_type": product_type, "holder_size": holder_size, "glue_family": glue_family, "chip_spec": chip_spec, "parsed_features": feats},
        "predicted_pg_ratio_pct": round(pred_pg, 2),
        "predicted_red_share_pct": round(pred_red, 2),
        "model_metrics": (bundle.get("summary") or {}).get("recipe_models"),
        "similar_recipes": similar_recipes,
        "searched_history_orders": len(recipe_library),
        "note": "预测基于全量历史已投产配方与芯片/支架 BOM 特征训练的梯度提升模型，供新单打样初配与配比防错参考；因分光实测尚未采集，最终色坐标仍需首件点胶分光确认。",
    }
