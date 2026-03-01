"""
Point-in-time universe providers.

These prevent survivorship bias by returning only symbols that were
in the index on a specific date.

Implementations
---------------
- StaticUniverseProvider   : fixed list of symbols (no PIT)
- CSVUniverseProvider      : reads membership from a CSV file
- DBUniverseProvider       : reads membership from TimescaleDB

CSV format
----------
symbol,added_date,removed_date
AAPL,1982-11-30,
ENRN,1999-11-01,2001-11-30
...

removed_date is empty if the symbol is still in the index.

Example
-------
>>> provider = CSVUniverseProvider("data/sp500_history.csv")
>>> symbols = provider.get_universe("SP500", date(2020, 1, 2))
"""

from __future__ import annotations

import csv
import logging
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from trading_platform.core.interfaces import UniverseProvider

logger = logging.getLogger(__name__)


class StaticUniverseProvider(UniverseProvider):
    """Fixed list of symbols.  No point-in-time filtering.

    Use this for quick tests or when you don't need PIT accuracy.

    Example
    -------
    >>> p = StaticUniverseProvider(["AAPL", "MSFT", "GOOG"])
    >>> p.get_universe("any", date.today())  # ["AAPL", "GOOG", "MSFT"]
    """

    def __init__(self, symbols: List[str]) -> None:
        self._symbols = sorted(set(symbols))

    def get_universe(self, index_name: str, as_of: date) -> List[str]:
        return list(self._symbols)

    def was_member(self, index_name: str, symbol: str, as_of: date) -> bool:
        return symbol in self._symbols

    def get_membership_history(
        self, index_name: str, symbol: str
    ) -> List[Dict[str, Any]]:
        if symbol in self._symbols:
            return [{"added": None, "removed": None}]
        return []


class CSVUniverseProvider(UniverseProvider):
    """Point-in-time universe from a CSV file.

    The CSV must have columns: symbol, added_date, removed_date
    Dates are ISO format (YYYY-MM-DD).  removed_date may be empty.

    Example
    -------
    >>> p = CSVUniverseProvider("data/sp500_history.csv")
    >>> symbols = p.get_universe("SP500", date(2020, 1, 2))
    """

    def __init__(self, csv_path: str) -> None:
        self._path = Path(csv_path)
        self._records: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            logger.warning("Universe CSV not found: %s", self._path)
            return
        with open(self._path, newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                added = _parse_date(row.get("added_date", ""))
                removed = _parse_date(row.get("removed_date", ""))
                self._records.append(
                    {
                        "symbol": row["symbol"].strip().upper(),
                        "added": added,
                        "removed": removed,
                    }
                )
        logger.info("Loaded %d membership records from %s", len(self._records), self._path)

    def get_universe(self, index_name: str, as_of: date) -> List[str]:
        """Return symbols that were in the index on `as_of`."""
        result = []
        for rec in self._records:
            added = rec["added"]
            removed = rec["removed"]
            # Symbol must have been added on or before as_of
            if added is not None and added > as_of:
                continue
            # Symbol must not have been removed before as_of
            if removed is not None and removed < as_of:
                continue
            result.append(rec["symbol"])
        return sorted(set(result))

    def was_member(self, index_name: str, symbol: str, as_of: date) -> bool:
        return symbol.upper() in self.get_universe(index_name, as_of)

    def get_membership_history(
        self, index_name: str, symbol: str
    ) -> List[Dict[str, Any]]:
        sym = symbol.upper()
        return [
            {"added": r["added"], "removed": r["removed"]}
            for r in self._records
            if r["symbol"] == sym
        ]


class DBUniverseProvider(UniverseProvider):
    """Point-in-time universe from TimescaleDB.

    Reads from the `index_membership` table.
    See db/schema.sql for the table definition.

    Example
    -------
    >>> p = DBUniverseProvider(engine)
    >>> symbols = p.get_universe("SP500", date(2020, 1, 2))
    """

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def get_universe(self, index_name: str, as_of: date) -> List[str]:
        try:
            from sqlalchemy import text

            sql = """
            SELECT DISTINCT symbol
            FROM index_membership
            WHERE index_name = :index_name
              AND added_date  <= :as_of
              AND (removed_date IS NULL OR removed_date > :as_of)
            ORDER BY symbol;
            """
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(sql), {"index_name": index_name, "as_of": as_of}
                )
                return [row[0] for row in result.fetchall()]
        except Exception as exc:
            logger.error("DBUniverseProvider.get_universe failed: %s", exc)
            return []

    def was_member(self, index_name: str, symbol: str, as_of: date) -> bool:
        return symbol in self.get_universe(index_name, as_of)

    def get_membership_history(
        self, index_name: str, symbol: str
    ) -> List[Dict[str, Any]]:
        try:
            from sqlalchemy import text

            sql = """
            SELECT added_date, removed_date
            FROM index_membership
            WHERE index_name = :index_name AND symbol = :symbol
            ORDER BY added_date;
            """
            with self._engine.connect() as conn:
                result = conn.execute(
                    text(sql), {"index_name": index_name, "symbol": symbol}
                )
                return [
                    {"added": row[0], "removed": row[1]}
                    for row in result.fetchall()
                ]
        except Exception as exc:
            logger.error("DBUniverseProvider.get_membership_history failed: %s", exc)
            return []


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s or not s.strip():
        return None
    try:
        return date.fromisoformat(s.strip())
    except ValueError:
        return None


def build_universe_provider(cfg: Any) -> UniverseProvider:
    """Build a UniverseProvider from config."""
    from trading_platform.core.config import StaticUniverseConfig, IndexUniverseConfig

    if isinstance(cfg, StaticUniverseConfig):
        return StaticUniverseProvider(cfg.symbols)

    if isinstance(cfg, IndexUniverseConfig):
        if cfg.membership_csv:
            return CSVUniverseProvider(cfg.membership_csv)
        # Fall back to static empty provider
        logger.warning(
            "IndexUniverseConfig has no membership_csv; using empty static provider"
        )
        return StaticUniverseProvider([])

    raise ValueError(f"Unknown universe config type: {type(cfg)}")
