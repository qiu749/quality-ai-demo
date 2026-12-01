"""模拟 MOM：对 SQLite 做真实查询，不在内存里硬编码业务结果。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.core.providers.base import ProviderResult
from app.core.providers.normalize import (
    normalize_pull_record,
    normalize_standard,
    normalize_wo_no,
    powder_feature_dict,
)
from app.timeutil import parse_utc


def _connect(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"模拟 MOM 库不存在: {db_path}。请先运行 python -m scripts.init_mock_mom"
        )
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


class MockMOMProvider:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.source = "mock"
        self.source_label = "模拟 MOM"
        self._standards_cache: list[dict[str, Any]] | None = None

    def health(self) -> dict[str, Any]:
        path = Path(self.settings.mock_mom_db)
        ok = path.exists()
        return {
            "connected": ok,
            "source": self.source,
            "source_label": self.source_label,
            "db": str(path),
            "message": "模拟 MOM 就绪" if ok else "模拟 MOM 库未初始化",
        }

    def _standards(self, conn: sqlite3.Connection) -> list[dict[str, Any]]:
        if self._standards_cache is None:
            raw = _rows(conn, "SELECT * FROM push_pull_force_standard_config")
            self._standards_cache = [normalize_standard(r) for r in raw]
        return self._standards_cache

    def _enrich_pull(self, conn: sqlite3.Connection, raw: dict[str, Any]) -> dict[str, Any]:
        rec = normalize_pull_record(raw, self._standards(conn))
        powder = self._powder(conn, rec.get("wo_no"))
        rec.update(powder)
        return rec

    def _powder(self, conn: sqlite3.Connection, wo_no: str | None) -> dict[str, Any]:
        key = normalize_wo_no(wo_no)
        empty = powder_feature_dict([], key)
        if not key:
            return empty
        orders = _rows(conn, "SELECT * FROM powder_order WHERE order_no = ?", (key,))
        if not orders:
            return empty
        details = _rows(conn, "SELECT * FROM powder_order_detail WHERE order_no = ?", (key,))
        return powder_feature_dict(details, key)

    def list_pull_force(
        self,
        *,
        process_type: int | None = None,
        wo_no: str | None = None,
        barcode: str | None = None,
        test_type: int | None = None,
        current: int = 1,
        size: int = 50,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> ProviderResult:
        conn = _connect(self.settings.mock_mom_db)
        try:
            where = ["1=1"]
            params: list[Any] = []
            if process_type is not None:
                where.append("type = ?")
                params.append(process_type)
            if wo_no:
                where.append("(wo_no = ? OR wo_no = ?)")
                params.extend([wo_no, normalize_wo_no(wo_no)])
            if barcode:
                where.append("barcode = ?")
                params.append(barcode)
            if test_type is not None:
                where.append("test_type = ?")
                params.append(test_type)
            sql = f"SELECT * FROM pull_push_force WHERE {' AND '.join(where)} ORDER BY check_time DESC"
            raw = _rows(conn, sql, tuple(params))
            if start_time or end_time:
                start = parse_utc(start_time) if start_time else None
                end = parse_utc(end_time) if end_time else None
                filtered = []
                for row in raw:
                    ts = parse_utc(row.get("check_time"))
                    if start and ts and ts < start:
                        continue
                    if end and ts and ts > end:
                        continue
                    filtered.append(row)
                raw = filtered
            total = len(raw)
            start_idx = max(current - 1, 0) * size
            page = raw[start_idx : start_idx + size]
            records = [self._enrich_pull(conn, r) for r in page]
            return ProviderResult(
                records=records,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=total,
                message="模拟 MOM 查询成功",
            )
        finally:
            conn.close()

    def iter_pull_force(self) -> list[dict[str, Any]]:
        conn = _connect(self.settings.mock_mom_db)
        try:
            raw = _rows(conn, "SELECT * FROM pull_push_force ORDER BY check_time ASC")
            return [self._enrich_pull(conn, r) for r in raw]
        finally:
            conn.close()

    def get_pull_force(self, record_id: str | int) -> dict[str, Any] | None:
        conn = _connect(self.settings.mock_mom_db)
        try:
            rows = _rows(conn, "SELECT * FROM pull_push_force WHERE id = ?", (record_id,))
            if not rows:
                return None
            return self._enrich_pull(conn, rows[0])
        finally:
            conn.close()

    def list_standards(self) -> ProviderResult:
        conn = _connect(self.settings.mock_mom_db)
        try:
            raw = [normalize_standard(r) for r in _rows(conn, "SELECT * FROM push_pull_force_standard_config")]
            return ProviderResult(
                records=raw,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=len(raw),
            )
        finally:
            conn.close()

    def get_powder_features(self, wo_no: str | None) -> dict[str, Any] | None:
        conn = _connect(self.settings.mock_mom_db)
        try:
            return self._powder(conn, wo_no)
        finally:
            conn.close()

    def get_powder_details(self, wo_no: str | None) -> dict[str, Any]:
        key = normalize_wo_no(wo_no)
        conn = _connect(self.settings.mock_mom_db)
        try:
            if not key:
                return {
                    "matched": False,
                    "wo_no": wo_no,
                    "order_no": None,
                    "items": [],
                    "features": powder_feature_dict([], None),
                    "message": "工单号为空，无法对齐配粉 OrderNo",
                }
            orders = _rows(conn, "SELECT * FROM powder_order WHERE order_no = ?", (key,))
            details = _rows(conn, "SELECT * FROM powder_order_detail WHERE order_no = ?", (key,))
            items = [
                {
                    "material_name": d.get("material_name"),
                    "target_weight": d.get("target_weight"),
                    "actual_weight": d.get("actual_weight"),
                    "abs_dev": None
                    if d.get("target_weight") is None or d.get("actual_weight") is None
                    else abs(float(d["actual_weight"]) - float(d["target_weight"])),
                }
                for d in details
            ]
            matched = bool(orders) and bool(details)
            features = powder_feature_dict(details, key)
            if matched:
                message = f"已对齐配粉 OrderNo={key}（工单去后缀 -01）"
            elif orders and not details:
                message = f"工单 {wo_no} 对齐到 OrderNo={key}，但配粉明细为 0 条"
            else:
                message = f"工单 {wo_no}（对齐键 {key}）没有配粉记录"
            return {
                "matched": matched,
                "wo_no": wo_no,
                "order_no": key,
                "material_spec": orders[0].get("material_spec") if orders else None,
                "items": items,
                "features": features,
                "message": message,
            }
        finally:
            conn.close()

    def get_process_tracking(self, barcode: str) -> ProviderResult:
        conn = _connect(self.settings.mock_mom_db)
        try:
            raw = _rows(
                conn,
                "SELECT * FROM process_tracking WHERE barcode = ? ORDER BY step_seq ASC, start_time ASC",
                (barcode,),
            )
            steps = [_normalize_step(r) for r in raw]
            missing = [code for code in ("PB", "WB", "PC") if not any(s.get("step_code") == code for s in steps)]
            gaps = []
            if missing:
                gaps.append("缺失过站步骤: " + "、".join(missing))
            gaps.append("现场未做数采，焊线步骤不含超声/键合力/时间/线弧/程序号等机台设定参数，本周不作为特征，不编造")
            return ProviderResult(
                records=steps,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=len(steps),
                message="模拟全流程过站（PB 固晶 / WB 焊线 / PC 点胶）" if steps else f"条码 {barcode} 无过站记录",
                gaps=gaps,
                extras={"barcode": barcode, "missing_steps": missing},
            )
        finally:
            conn.close()

    def list_spc(
        self,
        *,
        barcode: str | None = None,
        wo_no: str | None = None,
        test_type: int | None = None,
    ) -> ProviderResult:
        conn = _connect(self.settings.mock_mom_db)
        try:
            where = ["1=1"]
            params: list[Any] = []
            if barcode:
                where.append("barcode = ?")
                params.append(barcode)
            if wo_no:
                where.append("(wo_no = ? OR wo_no = ?)")
                params.extend([wo_no, normalize_wo_no(wo_no)])
            if test_type is not None:
                where.append("test_type = ?")
                params.append(test_type)
            raw = _rows(
                conn,
                f"SELECT * FROM pull_push_force_spc_info WHERE {' AND '.join(where)} ORDER BY check_time DESC",
                tuple(params),
            )
            records = [_normalize_spc(r) for r in raw]
            return ProviderResult(
                records=records,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=len(records),
                message="SPC 单值仅作对照与规则核查，不是机台设定参数，也不是色温标签",
                gaps=["SPC 单值不可当作焊线机设定参数"],
            )
        finally:
            conn.close()


def _normalize_step(row: dict[str, Any]) -> dict[str, Any]:
    import json

    params = row.get("params_json")
    if isinstance(params, str) and params:
        try:
            params = json.loads(params)
        except json.JSONDecodeError:
            params = {"raw": params}
    elif not params:
        params = {}
    return {
        "id": row.get("id"),
        "barcode": row.get("barcode"),
        "wo_no": row.get("wo_no"),
        "step_code": row.get("step_code"),
        "step_name": row.get("step_name"),
        "step_seq": row.get("step_seq"),
        "machine_name": row.get("machine_name"),
        "line_name": row.get("line_name"),
        "start_time": row.get("start_time"),
        "end_time": row.get("end_time"),
        "result": row.get("result"),
        "material_code": row.get("material_code"),
        "material_name": row.get("material_name"),
        "material_lot": row.get("material_lot"),
        "params": params,
        "remark": row.get("remark"),
    }


def _normalize_spc(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "barcode": row.get("barcode"),
        "wo_no": row.get("wo_no"),
        "part_model": row.get("part_model"),
        "test_type": row.get("test_type"),
        "check_item": row.get("check_item"),
        "check_time": row.get("check_time"),
        "spc_value": row.get("spc_value"),
        "cl": row.get("cl"),
        "lcl": row.get("lcl"),
        "ucl": row.get("ucl"),
        "result": row.get("result"),
        "machine_name": row.get("machine_name"),
        "role": "对照单值，非正式设定参数",
    }
