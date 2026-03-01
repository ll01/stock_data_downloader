"""
Migration shims from stock_data_downloader to trading_platform.

These shims let you use the new platform incrementally.
You do not need to rewrite everything at once.

Usage
-----
>>> from trading_platform.compat import wrap_data_source, wrap_exchange
"""

from trading_platform.compat.shims import (
    wrap_data_source,
    wrap_exchange,
    LegacyDataSourceAdapter,
    LegacyExchangeAdapter,
)

__all__ = [
    "wrap_data_source",
    "wrap_exchange",
    "LegacyDataSourceAdapter",
    "LegacyExchangeAdapter",
]
