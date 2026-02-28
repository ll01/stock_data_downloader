"""
Factory that returns the correct MarketDataStore from config.

Example
-------
>>> store = build_store(cfg.store)
"""

from __future__ import annotations

from trading_platform.core.config import StoreConfig
from trading_platform.core.interfaces import MarketDataStore


def build_store(cfg: StoreConfig) -> MarketDataStore:
    """Return a MarketDataStore based on the config backend."""
    if cfg.backend == "timescaledb":
        from trading_platform.data.timescale_store import TimescaleStore

        if cfg.timescaledb is None:
            raise ValueError("timescaledb config block is required when backend='timescaledb'")
        return TimescaleStore(
            dsn=cfg.timescaledb.dsn,
            pool_size=cfg.timescaledb.pool_size,
        )

    # Default: parquet
    from trading_platform.data.parquet_store import ParquetStore

    root = cfg.parquet.root_dir if cfg.parquet else "./data/parquet"
    return ParquetStore(root_dir=root)
