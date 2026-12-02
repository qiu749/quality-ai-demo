---
name: pull-force-audit
title: LED 推拉力专项过程审计
description: 针对金线拉力、管芯推力、金球推力（如 BS250G、WP100g、BS5KG）做混规格防呆、下限裕量评估、Cpk 检查与机台横向深挖。
scenario: led
triggers:
  - 推拉力审计
  - 推力专项
  - 拉力专项
  - 过程能力审计
  - 近限裕量
recommended_tools:
  - get_yield_summary
  - analyze_measurement_process
  - group_quality_metrics
  - evaluate_quality_rules
  - search_historical_risks
version: 1.0.0
---

## 适用场景
用于对 LED 封装推拉力检验数据执行标准过程审计，尤其适合抽检合格率表面较高但怀疑存在近规格下限波动、离群点或机台差异的场景。

## 执行步骤
1. **建立窗口基线**：并行调用 `get_yield_summary`、`analyze_measurement_process` 和 `evaluate_quality_rules`，确认样本覆盖度、是否部分分页以及各检验项目（BS250G / WP100g / BS5KG 等）的测量分布。
2. **混规格防呆检查**：若同一检验项包含多个不同下限规格的产品型号，**严禁**将不同规格型号的均值差当成异常，也不要笼统报混规格总 Cpk，应逐型号或逐规格说明。
3. **异常机台深挖**：只要发现某检验项近下限占比偏高、离群点偏多或存在设备差异信号，务必追加调用 `group_quality_metrics(group_by="equipment")` 与 `compare_quality_metrics(dimension="equipment")` 定位重点机台。
4. **历史风险对比**：结合 `search_historical_risks` 说明本轮识别的风险是首次出现还是反复持续。

## 口径与输出规范
- 所有力值、均值、标准差、占比统一保留 1～2 位小数，Cpk 保留 2 位小数。
- 现场未做机台数采，严禁建议调整超声功率、键合力、线弧或程序号等未采集设定参数。
- 建议措施必须直接落到具体检验项、具体机台与可执行的抽检复核/来料批次核对动作。
