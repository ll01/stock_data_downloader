"""
Engine factory.

Builds the correct engine from a PlatformConfig.

Example
-------
>>> engine = build_engine(cfg, strategy)
>>> result = engine.run()
"""

from __future__ import annotations

import importlib
import logging
from datetime import datetime, timezone

from trading_platform.core.config import PlatformConfig, RunMode
from trading_platform.core.interfaces import ExecutionEngine, Strategy
from trading_platform.data.store_factory import build_store
from trading_platform.data.universe import build_universe_provider
from trading_platform.execution.broker_adapter import build_broker_adapter
from trading_platform.execution.portfolio import InMemoryPortfolioLedger
from trading_platform.execution.simulator import build_simulator
from trading_platform.journal.jsonl_journal import build_journal
from trading_platform.risk.engine import build_risk_engine

logger = logging.getLogger(__name__)


def load_strategy(dotted_path: str, params: dict) -> Strategy:
    """Import and instantiate a strategy class by dotted path.

    Example
    -------
    >>> strategy = load_strategy("trading_platform.strategy.examples.MomentumStrategy", {})
    """
    parts = dotted_path.rsplit(".", 1)
    if len(parts) != 2:
        raise ValueError(f"Invalid strategy path: {dotted_path}")
    module_path, class_name = parts
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls(**params)


def build_engine(cfg: PlatformConfig, strategy: Strategy) -> ExecutionEngine:
    """Build an ExecutionEngine from config.

    Example
    -------
    >>> cfg = PlatformConfig.from_yaml("config/backtest.yml")
    >>> engine = build_engine(cfg, strategy)
    >>> result = engine.run()
    """
    store = build_store(cfg.store)
    universe = build_universe_provider(cfg.universe)
    simulator = build_simulator(cfg.simulator)
    risk = build_risk_engine(cfg.risk)

    # Determine initial cash
    if cfg.mode == RunMode.BACKTEST and cfg.backtest:
        initial_cash = cfg.backtest.initial_cash
    elif cfg.mode == RunMode.SIM and cfg.sim:
        initial_cash = cfg.sim.initial_cash
    elif cfg.mode == RunMode.LIVE and cfg.live:
        initial_cash = cfg.live.initial_cash
    else:
        initial_cash = 100_000.0

    ledger = InMemoryPortfolioLedger(initial_cash=initial_cash)
    broker = build_broker_adapter(cfg.broker, ledger, simulator)

    import uuid
    run_id = str(uuid.uuid4())[:8]
    journal = build_journal(cfg.journal, run_id=run_id)

    # Determine symbols
    if isinstance(cfg.universe, type(None)):
        symbols = []
    else:
        from trading_platform.core.config import StaticUniverseConfig, IndexUniverseConfig

        if isinstance(cfg.universe, StaticUniverseConfig):
            symbols = cfg.universe.symbols
        elif isinstance(cfg.universe, IndexUniverseConfig):
            # Use PIT membership for the start date
            if cfg.backtest:
                from datetime import date
                as_of = date.fromisoformat(cfg.backtest.start)
            else:
                as_of = datetime.now(timezone.utc).date()
            symbols = universe.get_universe(cfg.universe.index_name, as_of)
        else:
            symbols = []

    if cfg.mode == RunMode.BACKTEST:
        from trading_platform.execution.engines import BacktestEngine

        if cfg.backtest is None:
            raise ValueError("backtest config block is required for mode=backtest")

        return BacktestEngine(
            strategy=strategy,
            store=store,
            ledger=ledger,
            broker=broker,
            risk=risk,
            journal=journal,
            universe=universe,
            symbols=symbols,
            timeframe=cfg.backtest.timeframe,
            start=datetime.fromisoformat(cfg.backtest.start).replace(tzinfo=timezone.utc),
            end=datetime.fromisoformat(cfg.backtest.end).replace(tzinfo=timezone.utc),
            seed=cfg.backtest.seed,
        )

    if cfg.mode == RunMode.SIM:
        from trading_platform.execution.engines import SimEngine
        from datetime import timedelta

        if cfg.sim is None:
            raise ValueError("sim config block is required for mode=sim")

        now = datetime.now(timezone.utc)
        start = now - timedelta(days=30)

        return SimEngine(
            strategy=strategy,
            store=store,
            ledger=ledger,
            broker=broker,
            risk=risk,
            journal=journal,
            universe=universe,
            symbols=symbols,
            timeframe=cfg.sim.timeframe,
            start=start,
            end=now,
            speed_multiplier=cfg.sim.speed_multiplier,
            seed=cfg.sim.seed,
        )

    if cfg.mode == RunMode.LIVE:
        from trading_platform.execution.engines import LiveEngine

        if cfg.live is None:
            raise ValueError("live config block is required for mode=live")

        # Build data source from existing infrastructure
        # This bridges to the existing DataSourceInterface
        data_source = _build_live_data_source(cfg, symbols)

        return LiveEngine(
            strategy=strategy,
            store=store,
            ledger=ledger,
            broker=broker,
            risk=risk,
            journal=journal,
            symbols=symbols,
            timeframe=cfg.live.timeframe,
            data_source=data_source,
        )

    raise ValueError(f"Unknown mode: {cfg.mode}")


def _build_live_data_source(cfg: PlatformConfig, symbols: list) -> object:
    """Build a live data source from config.

    Bridges to the existing DataSourceInterface.
    """
    from trading_platform.core.config import HyperliquidAdapterConfig, CCXTAdapterConfig

    if isinstance(cfg.broker, HyperliquidAdapterConfig):
        try:
            from stock_data_downloader.websocket_server.DataSource.HyperliquidDataSource import (
                HyperliquidDataSource,
            )
            from stock_data_downloader.models import HyperliquidDataSourceConfig

            ds_cfg = HyperliquidDataSourceConfig(
                source_type="hyperliquid",
                network=cfg.broker.network,
                tickers=symbols,
                interval=cfg.live.timeframe if cfg.live else "1m",
            )
            return HyperliquidDataSource(ds_cfg)
        except ImportError:
            logger.warning("HyperliquidDataSource not available; using null data source")

    if isinstance(cfg.broker, CCXTAdapterConfig):
        try:
            from stock_data_downloader.websocket_server.DataSource.CCXTDataSource import (
                CCXTDataSource,
            )
            from stock_data_downloader.models import CCXTDataSourceConfig

            ds_cfg = CCXTDataSourceConfig(
                exchange_id=cfg.broker.exchange_id,
                credentials={
                    "apiKey": cfg.broker.api_key,
                    "secret": cfg.broker.api_secret,
                },
                tickers=symbols,
                interval=cfg.live.timeframe if cfg.live else "1m",
                sandbox=cfg.broker.sandbox,
            )
            return CCXTDataSource(ds_cfg)
        except ImportError:
            logger.warning("CCXTDataSource not available; using null data source")

    # Null data source
    return _NullDataSource()


class _NullDataSource:
    """No-op data source for testing."""

    async def subscribe_realtime_data(self, callback):
        pass

    async def unsubscribe_realtime_data(self):
        pass
