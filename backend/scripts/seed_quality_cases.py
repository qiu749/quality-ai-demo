"""写入两个演示质量案例所需的模拟数据，不覆盖已有拉力主数据。

案例 A：SMT 近 24 小时设备不良集中（仅模拟，无真实 SPI/AOI 接口）。
案例 B：LED 近一周物料批次导致良率下降（附加演示拉力记录 + 配粉/过站）。
数据均标注为 Demo，不是工厂真实采集。
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.timeutil import to_utc_z  # noqa: E402

SHANGHAI = ZoneInfo("Asia/Shanghai")

# 演示时钟锚定在 2026-12-01 16:00 上海，使「最近 24 小时 / 最近一周」稳定可测。
DEMO_NOW = datetime(2026, 12, 1, 16, 0, tzinfo=SHANGHAI)
SMT_START = DEMO_NOW - timedelta(hours=24)
LED_START = DEMO_NOW - timedelta(days=7)

SMT_SCHEMA = """
CREATE TABLE IF NOT EXISTS smt_inspection (
    id INTEGER PRIMARY KEY,
    inspect_time TEXT,
    line_name TEXT,
    machine_name TEXT,
    process_name TEXT,
    part_model TEXT,
    wo_no TEXT,
    barcode TEXT,
    batch_no TEXT,
    material_lot TEXT,
    result TEXT,
    defect_type TEXT,
    defect_qty INTEGER,
    demo_case TEXT,
    remark TEXT
);
"""

LED_WO = "5101-261128901"
LED_WO_KEY = "5101-261128901"
LED_BATCH = "LOT-DEMO-GLUE-09"
LED_BARCODE_PREFIX = "DEMO-LED-"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SMT_SCHEMA)
    conn.commit()


def seed_smt_equipment_case(conn: sqlite3.Connection, rng: random.Random) -> int:
    conn.execute("DELETE FROM smt_inspection WHERE demo_case = ?", ("smt-equipment-concentration",))
    machines_ok = ["SMT-A01", "SMT-A02", "SMT-A03"]
    bad_machine = "SMT-M07"
    line = "SMT-L1"
    products = ["PCB-8801A", "PCB-8801A", "PCB-6620B"]
    lot = "PAC-1405"  # 同一物料批次，避免被判成物料问题
    rows = []
    rid = 20000
    # 正常机台：约 24 小时内各 40 条，良率约 97%+
    for machine in machines_ok:
        for i in range(40):
            ts = SMT_START + timedelta(minutes=20 * i + rng.randint(0, 8), seconds=int(rng.randint(0, 40)))
            ng = rng.random() < 0.02
            defect = rng.choice(["少锡", "偏移"]) if ng else ""
            rows.append(
                (
                    rid,
                    to_utc_z(ts.astimezone(timezone.utc)),
                    line,
                    machine,
                    "回流焊后 AOI（模拟）",
                    products[i % len(products)],
                    f"WO-SMT-8801",
                    f"DEMO-SMT-{machine}-{i:03d}",
                    "B-SMT-221",
                    lot,
                    "NG" if ng else "OK",
                    defect,
                    1 if ng else 0,
                    "smt-equipment-concentration",
                    "DEMO 模拟检验，不是真实 SPI/AOI 接口数据",
                )
            )
            rid += 1
    # 异常机台：40 条，约 30% NG，不良集中在桥连、少锡
    for i in range(40):
        ts = SMT_START + timedelta(minutes=22 * i + 5, seconds=int(rng.randint(0, 40)))
        ng = i < 13 or rng.random() < 0.08
        defect = ["桥连", "桥连", "少锡", "桥连"][i % 4] if ng else ""
        rows.append(
            (
                rid,
                to_utc_z(ts.astimezone(timezone.utc)),
                line,
                bad_machine,
                "回流焊后 AOI（模拟）",
                "PCB-8801A",
                "WO-SMT-8801",
                f"DEMO-SMT-{bad_machine}-{i:03d}",
                "B-SMT-221",
                lot,
                "NG" if ng else "OK",
                defect,
                1 if ng else 0,
                "smt-equipment-concentration",
                "DEMO 模拟检验：设备集中不良",
            )
        )
        rid += 1
    conn.executemany(
        """INSERT INTO smt_inspection(
            id, inspect_time, line_name, machine_name, process_name, part_model,
            wo_no, barcode, batch_no, material_lot, result, defect_type, defect_qty, demo_case, remark
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        rows,
    )
    conn.commit()
    return len(rows)


