"""初始化模拟 MOM SQLite：拉力/推力，以及过站、配粉、胶材参数与 SPC 对照证据。

数据有合理波动和标签，仅用于工程闭环与演示，不是工厂真实采集。
不含真实 SMT 接口与色温标签；另写入明确标注的 SMT 模拟检验及 LED 演示案例记录，供质量分析 Agent 使用。
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 允许直接 python scripts/init_mock_mom.py
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.timeutil import to_utc_z  # noqa: E402

SCHEMA = """
CREATE TABLE IF NOT EXISTS pull_push_force (
    id INTEGER PRIMARY KEY,
    type INTEGER,
    wo_no TEXT,
    part_no TEXT,
    part_model TEXT,
    barcode TEXT,
    check_item TEXT,
    check_method TEXT,
    check_time TEXT,
    pass_force REAL,
    force REAL,
    result TEXT,
    info TEXT,
    produce_desc TEXT,
    oven_desc TEXT,
    break_point TEXT,
    machine_name TEXT,
    line_name TEXT,
    test_type INTEGER,
    batch_no TEXT
);
CREATE TABLE IF NOT EXISTS push_pull_force_standard_config (
    id INTEGER PRIMARY KEY,
    welding_wire_mode TEXT,
    material_type TEXT,
    wire_diameter REAL,
    chip_area REAL,
    test_type INTEGER,
    part_model TEXT,
    min_ok_value REAL,
    max_ok_value REAL,
    safe_point REAL
);
CREATE TABLE IF NOT EXISTS pull_push_force_test_item (
    id INTEGER PRIMARY KEY,
    test_type INTEGER,
    test_name TEXT,
    unit TEXT
);
CREATE TABLE IF NOT EXISTS pull_push_force_rule (
    id INTEGER PRIMARY KEY,
    rule_name TEXT,
    remark TEXT
);
CREATE TABLE IF NOT EXISTS pull_push_force_rule_dtl (
    id INTEGER PRIMARY KEY,
    rule_id INTEGER,
    item_name TEXT,
    item_value TEXT
);
CREATE TABLE IF NOT EXISTS push_pull_attr_config (
    id INTEGER PRIMARY KEY,
    attr_name TEXT,
    attr_code TEXT,
    remark TEXT
);
CREATE TABLE IF NOT EXISTS powder_order (
    order_no TEXT PRIMARY KEY,
    material_spec TEXT,
    order_time TEXT
);
CREATE TABLE IF NOT EXISTS powder_order_detail (
    id INTEGER PRIMARY KEY,
    order_no TEXT,
    material_name TEXT,
    target_weight REAL,
    actual_weight REAL
);
CREATE TABLE IF NOT EXISTS process_tracking (
    id INTEGER PRIMARY KEY,
    barcode TEXT,
    wo_no TEXT,
    step_code TEXT,
    step_name TEXT,
    step_seq INTEGER,
    machine_name TEXT,
    line_name TEXT,
    start_time TEXT,
    end_time TEXT,
    result TEXT,
    material_code TEXT,
    material_name TEXT,
    material_lot TEXT,
    params_json TEXT,
    remark TEXT
);
CREATE TABLE IF NOT EXISTS pull_push_force_spc_info (
    id INTEGER PRIMARY KEY,
    barcode TEXT,
    wo_no TEXT,
    part_model TEXT,
    test_type INTEGER,
    check_item TEXT,
    check_time TEXT,
    spc_value REAL,
    cl REAL,
    lcl REAL,
    ucl REAL,
    result TEXT,
    machine_name TEXT
);
"""

PRODUCTS = [
    {
        "part_model": "LED-2835-A",
        "part_no": "P-2835A",
        "welding_wire_mode": "球焊",
        "material_type": "Au",
        "wire_diameter": 25.0,
        "chip_area": 0.30,
        "wire_spec": "Au-25um",
        "product_spec": "2835 0.2W",
    },
    {
        "part_model": "LED-3030-B",
        "part_no": "P-3030B",
        "welding_wire_mode": "球焊",
        "material_type": "Au",
        "wire_diameter": 30.0,
        "chip_area": 0.45,
        "wire_spec": "Au-30um",
        "product_spec": "3030 0.5W",
    },
    {
        "part_model": "LED-5050-C",
        "part_no": "P-5050C",
        "welding_wire_mode": "楔焊",
        "material_type": "AuPd",
        "wire_diameter": 32.0,
        "chip_area": 0.80,
        "wire_spec": "AuPd-32um",
        "product_spec": "5050 1.0W",
    },
]

# test_type 基准力值（gf）与规格
TEST_SPECS = {
    # (part_model, test_type) -> min, max, safe, base
    ("LED-2835-A", 1): (40, 90, 48, 62),
    ("LED-2835-A", 2): (6, 16, 7.5, 10.5),
    ("LED-2835-A", 3): (20, 55, 25, 34),
    ("LED-3030-B", 1): (55, 110, 65, 80),
    ("LED-3030-B", 2): (8, 20, 10, 13.5),
    ("LED-3030-B", 3): (28, 70, 34, 45),
    ("LED-5050-C", 1): (70, 140, 82, 100),
    ("LED-5050-C", 2): (10, 26, 12, 16.5),
    ("LED-5050-C", 3): (35, 85, 42, 55),
}

WB_MACHINES = ["WB-01", "WB-02", "WB-03"]
PB_MACHINES = ["PB-01", "PB-02"]
LINES = ["L1", "L2", "L3"]
MACHINE_EFFECT = {"WB-01": 0.0, "WB-02": -0.06, "WB-03": 0.04, "PB-01": -0.03, "PB-02": 0.02}

POWDER_MATERIALS = [
    ("荧光粉 A", 12.0),
    ("荧光粉 B", 8.0),
    ("硅胶", 40.0),
    ("扩散粉", 3.5),
]


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def seed_pull(conn: sqlite3.Connection, rng: random.Random, n: int) -> None:
    conn.execute("DELETE FROM pull_push_force_test_item")
    conn.executemany(
        "INSERT INTO pull_push_force_test_item(id, test_type, test_name, unit) VALUES (?,?,?,?)",
        [(1, 1, "管芯推力", "gf"), (2, 2, "金线拉力", "gf"), (3, 3, "金球推力", "gf")],
    )
    conn.execute("DELETE FROM push_pull_force_standard_config")
    std_id = 1
    standards = []
    for prod in PRODUCTS:
        for test_type in (1, 2, 3):
            mn, mx, safe, _ = TEST_SPECS[(prod["part_model"], test_type)]
            standards.append(
                (
                    std_id,
                    prod["welding_wire_mode"],
                    prod["material_type"],
                    prod["wire_diameter"],
                    prod["chip_area"],
                    test_type,
                    prod["part_model"],
                    mn,
                    mx,
                    safe,
                )
            )
            std_id += 1
    conn.executemany(
        """INSERT INTO push_pull_force_standard_config
        (id, welding_wire_mode, material_type, wire_diameter, chip_area, test_type, part_model, min_ok_value, max_ok_value, safe_point)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        standards,
    )
    conn.execute("DELETE FROM pull_push_force_rule")
    conn.execute("DELETE FROM pull_push_force_rule_dtl")
    conn.execute("INSERT INTO pull_push_force_rule(id, rule_name, remark) VALUES (1, 'DEMO默认拉力规则', '演示用，非工厂正式标准')")
    conn.executemany(
        "INSERT INTO pull_push_force_rule_dtl(id, rule_id, item_name, item_value) VALUES (?,?,?,?)",
        [(1, 1, "判定方式", "对照 minOkValue/maxOkValue"), (2, 1, "单位", "gf")],
    )
    conn.execute("DELETE FROM push_pull_attr_config")
    conn.executemany(
        "INSERT INTO push_pull_attr_config(id, attr_name, attr_code, remark) VALUES (?,?,?,?)",
        [
            (1, "焊线方式", "weldingWireMode", "属性配置"),
            (2, "线材材质", "materialType", "属性配置"),
            (3, "线径", "wireDiameter", "um"),
        ],
    )

    # 工单与批次
    start = datetime(2026, 10, 8, 1, 0, tzinfo=timezone.utc)
    n_wo = 36
    work_orders = []
    for i in range(n_wo):
        prod = PRODUCTS[i % len(PRODUCTS)]
        raw = f"5101-2610{1000 + i}"
        # 部分带 -01 后缀，对齐时需去掉
        wo = raw + ("-01" if i % 4 == 0 else "")
        batch = f"B2610{20 + i // 3}"
        work_orders.append({"wo": wo, "wo_key": raw, "prod": prod, "batch": batch, "idx": i})

    # 约 40% 工单有配粉；另放一个已知无配粉的例子
    conn.execute("DELETE FROM powder_order")
    conn.execute("DELETE FROM powder_order_detail")
    powder_ids = 1
    for wo in work_orders:
        if wo["idx"] % 5 == 0:
            continue  # 无配粉
        if wo["idx"] == 1:
            continue
        order_no = wo["wo_key"]
        conn.execute(
            "INSERT OR REPLACE INTO powder_order(order_no, material_spec, order_time) VALUES (?,?,?)",
            (order_no, wo["prod"]["part_model"], to_utc_z(start + timedelta(days=wo["idx"]))),
        )
        # 部分工单实称偏差更大，拉力会略偏低
        noisy = wo["idx"] % 7 == 0
        for mat, target in POWDER_MATERIALS:
            rel = rng.gauss(0, 0.06 if noisy else 0.015)
            actual = max(0.1, target * (1 + rel))
            conn.execute(
                "INSERT INTO powder_order_detail(id, order_no, material_name, target_weight, actual_weight) VALUES (?,?,?,?,?)",
                (powder_ids, order_no, mat, target, round(actual, 3)),
            )
            powder_ids += 1

    conn.execute(
        "INSERT OR REPLACE INTO powder_order(order_no, material_spec, order_time) VALUES (?,?,?)",
        ("NO-POWDER-PLACEHOLDER", "N/A", to_utc_z(start)),
    )
    # 文档中的例子：5101-261126024 为 0 条配粉，写入工单但不写 detail
    # （拉力数据里也会放几条该工单）

    conn.execute("DELETE FROM pull_push_force")
    rid = 1
    # 额外无配粉工单
    extra_wo = {
        "wo": "5101-261126024",
        "wo_key": "5101-261126024",
        "prod": PRODUCTS[0],
        "batch": "B261126",
        "idx": 99,
    }
    work_orders.append(extra_wo)

    for i in range(n):
        wo = work_orders[i % len(work_orders)]
        prod = wo["prod"]
        # type: 约三分之一固晶推力相关记为 PB，其余 WB；部分行 type 置空，符合现场「行内 type 常为 null」
        test_type = [1, 2, 3][i % 3]
        if test_type == 1:
            process_type = 2  # 固晶推力更常见于 PB
            machine = PB_MACHINES[i % len(PB_MACHINES)]
        else:
            process_type = 1
            machine = WB_MACHINES[i % len(WB_MACHINES)]
        type_value = None if i % 11 == 0 else process_type
        line = LINES[i % len(LINES)]
        mn, mx, safe, base = TEST_SPECS[(prod["part_model"], test_type)]
        # 生成与特征相关的力值
        effect = MACHINE_EFFECT[machine]
        batch_effect = -0.04 if wo["batch"].endswith("0") else 0.01
        powder_effect = 0.0
        if wo["idx"] % 7 == 0 and wo["idx"] != 99:
            powder_effect = -0.05
        if wo["wo_key"] == "5101-261126024":
            powder_effect = 0.0
        diameter_effect = (prod["wire_diameter"] - 28) / 80
        noise = rng.gauss(0, 0.07)
        # 人为注入少量超限与近边界，保证演示有三类状态
        spike = 0.0
        roll = rng.random()
        if roll < 0.09:
            spike = -0.48  # 偏低超限
        elif roll < 0.13:
            spike = 0.42
        elif roll < 0.23:
            spike = -0.16  # 接近下限
        force = base * (1 + effect + batch_effect + powder_effect + diameter_effect + noise + spike)
        force = max(0.5, round(force, 3))
        result = "OK" if mn <= force <= mx else "NG"
        check_item = {1: "管芯推力", 2: "金线拉力", 3: "金球推力"}[test_type]
        ts = start + timedelta(hours=i * 1.6, minutes=rng.randint(0, 40))
        barcode = f"BC{100000 + i}"
        info = {
            "批单号": wo["batch"],
            "产品规格": prod["product_spec"],
            "线材规格": prod["wire_spec"],
            "生产机台": machine,
            "测试标准": f"{mn}-{mx}gf",
            "焊线方式": prod["welding_wire_mode"],
            "线材材质": prod["material_type"],
            "线径": prod["wire_diameter"],
            "芯片面积": prod["chip_area"],
        }
        conn.execute(
            """INSERT INTO pull_push_force(
                id, type, wo_no, part_no, part_model, barcode, check_item, check_method,
                check_time, pass_force, force, result, info, produce_desc, oven_desc,
                break_point, machine_name, line_name, test_type, batch_no
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rid,
                type_value,
                wo["wo"],
                prod["part_no"],
                prod["part_model"],
                barcode,
                check_item,
                "破坏性抽检",
                to_utc_z(ts),
                mn,  # passForce 作对照，不作为训练特征
                force,
                result,
                json.dumps(info, ensure_ascii=False),
                "正产",
                None,
                "线颈" if test_type == 2 and result == "NG" else "焊点",
                machine,
                line,
                test_type,
                wo["batch"],
            ),
        )
        rid += 1
    conn.commit()


def seed_tracking_and_spc(conn: sqlite3.Connection, rng: random.Random) -> None:
    """为每条拉力检测条码生成 PB/WB/PC 过站，以及 SPC 对照单值。

    固晶/点胶带胶材与参数；焊线步骤只记录机台与过站结果，不编造超声/键合力/时间/线弧/程序号。
    """
    conn.execute("DELETE FROM process_tracking")
    conn.execute("DELETE FROM pull_push_force_spc_info")
    rows = conn.execute(
        "SELECT id, barcode, wo_no, part_model, test_type, check_item, check_time, force, result, machine_name, line_name FROM pull_push_force"
    ).fetchall()
    step_id = 1
    spc_id = 1
    glue_pb = [("DA-108", "固晶胶 DA-108"), ("DA-212", "固晶胶 DA-212")]
    glue_pc = [("PC-SIL-A", "点胶硅胶 A"), ("PC-PHOS-B", "点胶荧光胶 B")]
    for rec in rows:
        _id, barcode, wo_no, part_model, test_type, check_item, check_time, force, result, machine, line = rec
        from datetime import datetime, timezone
        from app.timeutil import parse_utc, to_utc_z

        end = parse_utc(check_time) or datetime(2026, 11, 1, tzinfo=timezone.utc)
        # 过站发生在拉力检测之前
        pb_start = end - timedelta(hours=8, minutes=rng.randint(0, 40))
        pb_end = pb_start + timedelta(minutes=rng.randint(8, 20))
        wb_start = pb_end + timedelta(hours=1, minutes=rng.randint(5, 50))
        wb_end = wb_start + timedelta(minutes=rng.randint(6, 18))
        pc_start = wb_end + timedelta(hours=1, minutes=rng.randint(5, 40))
        pc_end = pc_start + timedelta(minutes=rng.randint(6, 16))
        pb_mat = glue_pb[abs(hash(barcode)) % len(glue_pb)]
        pc_mat = glue_pc[abs(hash(barcode)) % len(glue_pc)]
        pb_params = {
            "cure_temp_c": 150 if "108" in pb_mat[0] else 160,
            "cure_time_min": 90 if "108" in pb_mat[0] else 75,
            "glue_weight_mg": round(rng.uniform(1.6, 2.8), 3),
        }
        pc_params = {
            "dispense_weight_mg": round(rng.uniform(8.0, 16.0), 3),
            "resin_temp_c": round(rng.uniform(24, 32), 1),
        }
        # 少数条码缺失点胶过站，便于演示证据缺口
        include_pc = (int(barcode.replace("BC", "") or 0) % 17) != 0
        steps = [
            ("PB", "固晶", 1, "PB-01" if machine.startswith("PB") else "PB-02", pb_start, pb_end, pb_mat, pb_params, "固晶胶物料与固化参数，仅对照"),
            ("WB", "焊线", 2, machine if str(machine).startswith("WB") else "WB-01", wb_start, wb_end, (None, None), {}, "现场未做数采，无焊线机设定参数；本周不作为特征，不编造超声/键合力/时间/线弧/程序号"),
        ]
        if include_pc:
            steps.append(("PC", "点胶", 3, "PC-01", pc_start, pc_end, pc_mat, pc_params, "点胶物料与参数仅作对照，不用于色温预测"))
        for code, name, seq, eqp, st, et, mat, params, remark in steps:
            conn.execute(
                """INSERT INTO process_tracking(
                    id, barcode, wo_no, step_code, step_name, step_seq, machine_name, line_name,
                    start_time, end_time, result, material_code, material_name, material_lot, params_json, remark
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    step_id,
                    barcode,
                    wo_no,
                    code,
                    name,
                    seq,
                    eqp,
                    line,
                    to_utc_z(st),
                    to_utc_z(et),
                    "OK",
                    mat[0],
                    mat[1],
                    None if not mat[0] else f"LOT-{mat[0]}-{barcode[-4:]}",
                    json.dumps(params, ensure_ascii=False) if params else None,
                    remark,
                ),
            )
            step_id += 1

        # SPC 单值：与检测力值同源对照，略加噪声，带控制限
        specs = {
            1: (62, 40, 90),
            2: (12, 6, 20),
            3: (40, 20, 70),
        }
        cl, lcl, ucl = {1: (62, 45, 85), 2: (12, 7, 18), 3: (42, 24, 65)}[int(test_type)]
        # 按产品略作区分：使用检测 force 作为单值主体
        spc_value = round(float(force) + rng.gauss(0, 0.15), 3)
        spc_result = "OK" if lcl <= spc_value <= ucl else "NG"
        conn.execute(
            """INSERT INTO pull_push_force_spc_info(
                id, barcode, wo_no, part_model, test_type, check_item, check_time,
                spc_value, cl, lcl, ucl, result, machine_name
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                spc_id, barcode, wo_no, part_model, test_type, check_item, check_time,
                spc_value, cl, lcl, ucl, spc_result, machine,
            ),
        )
        spc_id += 1
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化模拟 MOM")
    parser.add_argument("--force", action="store_true", help="覆盖已有库")
    parser.add_argument("--pull-n", type=int, default=900)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    settings = get_settings()
    path = Path(settings.mock_mom_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not args.force:
        path.unlink()
    elif path.exists() and args.force:
        path.unlink()
    conn = sqlite3.connect(str(path))
    try:
        init_schema(conn)
        rng = random.Random(args.seed)
        seed_pull(conn, rng, args.pull_n)
        seed_tracking_and_spc(conn, rng)
        pull_n = conn.execute("SELECT COUNT(*) FROM pull_push_force").fetchone()[0]
        ng = conn.execute("SELECT COUNT(*) FROM pull_push_force WHERE result='NG'").fetchone()[0]
        steps = conn.execute("SELECT COUNT(*) FROM process_tracking").fetchone()[0]
        missing_pc = conn.execute(
            "SELECT COUNT(DISTINCT barcode) FROM pull_push_force WHERE barcode NOT IN (SELECT barcode FROM process_tracking WHERE step_code='PC')"
        ).fetchone()[0]
        powder = conn.execute("SELECT COUNT(*) FROM powder_order_detail").fetchone()[0]
        spc_n = conn.execute("SELECT COUNT(*) FROM pull_push_force_spc_info").fetchone()[0]
        from scripts.seed_quality_cases import ensure_quality_demo_data
        demo = ensure_quality_demo_data(path)
        print(f"模拟 MOM 已写入 {path}")
        print(f"  拉力/推力: {pull_n} 条, NG={ng}")
        print(f"  过站步骤: {steps} 条, 缺 PC 点胶条码 {missing_pc} 个")
        print(f"  配粉明细: {powder} 条; SPC 单值: {spc_n} 条")
        print(f"  质量演示案例: SMT {demo['smt']} 条, LED 附加 {demo['led']} 条（均为模拟/演示）")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
