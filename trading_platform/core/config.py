"""
Configuration schema for the trading platform.

All three modes (backtest, sim, live) share the same top-level schema.
The mode field selects which engine to use.

Example
-------
>>> cfg = PlatformConfig.from_yaml("config/backtest.yml")
>>> cfg.mode  # "backtest"
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

import yaml
from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Mode
# ---------------------------------------------------------------------------


class RunMode(str, Enum):
    BACKTEST = "backtest"
    SIM = "sim"
    LIVE = "live"


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------


class TimescaleDBConfig(BaseModel):
    """Connection settings for TimescaleDB."""

    host: str = "localhost"
    port: int = 5432
    database: str = "trading"
    user: str = "trading"
    password: str = "trading"
    pool_size: int = 5

    @property
    def dsn(self) -> str:
        return (
            f"postgresql+psycopg2://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )


class ParquetStoreConfig(BaseModel):
    """Local Parquet fallback store."""

    root_dir: str = "./data/parquet"


class StoreConfig(BaseModel):
    """Choose between TimescaleDB and local Parquet."""

    backend: Literal["timescaledb", "parquet"] = "parquet"
    timescaledb: Optional[TimescaleDBConfig] = None
    parquet: Optional[ParquetStoreConfig] = Field(
        default_factory=ParquetStoreConfig
    )


# ---------------------------------------------------------------------------
# Data ingestion
# ---------------------------------------------------------------------------


class YahooIngestorConfig(BaseModel):
    provider: Literal["yahoo"] = "yahoo"
    rate_limit_per_hour: int = 2000


class AlphaVantageIngestorConfig(BaseModel):
    provider: Literal["alphavantage"] = "alphavantage"
    api_key: str = ""
    rate_limit_per_minute: int = 5


class BinanceIngestorConfig(BaseModel):
    provider: Literal["binance"] = "binance"
    api_key: str = ""
    api_secret: str = ""


IngestorConfig = Union[
    YahooIngestorConfig,
    AlphaVantageIngestorConfig,
    BinanceIngestorConfig,
]


# ---------------------------------------------------------------------------
# Universe
# ---------------------------------------------------------------------------


class StaticUniverseConfig(BaseModel):
    kind: Literal["static"] = "static"
    symbols: List[str] = Field(default_factory=list)


class IndexUniverseConfig(BaseModel):
    """Point-in-time index membership (SP500, FTSE100)."""

    kind: Literal["index"] = "index"
    index_name: str  # "SP500" or "FTSE100"
    # Path to CSV with columns: symbol, added_date, removed_date
    membership_csv: Optional[str] = None


UniverseConfig = Union[StaticUniverseConfig, IndexUniverseConfig]


# ---------------------------------------------------------------------------
# Simulator (used in backtest + sim modes)
# ---------------------------------------------------------------------------


class DefaultSimulatorConfig(BaseModel):
    kind: Literal["default"] = "default"
    spread_bps: float = 2.0          # bid/ask half-spread in basis points
    taker_fee_bps: float = 5.0       # taker fee in basis points
    maker_fee_bps: float = 2.0       # maker fee in basis points
    slippage_bps: float = 1.0        # mean slippage in basis points
    slippage_std_bps: float = 0.5    # std-dev of slippage (normal model)
    latency_ms: float = 50.0         # simulated order latency in ms
    partial_fill_prob: float = 0.0   # probability of a partial fill [0,1]
    reject_prob: float = 0.0         # probability of a random reject [0,1]
    seed: Optional[int] = None


class MicrostructureSimulatorConfig(BaseModel):
    """Optional advanced microstructure plugin (arXiv:2502.07071 inspired)."""

    kind: Literal["microstructure"] = "microstructure"
    spread_bps: float = 2.0
    taker_fee_bps: float = 5.0
    maker_fee_bps: float = 2.0
    # Microstructure-specific params
    impact_decay: float = 0.9        # market-impact decay per bar
    impact_coeff: float = 0.1        # price-impact coefficient
    queue_depth: int = 5             # simulated order-book depth levels
    seed: Optional[int] = None


SimulatorConfig = Union[DefaultSimulatorConfig, MicrostructureSimulatorConfig]


# ---------------------------------------------------------------------------
# Broker adapters (used in live mode)
# ---------------------------------------------------------------------------


class HyperliquidAdapterConfig(BaseModel):
    kind: Literal["hyperliquid"] = "hyperliquid"
    network: Literal["mainnet", "testnet"] = "testnet"
    wallet_address: str = ""
    secret_key: str = ""


class CCXTAdapterConfig(BaseModel):
    kind: Literal["ccxt"] = "ccxt"
    exchange_id: str = "binance"
    sandbox: bool = True
    api_key: str = ""
    api_secret: str = ""
    options: Dict[str, Any] = Field(default_factory=dict)


BrokerAdapterConfig = Union[HyperliquidAdapterConfig, CCXTAdapterConfig]


# ---------------------------------------------------------------------------
# Risk
# ---------------------------------------------------------------------------


class RiskConfig(BaseModel):
    max_position_pct: float = 0.10   # max 10% of portfolio in one symbol
    max_drawdown_pct: float = 0.20   # halt if drawdown exceeds 20%
    max_order_value: float = 50_000  # max single order value in cash
    enabled: bool = True


# ---------------------------------------------------------------------------
# Backtest-specific
# ---------------------------------------------------------------------------


class BacktestConfig(BaseModel):
    start: str                        # ISO date "2020-01-01"
    end: str                          # ISO date "2023-12-31"
    timeframe: str = "1d"
    initial_cash: float = 100_000.0
    seed: Optional[int] = 42
    benchmark: Optional[str] = None   # e.g. "SPY"


# ---------------------------------------------------------------------------
# Sim-specific
# ---------------------------------------------------------------------------


class SimConfig(BaseModel):
    timeframe: str = "1m"
    initial_cash: float = 100_000.0
    speed_multiplier: float = 1.0     # 1.0 = real-time, 60.0 = 60x faster
    seed: Optional[int] = None


# ---------------------------------------------------------------------------
# Live-specific
# ---------------------------------------------------------------------------


class LiveConfig(BaseModel):
    timeframe: str = "1m"
    initial_cash: float = 100_000.0   # used for risk sizing only


# ---------------------------------------------------------------------------
# Journal
# ---------------------------------------------------------------------------


class JournalConfig(BaseModel):
    enabled: bool = True
    backend: Literal["jsonl", "db"] = "jsonl"
    path: str = "./data/journal"      # for jsonl backend


# ---------------------------------------------------------------------------
# Top-level config
# ---------------------------------------------------------------------------


class PlatformConfig(BaseModel):
    """Top-level configuration.  One file works for all three modes."""

    mode: RunMode
    strategy: str                     # dotted import path, e.g. "my_pkg.strategies.MomentumStrategy"
    strategy_params: Dict[str, Any] = Field(default_factory=dict)

    store: StoreConfig = Field(default_factory=StoreConfig)
    ingestor: Optional[YahooIngestorConfig] = Field(
        default_factory=YahooIngestorConfig
    )
    universe: Union[StaticUniverseConfig, IndexUniverseConfig] = Field(
        default_factory=StaticUniverseConfig
    )
    simulator: SimulatorConfig = Field(
        default_factory=DefaultSimulatorConfig
    )
    broker: Optional[BrokerAdapterConfig] = None
    risk: RiskConfig = Field(default_factory=RiskConfig)
    journal: JournalConfig = Field(default_factory=JournalConfig)

    # Mode-specific blocks (only the relevant one is used)
    backtest: Optional[BacktestConfig] = None
    sim: Optional[SimConfig] = None
    live: Optional[LiveConfig] = None

    @field_validator("mode", mode="before")
    @classmethod
    def _coerce_mode(cls, v: Any) -> str:
        return str(v).lower()

    @classmethod
    def from_yaml(cls, path: Union[str, Path]) -> "PlatformConfig":
        """Load config from a YAML file."""
        with open(path) as fh:
            data = yaml.safe_load(fh)
        return cls.model_validate(data)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlatformConfig":
        """Load config from a plain dict."""
        return cls.model_validate(data)
