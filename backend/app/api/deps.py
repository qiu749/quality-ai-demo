from functools import lru_cache

from app.config import Settings, get_settings
from app.core.providers.base import DataProvider, get_provider


@lru_cache
def settings() -> Settings:
    return get_settings()


def provider() -> DataProvider:
    return get_provider(get_settings())
