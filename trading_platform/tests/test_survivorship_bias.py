"""
Survivorship-bias tests.

These tests verify that the universe provider returns only symbols
that were in the index on a specific date.

A biased backtest would include symbols that survived to the end.
A correct backtest only includes symbols that were in the index at the time.
"""

from __future__ import annotations

import csv
import tempfile
from datetime import date
from pathlib import Path

import pytest

from trading_platform.data.universe import (
    CSVUniverseProvider,
    StaticUniverseProvider,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sp500_csv(tmp_path) -> str:
    """Create a minimal S&P 500 membership CSV."""
    path = tmp_path / "sp500.csv"
    rows = [
        # symbol, added_date, removed_date
        ("AAPL", "1982-11-30", ""),          # still in index
        ("MSFT", "1994-06-01", ""),          # still in index
        ("ENRN", "1999-11-01", "2001-11-30"),  # Enron: removed 2001
        ("LEHM", "1996-01-01", "2008-09-15"),  # Lehman: removed 2008
        ("NVDA", "2001-11-30", ""),           # added 2001, still in
    ]
    with open(path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["symbol", "added_date", "removed_date"])
        writer.writerows(rows)
    return str(path)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_static_provider_no_pit():
    """StaticUniverseProvider returns all symbols regardless of date."""
    provider = StaticUniverseProvider(["AAPL", "MSFT", "ENRN"])
    symbols = provider.get_universe("SP500", date(2000, 1, 1))
    assert set(symbols) == {"AAPL", "MSFT", "ENRN"}


def test_csv_provider_excludes_future_additions(sp500_csv):
    """Symbols added after as_of date are excluded."""
    provider = CSVUniverseProvider(sp500_csv)
    # NVDA was added 2001-11-30; before that date it should not appear
    symbols = provider.get_universe("SP500", date(2001, 1, 1))
    assert "NVDA" not in symbols


def test_csv_provider_excludes_removed_symbols(sp500_csv):
    """Symbols removed before as_of date are excluded."""
    provider = CSVUniverseProvider(sp500_csv)
    # ENRN was removed 2001-11-30; after that date it should not appear
    symbols = provider.get_universe("SP500", date(2002, 1, 1))
    assert "ENRN" not in symbols


def test_csv_provider_includes_active_symbols(sp500_csv):
    """Symbols active on as_of date are included."""
    provider = CSVUniverseProvider(sp500_csv)
    # On 2000-01-01: AAPL, MSFT, ENRN, LEHM should be in; NVDA not yet
    symbols = provider.get_universe("SP500", date(2000, 1, 1))
    assert "AAPL" in symbols
    assert "MSFT" in symbols
    assert "ENRN" in symbols
    assert "LEHM" in symbols
    assert "NVDA" not in symbols


def test_csv_provider_was_member(sp500_csv):
    """was_member returns correct boolean."""
    provider = CSVUniverseProvider(sp500_csv)
    assert provider.was_member("SP500", "ENRN", date(2000, 1, 1)) is True
    assert provider.was_member("SP500", "ENRN", date(2002, 1, 1)) is False


def test_csv_provider_membership_history(sp500_csv):
    """get_membership_history returns correct records."""
    provider = CSVUniverseProvider(sp500_csv)
    history = provider.get_membership_history("SP500", "ENRN")
    assert len(history) == 1
    assert history[0]["added"] == date(1999, 11, 1)
    assert history[0]["removed"] == date(2001, 11, 30)


def test_survivorship_bias_scenario(sp500_csv, tmp_path):
    """
    Demonstrate survivorship bias.

    A biased backtest uses all symbols that exist today.
    A correct backtest uses only symbols that were in the index at the time.

    On 2000-01-01:
    - Biased universe: AAPL, MSFT, ENRN, LEHM, NVDA (all 5)
    - Correct universe: AAPL, MSFT, ENRN, LEHM (4 — NVDA not yet added)
    """
    provider = CSVUniverseProvider(sp500_csv)

    # Biased: use all symbols that exist in the CSV
    biased = StaticUniverseProvider(["AAPL", "MSFT", "ENRN", "LEHM", "NVDA"])
    biased_universe = biased.get_universe("SP500", date(2000, 1, 1))

    # Correct: use PIT membership
    correct_universe = provider.get_universe("SP500", date(2000, 1, 1))

    # Biased includes NVDA (not yet added) and excludes nothing
    assert "NVDA" in biased_universe
    assert "NVDA" not in correct_universe

    # Correct excludes NVDA (not yet added)
    assert len(correct_universe) < len(biased_universe)
