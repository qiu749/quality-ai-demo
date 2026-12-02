---
name: equipment-benchmark
title: 多机台横向对标排查
description: 横向对比不同生产设备/机台的抽检合格率、不良分布与测量值离散度，快速揪出拖后腿机台与高离散机台。
scenario: general
triggers:
  - 设备对比
  - 机台对标
  - 哪台设备差
  - 设备质量表现
recommended_tools:
  - get_yield_summary
  - group_quality_metrics
  - compare_quality_metrics
  - analyze_measurement_process
version: 1.0.0
---

## 适用场景
用于回答“不同设备质量表现差异”“找出表现最差机台”“排查单台机台漂移”等横向对标任务。

## 执行步骤
1. 调用 `get_yield_summary` 获取当前窗口总体基线，再并行调用 `group_quality_metrics(group_by="equipment")` 与 `compare_quality_metrics(dimension="equipment", compare="peers")`。
2. 同步调用 `analyze_measurement_process`，检查是否存在“合格率接近但单台机台均值偏低或标准差明显偏大”的隐性漂移。
3. 剔除样本量过小（如不足 5 条）的机台干扰，在结论中注明样本量不足的机台不参与横向定性。
4. 若识别出 1～2 台明显偏低机台，补充调用 `get_defect_distribution`（带 `machine` 筛选）确认该机台的主要不良构成。

## 输出规范
- 明确列出表现最弱的前 2～3 台机台、样本数、合格率及与同类均值的差距。
- 不编造机台编号，不给出未数采机台参数调优建议。