def seed_led_material_case(conn: sqlite3.Connection, rng: random.Random) -> int:
    conn.execute("DELETE FROM pull_push_force WHERE barcode LIKE ?", (LED_BARCODE_PREFIX + "%",))
    conn.execute("DELETE FROM process_tracking WHERE barcode LIKE ?", (LED_BARCODE_PREFIX + "%",))
    conn.execute("DELETE FROM powder_order WHERE order_no = ?", (LED_WO_KEY,))
    conn.execute("DELETE FROM powder_order_detail WHERE order_no = ?", (LED_WO_KEY,))
    conn.execute("DELETE FROM pull_push_force_spc_info WHERE barcode LIKE ?", (LED_BARCODE_PREFIX + "%",))

    # 配粉实称偏差偏大（演示）
    conn.execute(
        "INSERT OR REPLACE INTO powder_order(order_no, material_spec, order_time) VALUES (?,?,?)",
        (LED_WO_KEY, "LED-2835-A 演示配粉", to_utc_z(LED_START.astimezone(timezone.utc))),
    )
    details = [
        ("荧光粉 A", 12.0, 14.8),
        ("荧光粉 B", 8.0, 10.1),
        ("硅胶", 40.0, 39.2),
        ("扩散粉", 3.5, 3.4),
    ]
    for i, (name, target, actual) in enumerate(details, start=90001):
        conn.execute(
            "INSERT INTO powder_order_detail(id, order_no, material_name, target_weight, actual_weight) VALUES (?,?,?,?,?)",
            (i, LED_WO_KEY, name, target, actual),
        )

    machines = ["PB-01", "PB-02", "WB-01"]
    # 前半周对照：较高合格率
    rows = []
    rid = 30000
    step_id = 80000
    for day in range(0, 4):  # Nov 24-27
        for i in range(12):
            machine = machines[i % 3]
            process_type = 2 if machine.startswith("PB") else 1
            test_type = 1 if process_type == 2 else 2
            ts = LED_START + timedelta(days=day, hours=1 + i, minutes=rng.randint(0, 20))
            mn, mx = (40, 90) if test_type == 1 else (6, 16)
            ng = rng.random() < 0.05
            if test_type == 1:
                force = 28.0 if ng else 62.5
            else:
                force = 3.5 if ng else 11.2
            result = "NG" if ng else "OK"
            barcode = f"{LED_BARCODE_PREFIX}B{day:02d}{i:02d}"
            rows.append((rid, ts, machine, process_type, test_type, barcode, force, result, mn, mx, f"B-LED-OK-{day}", "对照期演示记录"))
            rid += 1

    # 后半周：同一物料批次在多台设备上大量 NG，拉动整体良率下降
    for day in range(4, 8):
        for i in range(16):
            machine = machines[i % 3]
            process_type = 2 if machine.startswith("PB") else 1
            test_type = 1 if process_type == 2 else 2
            ts = LED_START + timedelta(days=day, hours=1 + i, minutes=rng.randint(0, 20))
            mn, mx = (40, 90) if test_type == 1 else (6, 16)
            ng = i % 2 == 0 or rng.random() < 0.25
            if test_type == 1:
                force = 27.0 if ng else 63.0
            else:
                force = 3.2 if ng else 11.0
            result = "NG" if ng else "OK"
            barcode = f"{LED_BARCODE_PREFIX}D{day:02d}{i:02d}"
            rows.append((rid, ts, machine, process_type, test_type, barcode, force, result, mn, mx, LED_BATCH, "物料批次演示异常记录"))
            rid += 1

    info_base = {
        "产品规格": "2835 0.2W",
        "线材规格": "Au-25um",
        "焊线方式": "球焊",
        "线材材质": "Au",
        "线径": 25.0,
        "芯片面积": 0.30,
        "测试项目": "管芯推力",
    }
    insert_rows = []
    tracking = []
    for rec in rows:
        rid_, ts, machine, process_type, test_type, barcode, force, result, mn, mx, batch, remark = rec
        check_item = {1: "管芯推力", 2: "金线拉力", 3: "金球推力"}[test_type]
        info = dict(info_base)
        info["批单号"] = batch
        info["生产机台"] = machine
        info["测试项目"] = check_item
        insert_rows.append(
            (
                rid_,
                process_type,
                LED_WO,
                "P-2835A",
                "LED-2835-A",
                barcode,
                check_item,
                "破坏性抽检",
                to_utc_z(ts.astimezone(timezone.utc)),
                mn,
                force,
                result,
                json.dumps(info, ensure_ascii=False),
                remark,
                None,
                "焊点" if result == "NG" else "正常",
                machine,
                "L1",
                test_type,
                batch,
            )
        )
        # 过站：固晶/焊线带物料批次；点胶步骤保留，便于追溯而不是缺失
        base_t = ts - timedelta(hours=3)
        steps = [
            ("PB", "固晶", 1, "PB-01" if process_type == 2 else "PB-02", "CHIP-DEMO", "芯片", LED_BATCH, {"purpose": "对照，非正式设定参数"}),
            ("WB", "焊线", 2, "WB-01", "WIRE-DEMO", "金线", "LOT-WIRE-11", {}),
            ("PC", "点胶", 3, "PC-01", "GLUE-DEMO", "固晶胶/点胶", LED_BATCH, {"qty": "演示用量"}),
        ]
        for seq, step in enumerate(steps, start=1):
            code, name, _s, eqp, mat_code, mat_name, mat_lot, params = step
            tracking.append(
                (
                    step_id,
                    barcode,
                    LED_WO,
                    code,
                    name,
                    seq,
                    eqp,
                    "L1",
                    to_utc_z((base_t + timedelta(hours=seq)).astimezone(timezone.utc)),
                    to_utc_z((base_t + timedelta(hours=seq, minutes=20)).astimezone(timezone.utc)),
                    "OK",
                    mat_code,
                    mat_name,
                    mat_lot,
                    json.dumps(params, ensure_ascii=False) if params else None,
                    "DEMO 过站",
                )
            )
            step_id += 1

    conn.executemany(
        """INSERT INTO pull_push_force(
            id, type, wo_no, part_no, part_model, barcode, check_item, check_method,
            check_time, pass_force, force, result, info, produce_desc, oven_desc,
            break_point, machine_name, line_name, test_type, batch_no
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        insert_rows,
    )
    # 为演示记录补 SPC 对照，避免详情证据因最新记录无 SPC 而空缺
    spc_rows = []
    for rec in insert_rows:
        rid_, typ, wo, part_no, part_model, barcode, check_item, method, check_time, mn, force, result, *_rest = rec
        test_type = rec[18]
        machine = rec[16]
        cl, lcl, ucl = (62, 45, 85) if int(test_type) == 1 else (12, 7, 18)
        spc_rows.append((rid_ + 50000, barcode, wo, part_model, test_type, check_item, check_time, force, cl, lcl, ucl, result, machine))
    if spc_rows:
        conn.executemany(
            """INSERT INTO pull_push_force_spc_info(
                id, barcode, wo_no, part_model, test_type, check_item, check_time,
                spc_value, cl, lcl, ucl, result, machine_name
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            spc_rows,
        )

    conn.executemany(
        """INSERT INTO process_tracking(
            id, barcode, wo_no, step_code, step_name, step_seq, machine_name, line_name,
            start_time, end_time, result, material_code, material_name, material_lot, params_json, remark
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        tracking,
    )
    conn.commit()
    return len(insert_rows)


def ensure_quality_demo_data(db_path: Path | None = None) -> dict[str, int]:
    settings = get_settings()
    path = Path(db_path or settings.mock_mom_db)
    conn = _connect(path)
    try:
        # 拉力主表必须已存在
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "pull_push_force" not in tables:
            raise RuntimeError(f"模拟 MOM 尚未初始化: {path}。请先运行 python -m scripts.init_mock_mom")
        ensure_schema(conn)
        rng = random.Random(42)
        smt_n = seed_smt_equipment_case(conn, rng)
        led_n = seed_led_material_case(conn, rng)
        return {"smt": smt_n, "led": led_n, "db": str(path)}
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="写入质量分析演示案例数据（不覆盖已有主数据）")
    parser.add_argument("--db", default="", help="模拟 MOM sqlite 路径，默认使用配置")
    args = parser.parse_args()
    info = ensure_quality_demo_data(Path(args.db) if args.db else None)
    print(f"演示案例数据已写入 {info['db']}: SMT {info['smt']} 条, LED 附加 {info['led']} 条")


if __name__ == "__main__":
    main()
