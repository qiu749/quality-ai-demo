"""场景常量、字段语义与演示声明。"""

from __future__ import annotations

SCENARIO_PULL_FORCE = "pull_force"

PROCESS_TYPE_WB = 1  # 焊线
PROCESS_TYPE_PB = 2  # 固晶

PROCESS_TYPE_LABEL = {1: "WB 焊线", 2: "PB 固晶"}

TEST_TYPE_DIE_PUSH = 1  # 管芯推力
TEST_TYPE_WIRE_PULL = 2  # 金线拉力
TEST_TYPE_BALL_PUSH = 3  # 金球推力

TEST_TYPE_LABEL = {
    1: "管芯推力",
    2: "金线拉力",
    3: "金球推力",
}

STEP_LABEL = {"PB": "固晶", "WB": "焊线", "PC": "点胶"}

STATUS_IN_SPEC = "预计规格内"
STATUS_NEAR_LIMIT = "接近边界"
STATUS_OVER_LIMIT = "预计超限"

FEATURE_SCOPE = (
    "本周模型只用产品属性、测试标准和批次，以及工单能与配粉 OrderNo 对齐时的配方基准与实称，"
    "预测拉力或推力数值。"
)

NO_MACHINE_SETPOINT_MODEL = (
    "现场焊线/固晶机台没有做数采，因此没有超声、键合力、时间、线弧、程序号等设定参数。"
    "本周不把这些字段当特征，也不再查询 MDM/EDC 去补设定值。"
    "这不是「机台设定值 → 拉力」模型。以后若补数采，再考虑增加特征，本周不做。"
)

PULL_FORCE_DISCLAIMER = FEATURE_SCOPE + NO_MACHINE_SETPOINT_MODEL + (
    "全流程过站、点胶/固晶胶物料与参数、拉推标准和 SPC 单值仅作对照与规则核查，"
    "不构成色温或 BIN 预测。"
)

EVIDENCE_DISCLAIMER = (
    "过站、配粉、胶材参数、标准与 SPC 单值是该条拉力/推力预测的对照证据，"
    "不是独立预测场景，也不是色温/BIN 模型输出。"
    "现场未做机台数采，不会编造或预留焊线/固晶设定参数作为本周特征。"
)

DEMO_RULE_DISCLAIMER = "以下规则仅用于 Demo（已标注 DEMO），不是工厂正式工艺标准。"

NO_COLOR_TEMP_MODEL = "分光标签未拿到，本 Demo 不做色温或 BIN 预测模型。"

MODEL_TRAINING_DISCLAIMER = (
    "当前模型在模拟数据上训练。接入真实 MOM 后，预测是把真实记录的特征送进该模型，"
    "只作演示对照，不代表产线正式精度，也未在真实数据上重新训练。"
)

SCENARIO_LED = "led"
SCENARIO_SMT = "smt"
SCENARIO_GENERAL = "general"

SCENARIO_ALIASES = {
    "led": SCENARIO_LED,
    "led_packaging": SCENARIO_LED,
    "led-encapsulation": SCENARIO_LED,
    "smt": SCENARIO_SMT,
    "smt_aoi": SCENARIO_SMT,
    "pull_force": SCENARIO_PULL_FORCE,
    "general": SCENARIO_GENERAL,
    "通用": SCENARIO_GENERAL,
}

COPILOT_DISCLAIMER = (
    "本系统是质量分析与风险预警演示助手（Quality AI Copilot）。"
    "确定性统计由程序计算，分析结论须有工具证据。"
    "演示规则与知识不是工厂正式工艺标准，一般经验不得直接当作当前根因。"
    "须严格区分已发生异常、潜在风险、预测结果和待验证原因。"
    "未找到可复用的独立组件良率分析系统，LED 良率由已核实的拉力/推力检验记录推导；"
    "SMT 无已核实 SPI/AOI 接口，仅提供明确标注的模拟数据或显示数据不具备。"
)

QUALITY_YIELD_NOTE = (
    "此处「良率」指当前场景可计算的检验合格率（LED：拉力/推力检验结果或对照规格；"
    "SMT：模拟检验结果），不是未接入的工厂官方组件良率服务（未找到 GetFGYieldRate）。"
)

OPERATOR_YIELD_NOTE = "检验合格率由拉力、推力等抽检结果计算，不等于产线生产良率。"
TECHNICAL_YIELD_NOTE = QUALITY_YIELD_NOTE

def normalize_scenario(value: str | None, default: str = SCENARIO_LED) -> str:
    if not value:
        return default
    key = str(value).strip().lower().replace(" ", "_")
    if key in SCENARIO_ALIASES:
        return SCENARIO_ALIASES[key]
    return key


SCENARIOS = {
    SCENARIO_LED: {
        "id": SCENARIO_LED,
        "name": "LED 封装质量分析",
        "task": "quality_analysis",
        "granularity": "检验记录汇总（按时间窗口、工序、产品、设备、批次）",
        "label": "检验合格率（由拉力/推力结果或规格对照计算）",
        "unit": "%",
        "available_in_real": True,
        "uses_real_when_connected": True,
        "disclaimer": COPILOT_DISCLAIMER + QUALITY_YIELD_NOTE + PULL_FORCE_DISCLAIMER,
    },
    SCENARIO_SMT: {
        "id": SCENARIO_SMT,
        "name": "SMT 质量分析",
        "task": "quality_analysis",
        "granularity": "检验记录汇总（按时间窗口、产线、产品、设备、批次）",
        "label": "检验合格率（演示数据）",
        "unit": "%",
        "available_in_real": False,
        "uses_real_when_connected": False,
        "disclaimer": COPILOT_DISCLAIMER + QUALITY_YIELD_NOTE
        + "SMT 无已核实的 SPI/AOI 只读接口，本场景使用明确标注的模拟 MOM 数据，不得当作现场真实 SMT 结果。",
    },
    SCENARIO_PULL_FORCE: {
        "id": SCENARIO_PULL_FORCE,
        "name": "LED 封装 · 焊线/固晶拉力推力预测（专项）",
        "task": "regression",
        "granularity": "单条检测（barcode + checkItem + checkTime / pullPushForceId），不是整单或整批判定",
        "label": "force（拉力或推力数值）",
        "unit": "gf",
        "available_in_real": True,
        "uses_real_when_connected": True,
        "specialist": True,
        "disclaimer": PULL_FORCE_DISCLAIMER,
    },
}
