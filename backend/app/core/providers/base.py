"""DataProvider 契约：MockMOMProvider 与 MOMApiProvider 必须实现同一接口。

严禁向 MOM 写入。预测结果只进入独立预测库。
真实模式失败时必须返回未接入/错误，禁止悄悄切换到 mock 还标成真实。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.config import Settings, get_settings


@dataclass
class ProviderResult:
    records: list[dict[str, Any]]
    source: str
    source_label: str
    connected: bool
    total: int = 0
    message: str = ""
    gaps: list[str] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)


class DataProvider(Protocol):
    source: str
    source_label: str

    def health(self) -> dict[str, Any]: ...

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
    ) -> ProviderResult: ...

    def iter_pull_force(self) -> list[dict[str, Any]]: ...

    def get_pull_force(self, record_id: str | int) -> dict[str, Any] | None: ...

    def list_standards(self) -> ProviderResult: ...

    def get_powder_features(self, wo_no: str | None) -> dict[str, Any] | None: ...

    def get_powder_details(self, wo_no: str | None) -> dict[str, Any]: ...

    def get_process_tracking(self, barcode: str) -> ProviderResult: ...

    def list_spc(
        self,
        *,
        barcode: str | None = None,
        wo_no: str | None = None,
        test_type: int | None = None,
    ) -> ProviderResult: ...


_provider_holder: dict[str, DataProvider] = {}


def _provider_key(settings: Settings) -> str:
    return "|".join(
        [
            settings.source_code,
            settings.mom_login_account,
            str(settings.cache_ttl_sec),
            str(settings.standards_cache_ttl_sec),
            str(settings.token_ttl_sec),
        ]
    )


def reset_provider() -> None:
    """测试或切换 DATA_SOURCE 后丢弃进程内 Provider 单例。"""
    _provider_holder.clear()


def get_provider(settings: Settings | None = None) -> DataProvider:
    settings = settings or get_settings()
    key = _provider_key(settings)
    inst = _provider_holder.get(key)
    if inst is not None:
        return inst
    if settings.is_real:
        from app.core.providers.mom_api import MOMApiProvider

        inst = MOMApiProvider(settings)
    else:
        from app.core.providers.mock_mom import MockMOMProvider

        inst = MockMOMProvider(settings)
    _provider_holder.clear()
    _provider_holder[key] = inst
    return inst
