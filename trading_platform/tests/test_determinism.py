"""
Determinism tests.

Two runs with the same seed must produce identical results.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import List

import pytest

from trading_platform.core.interfaces import Bar, Fill, Order, OrderSide, OrderType
from trading_platform.execution.portfolio import InMemoryPortfolioLedger
from trading_platform.execution.simulator import DefaultSimulator
from trading_platform.execution.broker_adapter import SimBrokerAdapter
from trading_platform.tests.fixtures import make_bar, make_bars_series


# ---------------------------------------------------------------------------
# Simulator determinism
# ---------------------------------------------------------------------------


def test_simulator_determinism():
    """Two simulators with the same seed produce identical fills."""
    bar = make_bar("AAPL", close=150.0)
    order = Order("AAPL", OrderSide.BUY, 10.0, OrderType.MARKET)

    sim1 = DefaultSimulator(seed=42)
    sim2 = DefaultSimulator(seed=42)

    fills1 = sim1.process_order(order, bar)
    fills2 = sim2.process_order(order, bar)

    assert len(fills1) == len(fills2)
    for f1, f2 in zip(fills1, fills2):
        assert f1.price == pytest.approx(f2.price, rel=1e-9)
        assert f1.quantity == pytest.approx(f2.quantity, rel=1e-9)
        assert f1.fee == pytest.approx(f2.fee, rel=1e-9)


def test_simulator_different_seeds_differ():
    """Two simulators with different seeds produce different fills."""
    bar = make_bar("AAPL", close=150.0)
    order = Order("AAPL", OrderSide.BUY, 10.0, OrderType.MARKET)

    sim1 = DefaultSimulator(seed=1, slippage_std_bps=5.0)
    sim2 = DefaultSimulator(seed=2, slippage_std_bps=5.0)

    fills1 = sim1.process_order(order, bar)
    fills2 = sim2.process_order(order, bar)

    # Prices should differ due to different slippage draws
    assert fills1[0].price != fills2[0].price


def test_simulator_reset_restores_determinism():
    """After reset with same seed, simulator produces same fills."""
    bar = make_bar("AAPL", close=150.0)
    order = Order("AAPL", OrderSide.BUY, 10.0, OrderType.MARKET)

    sim = DefaultSimulator(seed=42)
    fills_before = sim.process_order(order, bar)

    sim.reset(seed=42)
    fills_after = sim.process_order(order, bar)

    assert fills_before[0].price == pytest.approx(fills_after[0].price, rel=1e-9)


# ---------------------------------------------------------------------------
# Backtest engine determinism
# ---------------------------------------------------------------------------


def test_backtest_engine_determinism(tmp_path):
    """Two backtest runs with the same seed produce identical equity curves."""
    from trading_platform.data.parquet_store import ParquetStore
    from trading_platform.data.universe import StaticUniverseProvider
    from trading_platform.execution.engines import BacktestEngine
    from trading_platform.journal.jsonl_journal import NullJournal
    from trading_platform.risk.engine import DefaultRiskEngine
    from trading_platform.strategy.examples import MomentumStrategy

    # Build store with deterministic bars
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=60, seed=99)
    store.upsert_bars(bars)

    start = bars[0].timestamp
    end = bars[-1].timestamp

    def _make_engine(seed: int) -> BacktestEngine:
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
        )

    result1 = _make_engine(42).run()
    result2 = _make_engine(42).run()

    assert result1.total_return == pytest.approx(result2.total_return, rel=1e-6)
    assert result1.num_trades == result2.num_trades
