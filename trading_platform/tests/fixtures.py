"""
Shared test fixtures.

These helpers create minimal in-memory setups for tests.
No database or network required.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from typing import List

import pandas as pd
import pytest

from trading_platform.core.interfaces import Bar, OrderSide
from trading_platform.data.parquet_store import ParquetStore
from trading_platform.execution.portfolio import InMemoryPortfolioLedger
from trading_platform.execution.simulator import DefaultSimulator
from trading_platform.execution.broker_adapter import SimBrokerAdapter
from trading_platform.journal.jsonl_journal import NullJournal
from trading_platform.risk.engine import DefaultRiskEngine


def make_bar(
    symbol: str = "AAPL",
    close: float = 100.0,
    ts: datetime = None,
    timeframe: str = "1d",
    venue: str = "TEST",
) -> Bar:
    """Create a minimal Bar for testing."""
    if ts is None:
        ts = datetime(2024, 1, 2, tzinfo=timezone.utc)
    return Bar(
        symbol=symbol,
        timestamp=ts,
        open=close * 0.99,
        high=close * 1.01,
        low=close * 0.98,
        close=close,
        volume=1_000_000.0,
        timeframe=timeframe,
        venue=venue,
    )


def make_bars_series(
    symbol: str = "AAPL",
    n: int = 50,
    start_price: float = 100.0,
    timeframe: str = "1d",
    venue: str = "TEST",
    seed: int = 42,
) -> List[Bar]:
    """Create a deterministic series of bars for testing."""
    import numpy as np

    rng = np.random.default_rng(seed)
    bars = []
    price = start_price
    start = datetime(2024, 1, 2, tzinfo=timezone.utc)
    from datetime import timedelta

    for i in range(n):
        ts = start + timedelta(days=i)
        price = price * (1 + rng.normal(0.0005, 0.01))
        bars.append(
            Bar(
                symbol=symbol,
                timestamp=ts,
                open=price * 0.999,
                high=price * 1.005,
                low=price * 0.995,
                close=price,
                volume=float(rng.integers(500_000, 2_000_000)),
                timeframe=timeframe,
                venue=venue,
            )
        )
    return bars


@pytest.fixture
def tmp_parquet_store(tmp_path):
    """A ParquetStore backed by a temporary directory."""
    return ParquetStore(root_dir=str(tmp_path / "parquet"))


@pytest.fixture
def ledger():
    """A fresh InMemoryPortfolioLedger with $100k."""
    return InMemoryPortfolioLedger(initial_cash=100_000.0)


@pytest.fixture
def simulator():
    """A DefaultSimulator with seed=42."""
    return DefaultSimulator(seed=42)


@pytest.fixture
def broker(simulator, ledger):
    """A SimBrokerAdapter."""
    return SimBrokerAdapter(simulator, ledger)


@pytest.fixture
def risk():
    """A DefaultRiskEngine."""
    return DefaultRiskEngine()


@pytest.fixture
def journal():
    """A NullJournal (no I/O)."""
    return NullJournal()
