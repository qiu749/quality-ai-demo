---
name: yield-drop-rootcause
title: 良率突降五步排查法
description: 面对抽检合格率下降、不良率抬升或异常集中时，按「总览→趋势→分组→不良分布→有限批次追溯」五步顺藤摸瓜定位高风险对象。
scenario: general
triggers:
  - 良率下降
  - 合格率偏低
  - 异常排查
  - 根因初筛
  - 五步排查
recommended_tools:
  - get_yield_summary
  - get_yield_trend
  - group_quality_metrics
  - get_defect_distribution
  - get_batch_trace
  - search_quality_knowledge
version: 1.0.0
---

## 适用场景
当用户反馈近期检验合格率偏低、某班次良率波动或需要定位不良集中来源时启用。

## 五步排查流程
1. **核对总体口径**：调用 `get_yield_summary` 与 `evaluate_quality_rules`，明确抽检总数、不合格数及数据覆盖说明（强调是抽检合格率而非整线直通良率）。
2. **锁定波动时段**：调用 `get_yield_trend` 与 `detect_trend_anomaly`，识别合格率下滑是持续性偏低还是特定时段突降。
3. **定位异常维度**：并行调用 `group_quality_metrics(group_by="equipment")` 与 `group_quality_metrics(group_by="product")`，找出合格率明显落后的具体机台或产品型号。
4. **确认主要不良**：调用 `get_defect_distribution`，识别占比最高的前 1～2 类不良项。
5. **有限批次追溯与知识参考**：若发现疑似集中批次，调用 `get_batch_trace` 做有限过站与配粉对照；必要时调用 `search_quality_knowledge` 补充参考排查清单，但必须注明知识库仅供参考、不直接等同于当前批次根因。

## 输出要求
- 严格区分「已发生异常」「潜在风险」与「待验证假设」，不要把相关性说成已证实因果。
- 优先按影响面排序，先报前 2 个最需立即核查的对象。
