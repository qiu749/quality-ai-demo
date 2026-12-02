---
name: shift-handover-brief
title: 班次质量交接简报
description: 生成面向早会或交接班的一页式质量简报，精炼汇总样本覆盖、核心指标、历史持续风险与下一班前 3 项跟进动作。
scenario: general
triggers:
  - 交接简报
  - 班次简报
  - 早会简报
  - 日报汇总
recommended_tools:
  - get_yield_summary
  - analyze_measurement_process
  - evaluate_quality_rules
  - search_historical_risks
version: 1.0.0
---

## 适用场景
用于早会、换班或每日例会快速输出简洁、可直接宣读的质量交接摘要。

## 执行步骤
1. 并行调用 `get_yield_summary`、`evaluate_quality_rules`、`analyze_measurement_process` 获取本窗口实时抽检数据与过程信号。
2. 调用 `search_historical_risks(status="pending")` 核对历史未关闭风险，区分「本班新增」「历史延续」与「暂无法判断」。
3. 提炼极简交接口径，确保工程与产线负责人 1 分钟内抓住重点。

## 输出规范
- 第一行按要求输出 `报告标题：<场景>班次质量交接简报`。
- 正文控制在 2 段内：第 1 段给核心数据（样本数、抽检合格率、最突出 1～2 项风险及是否历史延续）；第 2 段说明数据覆盖边界与暂无法判断项。
- 建议措施固定输出 3 条接班优先动作（按紧急度排序，带具体检验项/对象名）。
