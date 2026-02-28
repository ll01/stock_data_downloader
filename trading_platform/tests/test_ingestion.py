"""
Ingestion and cache tests.

Tests that:
- Bars are stored and retrieved correctly.
- Upserts are idempotent (no duplicates).
- Incremental ingestion only fetches new bars.
- The store returns bars in the correct date range.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from trading_platform.data.parquet_store import ParquetStore
from trading_platform.tests.fixtures import make_bar, make_bars_series


# ---------------------------------------------------------------------------
# ParquetStore tests
# ---------------------------------------------------------------------------


def test_upsert_and_retrieve(tmp_path):
    """Bars written to the store can be read back."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=10, seed=1)
    store.upsert_bars(bars)

    start = bars[0].timestamp
    end = bars[-1].timestamp
    df = store.get_bars("AAPL", "1d", start, end)

    assert not df.empty
    assert len(df) == 10


def test_upsert_idempotent(tmp_path):
    """Writing the same bars twice does not create duplicates."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=10, seed=2)

    store.upsert_bars(bars)
    store.upsert_bars(bars)  # second write

    start = bars[0].timestamp
    end = bars[-1].timestamp
    df = store.get_bars("AAPL", "1d", start, end)

    assert len(df) == 10  # no duplicates


def test_upsert_updates_existing(tmp_path):
    """Upserting a bar with the same key updates the existing row."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bar = make_bar("AAPL", close=100.0)
    store.upsert_bars([bar])

    # Update the same bar with a new close price
    updated_bar = make_bar("AAPL", close=200.0)
    store.upsert_bars([updated_bar])

    start = bar.timestamp
    end = bar.timestamp
    df = store.get_bars("AAPL", "1d", start, end)

    assert len(df) == 1
    assert df.iloc[0]["close"] == pytest.approx(200.0)


def test_date_range_filter(tmp_path):
    """get_bars returns only bars in the requested date range."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=30, seed=3)
    store.upsert_bars(bars)

    # Request only the first 10 bars
    start = bars[0].timestamp
    end = bars[9].timestamp
    df = store.get_bars("AAPL", "1d", start, end)

    assert len(df) == 10


def test_get_symbols(tmp_path):
    """get_symbols returns all symbols in the store."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    store.upsert_bars(make_bars_series("AAPL", n=5, seed=4))
    store.upsert_bars(make_bars_series("MSFT", n=5, seed=5))

    symbols = store.get_symbols()
    assert "AAPL" in symbols
    assert "MSFT" in symbols


def test_latest_timestamp(tmp_path):
    """latest_timestamp returns the most recent bar timestamp."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars = make_bars_series("AAPL", n=10, seed=6)
    store.upsert_bars(bars)

    latest = store.latest_timestamp("AAPL", "1d")
    assert latest is not None
    assert latest == bars[-1].timestamp


def test_empty_store_returns_empty_df(tmp_path):
    """get_bars on an empty store returns an empty DataFrame."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    end = datetime(2024, 12, 31, tzinfo=timezone.utc)
    df = store.get_bars("AAPL", "1d", start, end)
    assert df.empty


def test_multi_symbol_upsert(tmp_path):
    """Bars for multiple symbols can be upserted in one call."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))
    bars_aapl = make_bars_series("AAPL", n=5, seed=7)
    bars_msft = make_bars_series("MSFT", n=5, seed=8)
    store.upsert_bars(bars_aapl + bars_msft)

    df_aapl = store.get_bars("AAPL", "1d", bars_aapl[0].timestamp, bars_aapl[-1].timestamp)
    df_msft = store.get_bars("MSFT", "1d", bars_msft[0].timestamp, bars_msft[-1].timestamp)

    assert len(df_aapl) == 5
    assert len(df_msft) == 5


def test_incremental_ingestion_concept(tmp_path):
    """Incremental ingestion only adds new bars."""
    store = ParquetStore(root_dir=str(tmp_path / "parquet"))

    # First batch: 10 bars
    bars_first = make_bars_series("AAPL", n=10, seed=9)
    store.upsert_bars(bars_first)

    latest_after_first = store.latest_timestamp("AAPL", "1d")
    assert latest_after_first == bars_first[-1].timestamp

    # Second batch: 5 more bars (newer timestamps)
    from datetime import timedelta

    bars_second = [
        make_bar(
            "AAPL",
            close=150.0 + i,
            ts=bars_first[-1].timestamp + timedelta(days=i + 1),
        )
        for i in range(5)
    ]
    store.upsert_bars(bars_second)

    latest_after_second = store.latest_timestamp("AAPL", "1d")
    assert latest_after_second == bars_second[-1].timestamp

    # Total should be 15 bars
    df = store.get_bars(
        "AAPL", "1d", bars_first[0].timestamp, bars_second[-1].timestamp
    )
    assert len(df) == 15
