"""真实 MOM 工业机器学习引擎：
1. 分检验项（WP100g / BS250G / BS5KG）独立残差梯度提升 + 分位数下界回归（P15 / P50）
   - 经验贝叶斯收缩（Empirical Bayes Shrinkage）同型号基线 + 正则化残差 HistGradientBoosting，彻底克服小样本过拟合；
   - 严格时间留出集（Future Holdout 20%）+ 3 折 TimeSeriesSplit 交叉验证，并与「同型号收缩均值」强基线正面对标；
   - 基于未来留出集的 Permutation Importance 真实特征贡献归因。
2. 无监督机台过程漂移与异常预警引擎（EWMA + 单边下界 CUSUM + 方差放大比 + IsolationForest + Theil-Sen 斜率越限估算）
   - 专治 99.7% 高合格率产线（特别是 BS250G 等紧贴规格限的工序），在真正出现 NG 之前提前识别缓慢退化与离散度异常。
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.stats import theilslopes
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, r2_score, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

from app.config import get_settings
from app.core.ml.real_dataset import (
    CHECK_ITEMS,
    CHECK_ITEM_LABELS,
    build_feature_frame,
    fetch_real_mom_snapshot,
    is_known_equip,
    load_cached_snapshot,
    sanitize_error_message,
)
from app.timeutil import parse_utc

MODEL_VERSION = "real-process-ml-v2"
SNAPSHOT_FRESH_MAX_AGE_HOURS = 24.0
RECORD_FRESH_MAX_AGE_HOURS = 48.0
FUTURE_CLOCK_SKEW_HOURS = 0.25

DATA_STATUS_LABELS = {
    "fresh": "数据新鲜",
    "stale": "历史快照已过期",
    "incomplete": "快照数据不完整",
    "no_valid_data": "无有效数据",
    "unavailable": "实时数据源不可用",
}


def summarize_ml_forecast_status(fc: dict[str, Any]) -> dict[str, Any]:
    """统一解析过程预测返回的数据状态，供巡检工作流与问答 Agent 共用，杜绝过期数据入账为新风险。"""
    total_machines = int(fc.get("total_machines") or 0)
    has_explicit_status = "data_status" in fc and bool(fc.get("data_status"))
    data_status = str(fc.get("data_status")) if has_explicit_status else ("fresh" if total_machines > 0 else "no_valid_data")
    is_stale = bool(fc.get("is_stale")) or data_status == "stale"
    trained = bool(fc.get("trained", fc.get("model_available", True)))
    model_available = bool(fc.get("model_available")) if "model_available" in fc else trained
    if "can_ingest_as_new_risk" in fc:
        can_ingest = bool(fc["can_ingest_as_new_risk"]) and (not is_stale) and (data_status == "fresh")
    else:
        can_ingest = (data_status == "fresh") and model_available and (total_machines > 0)

    status_label = str(fc.get("data_status_label") or DATA_STATUS_LABELS.get(data_status, data_status))
    status_msg = str(fc.get("data_status_message") or "").strip()
    if data_status == "stale":
        data_quality = "stale"
        available = total_machines > 0
        gap = status_msg or "过程预测历史快照已过期，仅作参考，不作为新增风险入账。"
    elif data_status == "incomplete":
        data_quality = "partial"
        available = total_machines > 0
        gap = status_msg or "过程预测快照数据不完整，结果仅供辅助参考，不作为新增风险入账。"
    elif data_status in {"no_valid_data", "unavailable"}:
        data_quality = "unavailable"
        available = False
        gap = status_msg or "暂无可用的过程预测与漂移数据。"
    else:
        data_quality = "ok" if model_available else "partial"
        available = True
        gap = "" if model_available else (status_msg or "部分检验项尚未训练预测模型，仅提供过程漂移监控。")

    return {
        "data_status": data_status,
        "data_status_label": status_label,
        "data_status_message": status_msg,
        "is_stale": is_stale,
        "trained": trained,
        "model_available": model_available,
        "can_ingest_as_new_risk": can_ingest,
        "data_quality": data_quality,
        "available": available,
        "gaps": [gap] if gap else [],
    }

CAT_FEATURES = [
    "part_model_clean",
    "prod_series",
    "pkg_code",
    "equip_id",
    "produce_desc_clean",
    "wire_family",
    "oven_clean",
    "shift",
]

NUM_FEATURES = [
    "spec_low",
    "wire_um",
    "pkg_len_mm",
    "pkg_wid_mm",
    "pkg_area_mm2",
    "f_n",
    "hour",
    "dow",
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
    "pm_prev_force",
    "pm_prev_f_min",
    "pm_r5_force",
    "pm_r5_f_min",
    "pm_r5_std",
    "pm_r5_margin",
    "wo_prev_force",
    "wo_prev_f_min",
    "wo_r5_force",
    "wo_r5_f_min",
    "wo_r5_margin",
]

FEATURE_LABELS_ZH = {
    "part_model_clean": "产品型号",
    "prod_series": "产品系列",
    "pkg_code": "封装尺寸编码",
    "pkg_len_mm": "封装长度(mm)",
    "pkg_wid_mm": "封装宽度(mm)",
    "pkg_area_mm2": "封装面积(mm²)",
    "equip_id": "机台/工位",
    "produce_desc_clean": "工序机位描述",
    "wire_family": "线材系列",
    "oven_clean": "烘箱编号",
    "shift": "班次(白/夜)",
    "spec_low": "精确规格下限",
    "wire_um": "金线直径(μm)",
    "f_n": "单卡抽检点数",
    "hour": "检验小时",
    "dow": "星期",
    "eq_prev_force": "本机台上卡均值力",
    "eq_prev_f_min": "本机台上卡最弱点",
    "eq_prev_f_std": "本机台上卡内离散度",
    "eq_prev_margin": "本机台上卡下限裕量",
    "eq_r5_force": "本机台近5卡均力",
    "eq_r10_force": "本机台近10卡均力",
    "eq_r5_f_min": "本机台近5卡最弱点均值",
    "eq_r5_min_low": "本机台近5卡历史最低点",
    "eq_r5_std": "本机台近5卡波动",
    "eq_r5_margin": "本机台近5卡裕量均值",
    "eq_delta_force": "本机台短期偏移量(上卡-近10卡)",
    "eq_ewma_f_min": "本机台最弱点EWMA趋势",
    "eq_ewma_margin": "本机台裕量EWMA趋势",
    "eq_hours_since_prev": "距本机台上卡间隔(小时)",
    "pm_prev_force": "同型号上卡均值力",
    "pm_prev_f_min": "同型号上卡最弱点",
    "pm_r5_force": "同型号近5卡均力",
    "pm_r5_f_min": "同型号近5卡最弱点均值",
    "pm_r5_std": "同型号近5卡波动",
    "pm_r5_margin": "同型号近5卡裕量均值",
    "wo_prev_force": "同工单上卡均值力",
    "wo_prev_f_min": "同工单上卡最弱点",
    "wo_r5_force": "同工单近5卡均力",
    "wo_r5_f_min": "同工单近5卡最弱点均值",
    "wo_r5_margin": "同工单近5卡裕量均值",
}


def real_model_dir() -> Path:
    d = Path(get_settings().models_dir) / "real_process_ml"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _artifact_path(check_item: str) -> Path:
    return real_model_dir() / f"{check_item}.joblib"


def _summary_path() -> Path:
    return real_model_dir() / "eval_summary.json"


class ShrunkGroupBaseline:
    """三层经验贝叶斯层次收缩基线：(型号+线材) -> 型号 -> 封装尺寸(pkg_code) -> 全局均值。
    未见过的新料号自动回退到同封装尺寸均值，而非盲目回退到全局均值。
    """

    def __init__(self, prior_strength: float = 4.0) -> None:
        self.prior_strength = float(prior_strength)
        self.global_mean: float = 0.0
        self.pkg_means: dict[str, float] = {}
        self.model_means: dict[str, float] = {}
        self.group_means: dict[str, float] = {}

    def fit(self, df: pd.DataFrame, target_vals: np.ndarray) -> "ShrunkGroupBaseline":
        s_y = pd.Series(np.asarray(target_vals, dtype=float), index=df.index)
        self.global_mean = float(s_y.mean()) if len(s_y) else 0.0
        # 1级：封装尺寸 pkg_code
        if "pkg_code" in df.columns:
            for pkg, idx in df.groupby("pkg_code").groups.items():
                vals = s_y.loc[idx]
                n = len(vals)
                self.pkg_means[str(pkg)] = (float(vals.sum()) + self.prior_strength * self.global_mean) / (n + self.prior_strength)
        # 2级：产品型号 part_model_clean -> 向封装尺寸收缩
        for pm, idx in df.groupby("part_model_clean").groups.items():
            vals = s_y.loc[idx]
            pkg = str(df.loc[idx[0], "pkg_code"]) if "pkg_code" in df.columns else "OTHER"
            prior = self.pkg_means.get(pkg, self.global_mean)
            n = len(vals)
            self.model_means[str(pm)] = (float(vals.sum()) + self.prior_strength * prior) / (n + self.prior_strength)
        # 3级：(型号+线材) spec_group -> 向产品型号收缩
        for sg, idx in df.groupby("spec_group").groups.items():
            vals = s_y.loc[idx]
            pm = str(df.loc[idx[0], "part_model_clean"])
            prior = self.model_means.get(pm, self.global_mean)
            n = len(vals)
            self.group_means[str(sg)] = (float(vals.sum()) + self.prior_strength * prior) / (n + self.prior_strength)
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        out = np.empty(len(df), dtype=float)
        sgs = df["spec_group"].astype(str).tolist()
        pms = df["part_model_clean"].astype(str).tolist()
        pkgs = df["pkg_code"].astype(str).tolist() if "pkg_code" in df.columns else ["OTHER"] * len(df)
        for i, (sg, pm, pkg) in enumerate(zip(sgs, pms, pkgs)):
            if sg in self.group_means:
                out[i] = self.group_means[sg]
            elif pm in self.model_means:
                out[i] = self.model_means[pm]
            elif pkg in self.pkg_means:
                out[i] = self.pkg_means[pkg]
            else:
                out[i] = self.global_mean
        return out


def _active_features(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    cats = [c for c in CAT_FEATURES if c in df.columns]
    nums = [
        c
        for c in NUM_FEATURES
        if c in df.columns and df[c].notna().sum() >= 5 and df[c].nunique(dropna=True) >= 2
    ]
    return cats, nums


def _build_hgb(
    cat_cols: list[str],
    num_cols: list[str],
    *,
    loss: str = "squared_error",
    quantile: float | None = None,
) -> Pipeline:
    pre = ColumnTransformer(
        [
            ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), cat_cols),
            ("num", "passthrough", num_cols),
        ]
    )
    kwargs: dict[str, Any] = {
        "loss": loss,
        "max_depth": 3,
        "learning_rate": 0.03,
        "max_iter": 140,
        "min_samples_leaf": 18,
        "l2_regularization": 6.0,
        "early_stopping": False,
        "random_state": 42,
    }
    if loss == "quantile" and quantile is not None:
        kwargs["quantile"] = quantile
    return Pipeline([("pre", pre), ("reg", HistGradientBoostingRegressor(**kwargs))])


def _train_single_item(sub: pd.DataFrame, check_item: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """为单个检验项训练并严格按时间验证：均值力值残差模型 + 最弱点残差模型 + Conformal P15 下界分位数模型。
    对高动态跨度(200g~2000g)的 BS5KG 自动启用 log1p 空间建模，直接优化相对误差 MAPE。
    """
    sub = sub.sort_values("ts").reset_index(drop=True)
    n_total = len(sub)
    if n_total < 80:
        raise ValueError(f"{check_item} 有效样本仅 {n_total} 条，不足最低训练门槛(80条)")

    use_log = check_item == "BS5KG"

    def _fwd(arr: np.ndarray) -> np.ndarray:
        return np.log1p(np.maximum(arr, 0.0)) if use_log else arr

    def _inv(arr: np.ndarray) -> np.ndarray:
        return np.expm1(np.clip(arr, 0.0, 12.0)) if use_log else arr

    split_idx = int(n_total * 0.8)
    train_df = sub.iloc[:split_idx].copy()
    test_df = sub.iloc[split_idx:].copy()
    cat_cols, num_cols = _active_features(train_df)
    feat_cols = cat_cols + num_cols

    # 1) 内部时间验证切分（仅在 train_df 内部，绝不窥视未来 test_df）
    val_cut = int(len(train_df) * 0.78)
    itr_df, iva_df = train_df.iloc[:val_cut], train_df.iloc[val_cut:]

    margin_thresh = float(np.percentile(train_df["margin_ratio"].to_numpy(dtype=float), 20))

    def _fit_alpha_and_delta(target_col: str) -> tuple[float, float, float]:
        y_itr_t = _fwd(itr_df[target_col].to_numpy(dtype=float))
        y_iva_raw = iva_df[target_col].to_numpy(dtype=float)
        y_iva_t = _fwd(y_iva_raw)
        ib = ShrunkGroupBaseline(prior_strength=4.0).fit(itr_df, y_itr_t)
        itr_b = ib.predict(itr_df)
        iva_b = ib.predict(iva_df)
        im = _build_hgb(cat_cols, num_cols, loss="squared_error")
        im.fit(itr_df[feat_cols], y_itr_t - itr_b)
        iva_r = im.predict(iva_df[feat_cols])
        # 在原始物理量纲上按 MAE 挑最优残差权重
        best_a, best_loss = 0.0, float(mean_absolute_error(y_iva_raw, _inv(iva_b)))
        for a in (0.2, 0.4, 0.6, 0.8, 1.0):
            loss_val = float(mean_absolute_error(y_iva_raw, _inv(iva_b + a * iva_r)))
            if loss_val < best_loss:
                best_loss = loss_val
                best_a = a
        delta_p15 = 0.0
        alert_cutoff_p15 = margin_thresh
        if target_col == "f_min":
            iq = _build_hgb(cat_cols, num_cols, loss="quantile", quantile=0.15)
            iq.fit(itr_df[feat_cols], y_itr_t - itr_b)
            iva_q_t = iva_b + iq.predict(iva_df[feat_cols])
            diffs = y_iva_t - iva_q_t
            delta_p15 = float(np.percentile(diffs, 15))
            # 仅在内部验证集上校准 P15 低裕量报警门限（零未来测试集泄漏）
            iva_p50 = _inv(iva_b + best_a * iva_r)
            iva_p15 = np.minimum(iva_p50, _inv(iva_q_t + delta_p15))
            iva_spec = iva_df["spec_low"].to_numpy(dtype=float)
            iva_pm15 = (iva_p15 - iva_spec) / np.maximum(iva_spec, 1.0)
            iva_true = (iva_df["margin_ratio"].to_numpy(dtype=float) <= margin_thresh).astype(int)
            alert_cutoff_p15 = float(np.percentile(iva_pm15, 22))
            if iva_true.sum() >= 3 and (1 - iva_true).sum() >= 3:
                best_f1 = -1.0
                for q in range(10, 42, 2):
                    cand = float(np.percentile(iva_pm15, q))
                    pred_b = (iva_pm15 <= cand).astype(int)
                    tp_v = int(np.sum((iva_true == 1) & (pred_b == 1)))
                    fp_v = int(np.sum((iva_true == 0) & (pred_b == 1)))
                    fn_v = int(np.sum((iva_true == 1) & (pred_b == 0)))
                    denom = 2 * tp_v + fp_v + fn_v
                    f1_v = (2.0 * tp_v / denom) if denom > 0 else 0.0
                    if f1_v > best_f1:
                        best_f1 = f1_v
                        alert_cutoff_p15 = cand
        return best_a, delta_p15, alert_cutoff_p15

    alpha_force, _, _ = _fit_alpha_and_delta("force_val")
    alpha_fmin, conformal_p15_delta, alert_cutoff_p15 = _fit_alpha_and_delta("f_min")

    # 2) 在全部 train_df 上训练基线与残差模型，并在未来 test_df 上无偏评估
    y_tr_force_t = _fwd(train_df["force_val"].to_numpy(dtype=float))
    y_tr_fmin_t = _fwd(train_df["f_min"].to_numpy(dtype=float))

    base_force = ShrunkGroupBaseline(prior_strength=4.0).fit(train_df, y_tr_force_t)
    base_fmin = ShrunkGroupBaseline(prior_strength=4.0).fit(train_df, y_tr_fmin_t)

    tr_base_force = base_force.predict(train_df)
    te_base_force = base_force.predict(test_df)
    tr_base_fmin = base_fmin.predict(train_df)
    te_base_fmin = base_fmin.predict(test_df)

    reg_force = _build_hgb(cat_cols, num_cols, loss="squared_error")
    reg_force.fit(train_df[feat_cols], y_tr_force_t - tr_base_force)
    pred_force_te = _inv(te_base_force + alpha_force * reg_force.predict(test_df[feat_cols]))
    base_force_te_raw = _inv(te_base_force)

    reg_fmin = _build_hgb(cat_cols, num_cols, loss="squared_error")
    reg_fmin.fit(train_df[feat_cols], y_tr_fmin_t - tr_base_fmin)
    pred_fmin_te = _inv(te_base_fmin + alpha_fmin * reg_fmin.predict(test_df[feat_cols]))
    base_fmin_te_raw = _inv(te_base_fmin)

    reg_fmin_p15 = _build_hgb(cat_cols, num_cols, loss="quantile", quantile=0.15)
    reg_fmin_p15.fit(train_df[feat_cols], y_tr_fmin_t - tr_base_fmin)
    pred_fmin_p15_te = np.minimum(
        pred_fmin_te,
        _inv(te_base_fmin + reg_fmin_p15.predict(test_df[feat_cols]) + conformal_p15_delta),
    )

    # 3) 严格未来留出集评估 + 直观工厂级准确率指标
    y_force_te = test_df["force_val"].to_numpy(dtype=float)
    y_fmin_te = test_df["f_min"].to_numpy(dtype=float)
    spec_te = test_df["spec_low"].to_numpy(dtype=float)

    force_r2 = float(r2_score(y_force_te, pred_force_te))
    force_mae = float(mean_absolute_error(y_force_te, pred_force_te))
    base_force_r2 = float(r2_score(y_force_te, base_force_te_raw))
    base_force_mae = float(mean_absolute_error(y_force_te, base_force_te_raw))

    fmin_r2 = float(r2_score(y_fmin_te, pred_fmin_te))
    fmin_mae = float(mean_absolute_error(y_fmin_te, pred_fmin_te))
    base_fmin_r2 = float(r2_score(y_fmin_te, base_fmin_te_raw))
    base_fmin_mae = float(mean_absolute_error(y_fmin_te, base_fmin_te_raw))

    rel_err = np.abs(y_fmin_te - pred_fmin_te) / np.maximum(y_fmin_te, 1e-6)
    fmin_mape_pct = round(float(np.mean(rel_err) * 100.0), 1)
    fmin_within_15_pct = round(float(np.mean(rel_err <= 0.15) * 100.0), 1)

    p15_coverage = float(np.mean(y_fmin_te >= pred_fmin_p15_te))
    pred_margin_p50_te = (pred_fmin_te - spec_te) / np.maximum(spec_te, 1.0)
    pred_margin_p15_te = (pred_fmin_p15_te - spec_te) / np.maximum(spec_te, 1.0)
    actual_margin_te = test_df["margin_ratio"].to_numpy(dtype=float)
    y_low_bin = (actual_margin_te <= margin_thresh).astype(int)
    # 统一采用 Conformal P15 保守裕量 + 验证集校准门限作为预警分类器
    y_pred_bin = (pred_margin_p15_te <= alert_cutoff_p15).astype(int)

    low_margin_auc: float | None = None
    low_margin_acc_pct = round(float(np.mean(y_low_bin == y_pred_bin) * 100.0), 1)
    tp = int(np.sum((y_low_bin == 1) & (y_pred_bin == 1)))
    fp = int(np.sum((y_low_bin == 0) & (y_pred_bin == 1)))
    fn = int(np.sum((y_low_bin == 1) & (y_pred_bin == 0)))
    low_margin_prec_pct = round((tp / (tp + fp) * 100.0) if (tp + fp) > 0 else 0.0, 1)
    low_margin_rec_pct = round((tp / (tp + fn) * 100.0) if (tp + fn) > 0 else 0.0, 1)
    k20 = max(1, int(len(y_low_bin) * 0.2))
    top20_hit_pct = round(float(y_low_bin[np.argsort(pred_margin_p15_te)[:k20]].mean() * 100.0), 1)

    if y_low_bin.sum() >= 3 and (1 - y_low_bin).sum() >= 3:
        low_margin_auc = round(float(roc_auc_score(y_low_bin, -pred_margin_p15_te)), 4)

    # 4) 3 折 TimeSeriesSplit 稳健性交叉验证
    tscv = TimeSeriesSplit(n_splits=3)
    cv_r2s: list[float] = []
    cv_maes: list[float] = []
    for tr_i, va_i in tscv.split(sub):
        if len(tr_i) < 40 or len(va_i) < 15:
            continue
        f_tr, f_va = sub.iloc[tr_i], sub.iloc[va_i]
        fy_t = _fwd(f_tr["force_val"].to_numpy(dtype=float))
        fb = ShrunkGroupBaseline(prior_strength=4.0).fit(f_tr, fy_t)
        fm = _build_hgb(cat_cols, num_cols, loss="squared_error")
        fm.fit(f_tr[feat_cols], fy_t - fb.predict(f_tr))
        fp_pred = _inv(fb.predict(f_va) + alpha_force * fm.predict(f_va[feat_cols]))
        cv_r2s.append(float(r2_score(f_va["force_val"], fp_pred)))
        cv_maes.append(float(mean_absolute_error(f_va["force_val"], fp_pred)))

    # 5) 未来留出集上的 Permutation Importance
    perm = permutation_importance(
        reg_fmin,
        test_df[feat_cols],
        _fwd(y_fmin_te) - te_base_fmin,
        n_repeats=5,
        random_state=42,
        scoring="neg_mean_absolute_error",
    )
    importances = []
    for col, imp in sorted(zip(feat_cols, perm.importances_mean), key=lambda kv: -kv[1])[:8]:
        importances.append(
            {
                "feature": col,
                "label": FEATURE_LABELS_ZH.get(col, col),
                "importance": round(max(0.0, float(imp)), 4),
            }
        )

    # 6) 使用全量历史样本重训最终上线权重
    y_all_force_t = _fwd(sub["force_val"].to_numpy(dtype=float))
    y_all_fmin_t = _fwd(sub["f_min"].to_numpy(dtype=float))
    full_base_force = ShrunkGroupBaseline(prior_strength=4.0).fit(sub, y_all_force_t)
    full_base_fmin = ShrunkGroupBaseline(prior_strength=4.0).fit(sub, y_all_fmin_t)
    full_reg_force = _build_hgb(cat_cols, num_cols, loss="squared_error").fit(
        sub[feat_cols], y_all_force_t - full_base_force.predict(sub)
    )
    full_reg_fmin = _build_hgb(cat_cols, num_cols, loss="squared_error").fit(
        sub[feat_cols], y_all_fmin_t - full_base_fmin.predict(sub)
    )
    full_reg_p15 = _build_hgb(cat_cols, num_cols, loss="quantile", quantile=0.15).fit(
        sub[feat_cols], y_all_fmin_t - full_base_fmin.predict(sub)
    )

    force_gain = round((base_force_mae - force_mae) / max(base_force_mae, 1e-6) * 100.0, 1)
    fmin_gain = round((base_fmin_mae - fmin_mae) / max(base_fmin_mae, 1e-6) * 100.0, 1)
    if (low_margin_auc or 0.0) >= 0.85 and fmin_mape_pct <= 15.0:
        verdict = f"综合表现优秀，可直接用于日常巡检预警（低裕量识别准确率 {low_margin_acc_pct}%，预测误差 ±{fmin_mape_pct}%）"
    elif (low_margin_auc or 0.0) >= 0.85:
        verdict = f"高风险排序识别准确（准确率 {low_margin_acc_pct}%，保守下界兜底 {round(p15_coverage * 100, 1)}%），适合做风险筛选排序"
    elif fmin_mape_pct <= 12.0:
        verdict = f"下卡力值估算精准（误差 ±{fmin_mape_pct}%，{fmin_within_15_pct}% 样本在 ±15% 内），贴线预警建议结合过程趋势联判"
    else:
        verdict = f"预测误差 ±{fmin_mape_pct}%，当前建议以过程均值漂移与离散度监控为主"

    report = {
        "check_item": check_item,
        "label": CHECK_ITEM_LABELS.get(check_item, check_item),
        "use_log_target": use_log,
        "n_total": n_total,
        "n_train": len(train_df),
        "n_test_future": len(test_df),
        "time_start": sub["ts"].min().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "time_end": sub["ts"].max().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": {
            "force_r2": round(force_r2, 4),
            "force_mae": round(force_mae, 3),
            "baseline_force_r2": round(base_force_r2, 4),
            "baseline_force_mae": round(base_force_mae, 3),
            "force_mae_gain_pct": force_gain,
            "fmin_r2": round(fmin_r2, 4),
            "fmin_mae": round(fmin_mae, 3),
            "fmin_mape_pct": fmin_mape_pct,
            "fmin_within_15_pct": fmin_within_15_pct,
            "baseline_fmin_r2": round(base_fmin_r2, 4),
            "baseline_fmin_mae": round(base_fmin_mae, 3),
            "fmin_mae_gain_pct": fmin_gain,
            "p15_coverage": round(p15_coverage, 4),
            "low_margin_threshold_pct": round(margin_thresh * 100.0, 1),
            "low_margin_auc": low_margin_auc,
            "low_margin_accuracy_pct": low_margin_acc_pct,
            "low_margin_precision_pct": low_margin_prec_pct,
            "low_margin_recall_pct": low_margin_rec_pct,
            "top20_hit_rate_pct": top20_hit_pct,
            "tscv_mean_r2": round(float(np.mean(cv_r2s)), 4) if cv_r2s else None,
            "tscv_mean_mae": round(float(np.mean(cv_maes)), 3) if cv_maes else None,
        },
        "feature_importances": importances,
        "verdict": verdict,
        "limitation": "当前无焊线/固晶机台实时工艺参数数采，预测依赖型号封装尺寸/线径物理规格、同工单因果滞后与机台历史滚动特征，输出为过程风险辅助参考而非工艺设定值因果推导。",
    }

    artifact = {
        "version": MODEL_VERSION,
        "check_item": check_item,
        "use_log_target": use_log,
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cat_cols": cat_cols,
        "num_cols": num_cols,
        "feat_cols": feat_cols,
        "margin_low_threshold": margin_thresh,
        "alpha_force": alpha_force,
        "alpha_fmin": alpha_fmin,
        "conformal_p15_delta": conformal_p15_delta,
        "base_force": full_base_force,
        "base_fmin": full_base_fmin,
        "reg_force": full_reg_force,
        "reg_fmin": full_reg_fmin,
        "reg_fmin_p15": full_reg_p15,
        "report": report,
    }
    return artifact, report


def train_real_process_models(
    *,
    records: list[dict[str, Any]] | None = None,
    refresh_snapshot: bool = True,
    pages_per_process: int = 35,
    provider=None,
    trigger: str = "manual",
    created_by: str | None = None,
) -> dict[str, Any]:
    """拉取/读取真实 MOM 样本，为 WP100g / BS250G / BS5KG 各自独立训练、验证并保存模型包。"""
    settings = get_settings()
    snapshot_meta: dict[str, Any] = {}
    if records is None:
        is_real_mode = (getattr(provider, "source", None) == "real") if provider is not None else settings.is_real
        if not is_real_mode and refresh_snapshot:
            raise RuntimeError("当前为模拟模式（DATA_SOURCE=mock），禁止刷新真实 MOM 快照并覆盖模型")
        snap = None if refresh_snapshot else load_cached_snapshot()
        if snap is None:
            if not is_real_mode:
                raise RuntimeError("当前为模拟模式且本地暂无过程缓存快照，未连接真实 MOM 接口")
            snap = fetch_real_mom_snapshot(pages_per_process=pages_per_process, provider=provider, save_cache=True)
        # 真实工序数据不完整时禁止训练覆盖现有模型
        missing_procs = [str(p) for p in (snap.get("missing_processes") or []) if str(p).strip()]
        fetch_errs = [sanitize_error_message(e, fallback="部分工序拉取异常") for e in (snap.get("fetch_errors") or [])]
        if (
            snap.get("complete") is False
            or snap.get("partial") is True
            or snap.get("incomplete") is True
            or missing_procs
            or fetch_errs
        ):
            reasons = []
            if missing_procs:
                reasons.append(f"缺失工序 {'、'.join(missing_procs)}")
            if fetch_errs:
                reasons.extend(fetch_errs[:2])
            detail_txt = "；".join(reasons) or "拉取中断或仅包含部分工序"
            raise RuntimeError(f"真实 MOM 工序快照不完整（{detail_txt}），已禁止训练覆盖现有模型")
        records = snap.get("records") or []
        snapshot_meta = {
            "fetched_at": snap.get("fetched_at"),
            "source": snap.get("source"),
            "source_label": snap.get("source_label"),
            "reported_totals": snap.get("reported_totals") or {},
            "raw_record_count": len(records),
        }
    else:
        snapshot_meta = {
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "real",
            "source_label": "真实 MOM（只读）",
            "raw_record_count": len(records),
        }

    df = build_feature_frame(records)
    if df.empty:
        raise RuntimeError("有效数值样本为空，无法训练模型")

    training_run_id = uuid.uuid4().hex
    trained_artifacts: dict[str, dict[str, Any]] = {}
    trained_reports: dict[str, Any] = {}
    skipped: dict[str, str] = {}
    for item in CHECK_ITEMS:
        sub = df[df["check_item_clean"] == item].copy()
        try:
            artifact, rep = _train_single_item(sub, item)
            artifact["training_run_id"] = training_run_id
            trained_artifacts[item] = artifact
            trained_reports[item] = rep
        except ValueError as exc:
            skipped[item] = str(exc)

    if not trained_reports:
        raise RuntimeError(f"所有检验项均未达到训练门槛，未覆盖现有模型（{'; '.join(f'{k}: {v}' for k, v in skipped.items())}）")

    for item, artifact in trained_artifacts.items():
        joblib.dump(artifact, _artifact_path(item))

    summary = {
        "model_version": MODEL_VERSION,
        "training_run_id": training_run_id,
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "snapshot": snapshot_meta,
        "valid_record_count": int(len(df)),
        "time_start": df["ts"].min().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "time_end": df["ts"].max().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "models": trained_reports,
        "skipped": skipped,
        "methodology": "分检验项独立建模：经验贝叶斯同型号收缩基线 + 正则化残差 HistGradientBoosting（P50 预测 + P15 保守下界分位数）+ 无监督 EWMA/CUSUM/IsolationForest 机台漂移监控；全部指标均为严格未来 20% 时间留出集结果。",
    }
    _summary_path().write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    # 写入 MLOps 训练历史台账，便于追踪历次滚动重训的样本量与验证精度演变
    try:
        from app.db import copilot as conv_store

        compact_m: dict[str, Any] = {}
        for k, rep in trained_reports.items():
            m = rep.get("metrics") or {}
            compact_m[k] = {
                "n_total": rep.get("n_total"),
                "fmin_mape_pct": m.get("fmin_mape_pct"),
                "fmin_within_15_pct": m.get("fmin_within_15_pct"),
                "p15_coverage": m.get("p15_coverage"),
                "low_margin_auc": m.get("low_margin_auc"),
                "low_margin_accuracy_pct": m.get("low_margin_accuracy_pct"),
                "fmin_r2": m.get("fmin_r2"),
            }
        conv_store.record_ml_training_run(
            model_version=MODEL_VERSION,
            trigger=trigger,
            valid_record_count=int(len(df)),
            time_start=summary["time_start"],
            time_end=summary["time_end"],
            metrics_snapshot=compact_m,
            status="succeeded",
            created_by=created_by,
        )
    except Exception:
        pass
    return summary


def load_ml_summary() -> dict[str, Any] | None:
    p = _summary_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_artifact(check_item: str, summary: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """加载检验项模型产物；若提供当前训练摘要，则校验该项确在本次训练产物中，避免旧 artifact 冒充已训练项。"""
    if isinstance(summary, dict) and isinstance(summary.get("models"), dict):
        if check_item not in summary["models"]:
            return None
    p = _artifact_path(check_item)
    if not p.is_file():
        return None
    try:
        art = joblib.load(p)
    except Exception:
        return None
    if isinstance(summary, dict) and summary.get("training_run_id"):
        art_run_id = art.get("training_run_id") if isinstance(art, dict) else None
        if art_run_id != summary["training_run_id"]:
            return None
    return art


# ---------- 无监督机台漂移与异常预警 + 融合预测推理 ----------


def _ewma_cusum_drift(z_vals: np.ndarray, ts_days: np.ndarray, fmin_vals: np.ndarray, spec_low: float) -> dict[str, Any]:
    """对单机台标准化残差序列跑下侧 EWMA + 单边 CUSUM + 方差放大比 + Theil-Sen 漂移斜率。"""
    n = len(z_vals)
    # 1) EWMA (lambda=0.25)
    lam = 0.25
    ewma = 0.0
    for z in z_vals:
        ewma = lam * float(z) + (1.0 - lam) * ewma
    # 稳态 EWMA 标准差 = sqrt(lam / (2 - lam)) ≈ 0.378
    ewma_sigma = math.sqrt(lam / (2.0 - lam))
    ewma_z = ewma / max(ewma_sigma, 1e-6)

    # 2) 单边下侧 CUSUM (检测均值向下偏移 > 0.5σ，报警门限 3.5σ)
    k = 0.5
    c_minus = 0.0
    for z in z_vals:
        c_minus = max(0.0, c_minus + (-float(z) - k))

    # 3) 方差放大比（后半段 vs 前半段）
    vol_ratio = 1.0
    if n >= 8:
        mid = n // 2
        s1 = float(np.std(z_vals[:mid], ddof=1))
        s2 = float(np.std(z_vals[mid:], ddof=1))
        if s1 > 1e-3:
            vol_ratio = s2 / s1

    # 4) Theil-Sen 稳健斜率（单位：克/天）与保守越限天数估算
    slope_per_day = 0.0
    days_to_limit: float | None = None
    span_days = float(ts_days[-1] - ts_days[0]) if n >= 2 else 0.0
    if n >= 8 and span_days >= 0.5:
        try:
            slope, intercept, _lo, _hi = theilslopes(fmin_vals, ts_days)
            slope_per_day = float(slope)
            cur_est = float(intercept + slope * ts_days[-1])
            gap = cur_est - float(spec_low)
            if slope_per_day < -1e-4 and gap > 0:
                est_d = gap / abs(slope_per_day)
                if est_d <= 30.0:
                    days_to_limit = round(est_d, 1)
        except Exception:
            pass

    signals: list[str] = []
    if c_minus >= 3.5:
        signals.append(f"过程均值持续下漂（累计偏移 {c_minus:.1f}σ）")
    elif ewma_z <= -2.0:
        signals.append(f"近期过程中心偏低（{ewma_z:.1f}σ）")
    if vol_ratio >= 1.6 and n >= 8:
        signals.append(f"近期离散度放大 {vol_ratio:.1f} 倍")
    if days_to_limit is not None:
        signals.append(f"按当前下滑斜率约 {days_to_limit} 天触及规格下限")

    return {
        "ewma_z": round(ewma_z, 2),
        "cusum_lower": round(c_minus, 2),
        "vol_ratio": round(vol_ratio, 2),
        "slope_per_day": round(slope_per_day, 3),
        "days_to_limit": days_to_limit,
        "drift_signals": signals,
    }


def _assess_snapshot_quality(
    snap: dict[str, Any] | None,
    df: pd.DataFrame,
    *,
    now_utc: datetime,
    max_age_hours: float,
    record_max_age_hours: float,
    raw_record_count: int,
    from_cache: bool,
) -> dict[str, Any]:
    fetched_raw = (snap.get("fetched_at") if isinstance(snap, dict) else None) or None
    fetched_dt = parse_utc(fetched_raw)
    latest_rec_dt: datetime | None = None
    if not df.empty:
        max_ts = df["ts"].max()
        if pd.notna(max_ts):
            latest_rec_dt = max_ts.to_pydatetime()
            if latest_rec_dt.tzinfo is None:
                latest_rec_dt = latest_rec_dt.replace(tzinfo=timezone.utc)
            else:
                latest_rec_dt = latest_rec_dt.astimezone(timezone.utc)

    raw_snapshot_age = (now_utc - fetched_dt).total_seconds() / 3600.0 if fetched_dt is not None else None
    raw_record_age = (now_utc - latest_rec_dt).total_seconds() / 3600.0 if latest_rec_dt is not None else None
    snapshot_age_hours = (
        round(0.0 if (-FUTURE_CLOCK_SKEW_HOURS <= raw_snapshot_age < 0.0) else raw_snapshot_age, 2)
        if raw_snapshot_age is not None
        else None
    )
    record_age_hours = (
        round(0.0 if (-FUTURE_CLOCK_SKEW_HOURS <= raw_record_age < 0.0) else raw_record_age, 2)
        if raw_record_age is not None
        else None
    )

    stale_reasons: list[str] = []
    if snapshot_age_hours is not None and snapshot_age_hours > float(max_age_hours):
        stale_reasons.append(f"快照缓存已超过 {float(max_age_hours):.0f} 小时（距今 {snapshot_age_hours:.1f} 小时）")
    if record_age_hours is not None and record_age_hours > float(record_max_age_hours):
        stale_reasons.append(f"最新抽检记录已超过 {float(record_max_age_hours):.0f} 小时（距今 {record_age_hours:.1f} 小时）")

    incomplete_reasons: list[str] = []
    missing_processes: list[str] = []
    if raw_snapshot_age is not None and raw_snapshot_age < -FUTURE_CLOCK_SKEW_HOURS:
        incomplete_reasons.append(f"快照拉取时间超前当前系统时间 {abs(raw_snapshot_age):.1f} 小时（时钟异常）")
    if raw_record_age is not None and raw_record_age < -FUTURE_CLOCK_SKEW_HOURS:
        incomplete_reasons.append(f"抽检记录时间超前当前系统时间 {abs(raw_record_age):.1f} 小时（时钟异常）")
    if isinstance(snap, dict):
        missing_processes = [str(p) for p in (snap.get("missing_processes") or []) if str(p).strip()]
        if missing_processes:
            incomplete_reasons.append(f"缺失工序：{'、'.join(missing_processes)}")
        if snap.get("partial") is True or snap.get("incomplete") is True or snap.get("complete") is False:
            if not missing_processes:
                incomplete_reasons.append("拉取快照仅包含部分工序或中途中断")
        for err in (snap.get("fetch_errors") or [])[:2]:
            err_txt = sanitize_error_message(err, fallback="部分工序拉取异常")
            if err_txt and err_txt not in incomplete_reasons:
                incomplete_reasons.append(err_txt)
        if from_cache and fetched_dt is None:
            incomplete_reasons.append("本地缓存快照缺少有效的拉取时间 fetched_at")

    unknown_equip_count = int((~df["equip_known"]).sum()) if (not df.empty and "equip_known" in df.columns) else 0
    if raw_record_count > 0 and not df.empty and (len(df) / float(raw_record_count)) < 0.5:
        incomplete_reasons.append(f"有效数值抽检记录占比不足 50%（{len(df)}/{raw_record_count}）")
    if not df.empty and unknown_equip_count > 0 and (unknown_equip_count / float(len(df))) > 0.5:
        incomplete_reasons.append(f"超过半数抽检记录无法辨识机台/工位（{unknown_equip_count}/{len(df)}）")

    return {
        "snapshot_fetched_at": fetched_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if fetched_dt is not None else fetched_raw,
        "latest_record_time": latest_rec_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if latest_rec_dt is not None else None,
        "snapshot_age_hours": snapshot_age_hours,
        "record_age_hours": record_age_hours,
        "is_stale": bool(stale_reasons),
        "stale_reasons": stale_reasons,
        "is_incomplete": bool(incomplete_reasons),
        "incomplete_reasons": incomplete_reasons,
        "missing_processes": missing_processes,
        "unknown_equip_record_count": unknown_equip_count,
    }


def _empty_forecast_payload(
    *,
    summary: dict[str, Any] | None,
    equip_id: str | None,
    data_status: str,
    data_status_message: str,
    is_real_mode: bool,
    snapshot_fetched_at: str | None = None,
    latest_record_time: str | None = None,
    snapshot_age_hours: float | None = None,
    record_age_hours: float | None = None,
    raw_record_count: int = 0,
    valid_record_count: int = 0,
    unknown_equip_record_count: int = 0,
    stale_excluded_machines: int = 0,
    missing_processes: list[str] | None = None,
    refresh_attempted: bool = False,
    refresh_succeeded: bool = False,
    refresh_error: str | None = None,
) -> dict[str, Any]:
    return {
        "trained": summary is not None,
        "model_available": False,
        "model_used_count": 0,
        "model_missing_count": 0,
        "model_version": MODEL_VERSION,
        "equip_filter": equip_id or None,
        "data_source": "real" if is_real_mode else "mock",
        "data_status": data_status,
        "data_status_label": DATA_STATUS_LABELS.get(data_status, data_status),
        "data_status_message": data_status_message,
        "is_fresh": False,
        "is_stale": data_status == "stale",
        "can_judge_calm": False,
        "can_ingest_as_new_risk": False,
        "snapshot_fetched_at": snapshot_fetched_at,
        "latest_record_time": latest_record_time,
        "snapshot_age_hours": snapshot_age_hours,
        "record_age_hours": record_age_hours,
        "raw_record_count": raw_record_count,
        "valid_record_count": valid_record_count,
        "unknown_equip_record_count": unknown_equip_record_count,
        "stale_excluded_machines": stale_excluded_machines,
        "stale_excluded_machine_ids": [],
        "missing_processes": missing_processes or [],
        "refresh_attempted": refresh_attempted,
        "refresh_succeeded": refresh_succeeded,
        "refresh_error": refresh_error,
        "records": [],
        "total_machines": 0,
        "high_risk_count": 0,
        "active_high_risk_count": 0,
        "medium_risk_count": 0,
        "dismissed_recent_count": 0,
        "summary": summary,
    }


def run_live_ml_forecast(
    *,
    records: list[dict[str, Any]] | None = None,
    check_item: str | None = None,
    equip_id: str | None = None,
    top_k: int = 20,
    provider=None,
    max_age_hours: float = SNAPSHOT_FRESH_MAX_AGE_HOURS,
    record_max_age_hours: float = RECORD_FRESH_MAX_AGE_HOURS,
    allow_refresh: bool = True,
) -> dict[str, Any]:
    """对近期 MOM 样本运行「残差/分位数下批预测 + EWMA/CUSUM/IsolationForest 机台漂移预警」。
    明确区分快照新鲜、过期、不完整、无有效数据与不可用状态：
    - 真实模式下过期或无缓存时尝试只读刷新；刷新失败可返回明确标识过期的历史快照；
    - 模拟模式下绝不连接真实 MOM 接口；
    - 无法辨识机台名的记录（UNKNOWN）不混成同一台做漂移。
    """
    summary = load_ml_summary()
    settings = get_settings()
    now_utc = datetime.now(timezone.utc)
    is_real_mode = (getattr(provider, "source", None) == "real") if provider is not None else settings.is_real

    snap: dict[str, Any] | None = None
    from_cache = False
    refresh_attempted = False
    refresh_succeeded = False
    refresh_error: str | None = None

    if records is None:
        snap = load_cached_snapshot()
        from_cache = snap is not None
        if not snap or not (snap.get("records") or []):
            if is_real_mode and allow_refresh:
                refresh_attempted = True
                try:
                    snap = fetch_real_mom_snapshot(pages_per_process=12, provider=provider, save_cache=True)
                    refresh_succeeded = True
                    from_cache = False
                    records = snap.get("records") or []
                except Exception as exc:  # noqa: BLE001
                    refresh_error = sanitize_error_message(exc)
                    return _empty_forecast_payload(
                        summary=summary,
                        equip_id=equip_id,
                        data_status="unavailable",
                        data_status_message=f"真实 MOM 只读拉取失败且无本地历史快照：{refresh_error}",
                        is_real_mode=True,
                        refresh_attempted=True,
                        refresh_succeeded=False,
                        refresh_error=refresh_error,
                    )
            else:
                msg = (
                    "当前为模拟模式且本地暂无过程预测快照，未连接真实 MOM 接口。"
                    if not is_real_mode
                    else "本地暂无可用过程预测快照，且当前未开启只读刷新。"
                )
                return _empty_forecast_payload(
                    summary=summary,
                    equip_id=equip_id,
                    data_status="no_valid_data",
                    data_status_message=msg,
                    is_real_mode=is_real_mode,
                )
        else:
            records = snap.get("records") or []

    raw_record_count = len(records or [])
    df = build_feature_frame(records or [])
    qual = _assess_snapshot_quality(
        snap,
        df,
        now_utc=now_utc,
        max_age_hours=max_age_hours,
        record_max_age_hours=record_max_age_hours,
        raw_record_count=raw_record_count,
        from_cache=from_cache,
    )

    # 真实模式下若本地缓存快照过期或不完整，先尝试只读刷新；失败则保留并明确标示历史过期快照
    if from_cache and is_real_mode and allow_refresh and (qual["is_stale"] or qual["is_incomplete"] or df.empty):
        refresh_attempted = True
        try:
            fresh_snap = fetch_real_mom_snapshot(pages_per_process=12, provider=provider, save_cache=True)
            fresh_records = fresh_snap.get("records") or []
            if fresh_records:
                snap = fresh_snap
                records = fresh_records
                raw_record_count = len(records)
                df = build_feature_frame(records)
                from_cache = False
                refresh_succeeded = True
                qual = _assess_snapshot_quality(
                    snap,
                    df,
                    now_utc=now_utc,
                    max_age_hours=max_age_hours,
                    record_max_age_hours=record_max_age_hours,
                    raw_record_count=raw_record_count,
                    from_cache=False,
                )
            else:
                refresh_error = "只读刷新返回空记录，继续展示历史快照"
        except Exception as exc:  # noqa: BLE001
            refresh_error = sanitize_error_message(exc)

    if df.empty:
        return _empty_forecast_payload(
            summary=summary,
            equip_id=equip_id,
            data_status="no_valid_data",
            data_status_message="当前快照中无有效数值抽检记录（缺少有效时间、力值或规格下限）。",
            is_real_mode=is_real_mode,
            snapshot_fetched_at=qual["snapshot_fetched_at"],
            latest_record_time=qual["latest_record_time"],
            snapshot_age_hours=qual["snapshot_age_hours"],
            record_age_hours=qual["record_age_hours"],
            raw_record_count=raw_record_count,
            valid_record_count=0,
            unknown_equip_record_count=0,
            refresh_attempted=refresh_attempted,
            refresh_succeeded=refresh_succeeded,
            refresh_error=refresh_error,
        )

    # 读取现场工程师近期核查反馈（48h 内标为误报/已处置的不再重复触发雷达告警）
    feedback_map: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        from app.db import copilot as conv_store

        feedback_map = conv_store.latest_ml_feedback_map()
    except Exception:
        feedback_map = {}

    equip_query = (equip_id or "").strip().lower()
    target_items = [check_item] if (check_item in CHECK_ITEMS) else list(CHECK_ITEMS)
    machine_alerts: list[dict[str, Any]] = []
    model_used_count = 0
    model_missing_count = 0
    stale_excluded_machines = 0
    stale_excluded_machine_ids: list[str] = []

    for item in target_items:
        sub = df[df["check_item_clean"] == item].sort_values("ts").copy()
        if sub.empty:
            continue
        artifact = _load_artifact(item, summary=summary)

        # 组内标准化残差 Z-score（消除产品型号/线径的固有差异）
        g_mean = sub.groupby("spec_group")["force_val"].transform("mean")
        g_std = sub.groupby("spec_group")["force_val"].transform("std").replace(0.0, np.nan)
        item_std = float(sub["force_val"].std() or 1.0)
        sub["z_resid"] = (sub["force_val"] - g_mean) / g_std.fillna(item_std).clip(lower=1e-3)
        sub["f_std_z"] = (sub["f_std"] - float(sub["f_std"].mean())) / max(float(sub["f_std"].std() or 1.0), 1e-3)

        # 轻量无监督 IsolationForest（对全项的 [组内残差Z, 规格裕量, 卡内离散度Z] 联合打异常分）
        iso_scores = np.zeros(len(sub), dtype=float)
        if len(sub) >= 25:
            X_iso = sub[["z_resid", "margin_ratio", "f_std_z"]].fillna(0.0).to_numpy()
            iso = IsolationForest(n_estimators=80, contamination=0.08, random_state=42)
            iso.fit(X_iso)
            # 翻转 decision_function：越大越异常（0..1 近似映射）
            raw_s = -iso.decision_function(X_iso)
            iso_scores = np.clip((raw_s - float(np.percentile(raw_s, 10))) / max(float(np.ptp(raw_s)), 1e-3), 0.0, 1.0)
        sub["iso_anomaly"] = iso_scores

        # 逐有效机台做预测 + 漂移检测（无法辨识机台的 UNKNOWN 记录不混成同一台做漂移）
        for eq_id, grp in sub.groupby("equip_id", sort=False):
            if not is_known_equip(eq_id):
                continue
            if len(grp) < 3:
                continue
            grp = grp.sort_values("ts")
            latest = grp.iloc[-1:]
            latest_row = latest.iloc[0]

            # 不能用全局最新一条掩盖单台旧机台：在非整包过期回退模式下，单机最新记录超期则排除出当前实时告警
            eq_latest_dt = latest_row["ts"].to_pydatetime()
            if eq_latest_dt.tzinfo is None:
                eq_latest_dt = eq_latest_dt.replace(tzinfo=timezone.utc)
            else:
                eq_latest_dt = eq_latest_dt.astimezone(timezone.utc)
            eq_age_hours = (now_utc - eq_latest_dt).total_seconds() / 3600.0
            if (not qual["is_stale"]) and eq_age_hours > float(record_max_age_hours):
                stale_excluded_machines += 1
                if len(stale_excluded_machine_ids) < 10:
                    stale_excluded_machine_ids.append(f"{eq_id}({item})")
                continue

            spec_low = float(latest_row["spec_low"])
            latest_force = float(latest_row["force_val"])
            latest_fmin = float(latest_row["f_min"])

            # 监督模型预测（缺模型时返回 None，绝不把原始实测值伪装成有效预测）
            pred_force: float | None = None
            pred_fmin: float | None = None
            pred_fmin_p15: float | None = None
            pred_p15_margin_pct: float | None = None
            model_used = False
            if artifact is not None:
                fcols = artifact["feat_cols"]
                next_df = latest.copy()
                next_df["eq_prev_force"] = latest_force
                next_df["eq_prev_f_min"] = latest_fmin
                next_df["eq_prev_f_std"] = float(latest_row["f_std"])
                next_df["eq_prev_margin"] = float(latest_row["margin_ratio"])
                tail5 = grp.tail(5)
                tail10 = grp.tail(10)
                next_df["eq_r5_force"] = float(tail5["force_val"].mean())
                next_df["eq_r10_force"] = float(tail10["force_val"].mean())
                next_df["eq_r5_f_min"] = float(tail5["f_min"].mean())
                next_df["eq_r5_min_low"] = float(tail5["f_min"].min())
                next_df["eq_r5_std"] = float(tail5["force_val"].std(ddof=1)) if len(tail5) > 1 else 0.0
                next_df["eq_r5_margin"] = float(tail5["margin_ratio"].mean())
                next_df["eq_delta_force"] = latest_force - float(tail10["force_val"].mean())
                next_df["eq_ewma_f_min"] = float(grp["f_min"].ewm(alpha=0.3, min_periods=1).mean().iloc[-1])
                next_df["eq_ewma_margin"] = float(grp["margin_ratio"].ewm(alpha=0.3, min_periods=1).mean().iloc[-1])
                wo_id = str(latest_row.get("wo_no_clean") or "NONE")
                if wo_id != "NONE":
                    wo_grp = sub[sub["wo_no_clean"] == wo_id].tail(5)
                    if not wo_grp.empty:
                        next_df["wo_prev_force"] = float(wo_grp["force_val"].iloc[-1])
                        next_df["wo_prev_f_min"] = float(wo_grp["f_min"].iloc[-1])
                        next_df["wo_prev_margin"] = float(wo_grp["margin_ratio"].iloc[-1])
                        next_df["wo_r5_force"] = float(wo_grp["force_val"].mean())
                        next_df["wo_r5_f_min"] = float(wo_grp["f_min"].mean())
                        next_df["wo_r5_margin"] = float(wo_grp["margin_ratio"].mean())
                for c in fcols:
                    if c not in next_df.columns:
                        next_df[c] = np.nan

                b_f = float(artifact["base_force"].predict(next_df)[0])
                b_m = float(artifact["base_fmin"].predict(next_df)[0])
                a_f = float(artifact.get("alpha_force", 1.0))
                a_m = float(artifact.get("alpha_fmin", 1.0))
                d_p15 = float(artifact.get("conformal_p15_delta", 0.0))
                use_log_inf = bool(artifact.get("use_log_target"))
                raw_f = b_f + a_f * float(artifact["reg_force"].predict(next_df[fcols])[0])
                raw_m = b_m + a_m * float(artifact["reg_fmin"].predict(next_df[fcols])[0])
                raw_q = b_m + float(artifact["reg_fmin_p15"].predict(next_df[fcols])[0]) + d_p15
                if use_log_inf:
                    raw_f = float(np.expm1(np.clip(raw_f, 0.0, 12.0)))
                    raw_m = float(np.expm1(np.clip(raw_m, 0.0, 12.0)))
                    raw_q = float(np.expm1(np.clip(raw_q, 0.0, 12.0)))
                pred_force = round(raw_f, 2)
                pred_fmin = round(raw_m, 2)
                pred_fmin_p15 = round(min(pred_fmin, raw_q), 2)
                pred_p15_margin_pct = round(((pred_fmin_p15 - spec_low) / max(spec_low, 1.0)) * 100.0, 1)
                model_used = True
                model_used_count += 1
            else:
                model_missing_count += 1

            # 无监督漂移与孤立森林异常分
            ts_days = (grp["ts"] - grp["ts"].iloc[0]).dt.total_seconds().to_numpy() / 86400.0
            drift = _ewma_cusum_drift(
                grp["z_resid"].to_numpy(dtype=float),
                ts_days,
                grp["f_min"].to_numpy(dtype=float),
                spec_low,
            )
            recent_iso = float(grp["iso_anomaly"].tail(3).mean())
            signals = list(drift["drift_signals"])
            if model_used and pred_fmin_p15 is not None and pred_p15_margin_pct is not None:
                if pred_fmin_p15 <= spec_low:
                    signals.insert(0, f"下卡保守下界({pred_fmin_p15}g)已触及规格下限({spec_low}g)")
                elif pred_p15_margin_pct < 15.0:
                    signals.insert(0, f"下卡安全裕量仅余 {pred_p15_margin_pct}%（逼近 LSL）")
                margin_risk = max(0.0, min(45.0, (25.0 - pred_p15_margin_pct) * 1.6))
            else:
                signals.insert(0, "该检验项尚未训练预测模型，仅提供过程漂移监控（无下卡力值预测）")
                obs_margin_pct = ((latest_fmin - spec_low) / max(spec_low, 1.0)) * 100.0
                margin_risk = max(0.0, min(45.0, (25.0 - obs_margin_pct) * 1.6))
            if recent_iso >= 0.65:
                signals.append("综合过程特征偏离历史常规分布")

            # 综合风险分 (0-100)：融合裕量紧迫度 + CUSUM 漂移 + 方差放大 + IsolationForest
            cusum_risk = min(25.0, drift["cusum_lower"] * 6.0)
            vol_risk = min(15.0, max(0.0, (drift["vol_ratio"] - 1.1) * 18.0))
            iso_risk = min(15.0, recent_iso * 15.0)
            risk_score = round(min(100.0, margin_risk + cusum_risk + vol_risk + iso_risk), 1)
            risk_level = "high" if risk_score >= 55 else ("medium" if risk_score >= 30 else "low")

            fb = feedback_map.get((str(eq_id), item))
            is_recent_dismissed = False
            fb_public: dict[str, Any] | None = None
            if fb:
                fb_ts_raw = str(fb.get("created_at") or "")
                try:
                    fb_dt = datetime.fromisoformat(fb_ts_raw.replace("Z", "+00:00"))
                    age_hours = (now_utc - fb_dt).total_seconds() / 3600.0
                except Exception:
                    age_hours = 999.0
                if fb.get("verdict") in {"false_positive", "resolved"} and age_hours <= 48.0:
                    is_recent_dismissed = True
                fb_public = {
                    "id": fb.get("id"),
                    "verdict": fb.get("verdict"),
                    "verdict_label": fb.get("verdict_label"),
                    "note": fb.get("note") or "",
                    "created_by": fb.get("created_by"),
                    "created_at": fb_ts_raw,
                    "is_recent_dismissed": is_recent_dismissed,
                }

            risk_level_label = (
                {"high": "高风险预警", "medium": "关注漂移", "low": "过程平稳"}[risk_level]
                if model_used
                else {"high": "高风险漂移（未建模）", "medium": "关注漂移（未建模）", "low": "仅漂移监控（未建模）"}[risk_level]
            )
            machine_alerts.append(
                {
                    "equip_id": str(eq_id),
                    "check_item": item,
                    "check_item_label": CHECK_ITEM_LABELS.get(item, item),
                    "part_model": str(latest_row["part_model_clean"]),
                    "wire_spec": str(latest_row["wire_spec_clean"]),
                    "sample_count": int(len(grp)),
                    "latest_time": latest_row["ts"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "spec_low": round(spec_low, 2),
                    "latest_force": round(latest_force, 2),
                    "latest_f_min": round(latest_fmin, 2),
                    "pred_next_force": pred_force,
                    "pred_next_fmin_p50": pred_fmin,
                    "pred_next_fmin_p15": pred_fmin_p15,
                    "pred_p15_margin_pct": pred_p15_margin_pct,
                    "ewma_z": drift["ewma_z"],
                    "cusum_lower": drift["cusum_lower"],
                    "vol_ratio": drift["vol_ratio"],
                    "slope_per_day": drift["slope_per_day"],
                    "days_to_limit": drift["days_to_limit"],
                    "iso_anomaly": round(recent_iso, 3),
                    "risk_score": risk_score,
                    "risk_level": risk_level,
                    "risk_level_label": risk_level_label,
                    "signals": signals or ["近期过程受控，裕量充足"],
                    "model_used": model_used,
                    "latest_feedback": fb_public,
                    "is_recent_dismissed": is_recent_dismissed,
                }
            )

    total_machines_unfiltered = len(machine_alerts)
    if equip_query:
        exact = [r for r in machine_alerts if r["equip_id"].lower() == equip_query]
        machine_alerts = exact if exact else [r for r in machine_alerts if equip_query in r["equip_id"].lower()]

    if total_machines_unfiltered == 0 and stale_excluded_machines > 0:
        data_status = "stale"
        data_status_message = (
            f"全部 {stale_excluded_machines} 台次机台最新抽检记录均已超过 {float(record_max_age_hours):.0f} 小时，"
            "已从当前实时告警排除，不可标为平稳。"
        )
    elif total_machines_unfiltered == 0:
        data_status = "no_valid_data"
        data_status_message = (
            f"有效可辨识机台为 0 台（共 {len(df)} 条有效数值记录，其中 {qual['unknown_equip_record_count']} 条缺少机台/工位名或单机样本不足 3 卡），不可标为平稳。"
        )
    elif qual["is_stale"]:
        data_status = "stale"
        reason_txt = "；".join(qual["stale_reasons"])
        if refresh_attempted and not refresh_succeeded:
            data_status_message = f"真实 MOM 只读刷新失败（{refresh_error}），当前展示已过期历史快照（{reason_txt}），仅作参考，不可作为平稳跳过或新增风险入账。"
        elif not is_real_mode:
            data_status_message = f"当前为模拟模式（未连接真实 MOM 接口），本地历史快照已过期（{reason_txt}），仅作历史参考。"
        else:
            data_status_message = f"当前快照已过期（{reason_txt}），仅作历史参考，不可作为平稳跳过或新增风险入账。"
    elif qual["is_incomplete"]:
        data_status = "incomplete"
        reason_txt = "；".join(qual["incomplete_reasons"])
        data_status_message = f"当前快照数据不完整（{reason_txt}），结果仅供辅助参考，不可作为平稳跳过依据。"
    else:
        data_status = "fresh"
        extra_notes: list[str] = []
        if stale_excluded_machines > 0:
            extra_notes.append(f"已排除 {stale_excluded_machines} 台次超期旧机台（未混入当前告警）")
        if qual["unknown_equip_record_count"] > 0:
            extra_notes.append(f"已跳过 {qual['unknown_equip_record_count']} 条无法辨识机台的记录")
        if model_missing_count > 0:
            extra_notes.append(f"其中 {model_missing_count} 台次尚未训练预测模型（不可判平稳）")
        data_status_message = (
            f"快照数据新鲜（{'；'.join(extra_notes)}）。"
            if extra_notes
            else "快照数据新鲜完整，可用于实时过程风险监测。"
        )

    trained = summary is not None
    # 严格要求所有纳入评估的机台均有对应模型，部分缺模型或指定机台过滤后无结果时一律不可判平稳
    filtered_model_missing = sum(1 for r in machine_alerts if not r.get("model_used"))
    model_available = trained and (len(machine_alerts) > 0) and (filtered_model_missing == 0)
    can_judge_calm = (
        (data_status == "fresh")
        and trained
        and (total_machines_unfiltered > 0)
        and (len(machine_alerts) > 0)
        and (model_missing_count == 0)
        and (filtered_model_missing == 0)
    )
    can_ingest_as_new_risk = (
        (data_status == "fresh")
        and trained
        and (len(machine_alerts) > 0)
        and (filtered_model_missing == 0)
    )

    machine_alerts.sort(
        key=lambda x: (
            1 if x["is_recent_dismissed"] else 0,
            -x["risk_score"],
            float("inf") if x["pred_p15_margin_pct"] is None else x["pred_p15_margin_pct"],
        )
    )
    high_cnt = sum(1 for r in machine_alerts if r["risk_level"] == "high")
    active_high_cnt = sum(1 for r in machine_alerts if r["risk_level"] == "high" and not r["is_recent_dismissed"])
    med_cnt = sum(1 for r in machine_alerts if r["risk_level"] == "medium")
    dismissed_cnt = sum(1 for r in machine_alerts if r["is_recent_dismissed"])
    return {
        "trained": trained,
        "model_available": model_available,
        "model_used_count": model_used_count,
        "model_missing_count": model_missing_count,
        "model_version": MODEL_VERSION,
        "equip_filter": equip_id or None,
        "data_source": "real" if is_real_mode else "mock",
        "data_status": data_status,
        "data_status_label": DATA_STATUS_LABELS.get(data_status, data_status),
        "data_status_message": data_status_message,
        "is_fresh": data_status == "fresh",
        "is_stale": data_status == "stale",
        "can_judge_calm": can_judge_calm,
        "can_ingest_as_new_risk": can_ingest_as_new_risk,
        "snapshot_fetched_at": qual["snapshot_fetched_at"],
        "latest_record_time": qual["latest_record_time"],
        "snapshot_age_hours": qual["snapshot_age_hours"],
        "record_age_hours": qual["record_age_hours"],
        "raw_record_count": raw_record_count,
        "valid_record_count": int(len(df)),
        "unknown_equip_record_count": qual["unknown_equip_record_count"],
        "stale_excluded_machines": stale_excluded_machines,
        "stale_excluded_machine_ids": stale_excluded_machine_ids,
        "missing_processes": qual["missing_processes"],
        "refresh_attempted": refresh_attempted,
        "refresh_succeeded": refresh_succeeded,
        "refresh_error": refresh_error,
        "total_machines": len(machine_alerts),
        "high_risk_count": high_cnt,
        "active_high_risk_count": active_high_cnt,
        "medium_risk_count": med_cnt,
        "dismissed_recent_count": dismissed_cnt,
        "records": machine_alerts[: max(1, int(top_k))],
        "summary": summary,
    }
