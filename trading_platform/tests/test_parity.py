"""
Parity tests.

The same strategy must produce the same trades in backtest and sim modes
when given the same data and seed.

Note: live mode is not tested here (requires a real broker).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from trading_platform.data.parquet_store import ParquetStore
from trading_platform.data.universe import StaticUniverseProvider
from trading_platform.execution.broker_adapter import SimBrokerAdapter
from trading_platform.execution.engines import BacktestEngine, SimEngine
from trading_platform.execution.portfolio import InMemoryPortfolioLedger
from trading_platform.execution.simulator import DefaultSimulator
from trading_platform.journal.jsonl_journal import NullJournal
from trading_platform.risk.engine import DefaultRiskEngine
from trading_platform.strategy.examples import MomentumStrategy
from trading_platform.tests.fixtures import make_bars_series


def _make_backtest_engine(store, bars, seed=42):
    start = bars[0].timestamp
    end = bars[-1].timestamp
    ledger = InMemoryPortfolioLedger(100_000)
    sim = DefaultSimulator(seed=seed)
    broker = SimBrokerAdapter(sim, ledger)
    risk = DefaultRiskEngine()
    journal = NullJournal()
    universe = StaticUniverseProvider(["AAPL"])
    strategy = MomentumStrategy(lookback=10)
    return BacktestEngine(
        strategy=strategy,
        store=store,
        ledger=ledger,
        broker=broker,
        risk=risk,
        journal=journal,
        universe=universe,
        symbols=["AAPL"],
        timeframe="1d",
        start=start,
        end=end,
        seed=seed,
    ), ledger


def _make_sim_engine(store, bars, seed=42):
    start = bars[0].timestamp
    end = bars[-1].timestamp
    ledger = InMemoryPortfolioLedger(100_000)
    sim = DefaultSimulator(seed=seed)
    broker = SimBrokerAdapter(sim, ledger)
    risk = DefaultRiskEngine()
    journal = NullJournal()
    universe = StaticUniverseProvider(["AAPL"])
    strategy = MomentumStrategy(lookback=10)
    return SimEngine(
        strategy=strategy,
        store=store,
        ledger=ledger,
        broker=broker,
        risk=risk,
        journal=journal,
        universe=universe,
        symbols=["AAPL"],
        timeframe="1d",
        start=start,
        end=end,
        speed_multiplier=1_000_000.0,  # run as fast as possible
        seed=seed,
    ), ledger


def test_backtest_sim_parity(tmp_path):
    """Backtest and sim produce the same number of trades and same return."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=60, seed=77)
    store.upsert_bars(bars)

    bt_engine, bt_ledger = _make_backtest_engine(store, bars, seed=42)
    sim_engine, sim_ledger = _make_sim_engine(store, bars, seed=42)

    bt_result = bt_engine.run()
    sim_result = sim_engine.run()

    # Same number of trades
    assert bt_result.num_trades == sim_result.num_trades

    # Same total return (within floating-point tolerance)
    assert bt_result.total_return == pytest.approx(sim_result.total_return, rel=1e-6)


def test_strategy_api_identical_across_modes(tmp_path):
    """Strategy code is identical — no mode checks needed."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=40, seed=55)
    store.upsert_bars(bars)

    # Both engines use the exact same MomentumStrategy class
    bt_engine, _ = _make_backtest_engine(store, bars, seed=10)
    sim_engine, _ = _make_sim_engine(store, bars, seed=10)

    bt_result = bt_engine.run()
    sim_result = sim_engine.run()

    # Both should complete without errors
    assert bt_result.mode == "backtest"
    assert sim_result.mode == "sim"
