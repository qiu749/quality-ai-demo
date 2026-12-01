from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class ToolResult:
    tool: str
    source: str
    source_label: str
    filters: dict[str, Any]
    time_range: dict[str, Any]
    sample_size: int
    data_quality: str
    gaps: list[str] = field(default_factory=list)
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    available: bool = True
    coverage_class: str = ""
    coverage_label: str = ""
    coverage_summary: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def llm_summary(self) -> dict[str, Any]:
        """供外部 LLM 使用的汇总，不含条码清单、批次明细或凭证。"""
        payload = {
            "tool": self.tool,
            "source_label": self.source_label,
            "sample_size": self.sample_size,
            "data_quality": self.data_quality,
            "coverage_class": self.coverage_class,
            "coverage_label": self.coverage_label,
            "available": self.available,
            "message": self.message,
            "gaps": list(self.gaps or []),
            "time_range": {
                "start": (self.time_range or {}).get("start_shanghai") or (self.time_range or {}).get("start"),
                "end": (self.time_range or {}).get("end_shanghai") or (self.time_range or {}).get("end"),
            },
            "filters": {
                k: v
                for k, v in (self.filters or {}).items()
                if k not in {"barcode", "barcodes", "token"} and v not in (None, "", [])
            },
        }
        data = self.data or {}
        for key in (
            "qty",
            "pass_qty",
            "fail_qty",
            "yield_rate",
            "target_yield",
            "baseline_yield",
            "delta_yield",
            "unit",
            "trend",
            "anomalies",
            "defects",
            "groups",
            "comparisons",
            "risks",
            "hits",
            "knowledge",
            "status",
            "reason",
            "object",
            "level",
            "window",
            "points",
            "coverage_class",
            "coverage_label",
            "findings",
            "series",
            "charts",
            "capability",
            "measured_qty",
            "status",
        ):
            if key in data:
                payload[key] = data[key]
        # 分组只保留对象名与指标，去掉成员清单
        if isinstance(payload.get("groups"), list):
            slim = []
            for item in payload["groups"][:20]:
                if not isinstance(item, dict):
                    continue
                slim.append(
                    {
                        k: item[k]
                        for k in (
                            "key",
                            "name",
                            "qty",
                            "pass_qty",
                            "fail_qty",
                            "yield_rate",
                            "defect_rate",
                            "share",
                            "machines",
                            "machine_count",
                        )
                        if k in item
                    }
                )
            payload["groups"] = slim
        if isinstance(payload.get("defects"), list):
            payload["defects"] = [
                {k: d[k] for k in ("defect_type", "qty", "share") if k in d}
                for d in payload["defects"][:15]
                if isinstance(d, dict)
            ]
        if isinstance(payload.get("points"), list):
            payload["points"] = [
                {k: p[k] for k in ("period", "qty", "yield_rate", "fail_qty") if k in p}
                for p in payload["points"][:31]
                if isinstance(p, dict)
            ]
        return payload
