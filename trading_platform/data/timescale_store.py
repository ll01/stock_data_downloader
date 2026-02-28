"""
TimescaleDB market data store.

Uses SQLAlchemy Core (not ORM) for speed.
Hypertable is created on first use if it does not exist.

Example
-------
>>> store = TimescaleStore(dsn="postgresql+psycopg2://trading:trading@localhost/trading")
>>> store.upsert_bars(bars)
>>> df = store.get_bars("AAPL", "1d", start, end)
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import List, Optional, Sequence

import pandas as pd

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import Engine
    _HAS_SQLALCHEMY = True
except ImportError:
    _HAS_SQLALCHEMY = False

from trading_platform.core.interfaces import Bar, MarketDataStore

logger = logging.getLogger(__name__)

_CREATE_BARS_TABLE = """
CREATE TABLE IF NOT EXISTS bars (
    symbol      TEXT        NOT NULL,
    timestamp   TIMESTAMPTZ NOT NULL,
    timeframe   TEXT        NOT NULL,
    venue       TEXT        NOT NULL DEFAULT '',
    open        DOUBLE PRECISION NOT NULL,
    high        DOUBLE PRECISION NOT NULL,
    low         DOUBLE PRECISION NOT NULL,
    close       DOUBLE PRECISION NOT NULL,
    volume      DOUBLE PRECISION NOT NULL,
    vwap        DOUBLE PRECISION,
    bid         DOUBLE PRECISION,
    ask         DOUBLE PRECISION,
    PRIMARY KEY (symbol, timestamp, timeframe, venue)
);
"""

_CREATE_HYPERTABLE = """
SELECT create_hypertable(
    'bars', 'timestamp',
    if_not_exists => TRUE,
    migrate_data  => TRUE
);
"""

_UPSERT_BAR = """
INSERT INTO bars
    (symbol, timestamp, timeframe, venue, open, high, low, close, volume, vwap, bid, ask)
VALUES
    (:symbol, :timestamp, :timeframe, :venue, :open, :high, :low, :close, :volume, :vwap, :bid, :ask)
ON CONFLICT (symbol, timestamp, timeframe, venue)
DO UPDATE SET
    open   = EXCLUDED.open,
    high   = EXCLUDED.high,
    low    = EXCLUDED.low,
    close  = EXCLUDED.close,
    volume = EXCLUDED.volume,
    vwap   = EXCLUDED.vwap,
    bid    = EXCLUDED.bid,
    ask    = EXCLUDED.ask;
"""

_SELECT_BARS = """
SELECT timestamp, symbol, open, high, low, close, volume, vwap, bid, ask, timeframe, venue
FROM bars
WHERE symbol    = :symbol
  AND timeframe = :timeframe
  AND venue     = :venue
  AND timestamp >= :start
  AND timestamp <= :end
ORDER BY timestamp ASC;
"""

_SELECT_SYMBOLS = """
SELECT DISTINCT symbol FROM bars WHERE venue = :venue ORDER BY symbol;
"""

_SELECT_LATEST = """
SELECT MAX(timestamp) FROM bars
WHERE symbol = :symbol AND timeframe = :timeframe AND venue = :venue;
"""


class TimescaleStore(MarketDataStore):
    """TimescaleDB-backed market data store."""

    def __init__(self, dsn: str, pool_size: int = 5) -> None:
        if not _HAS_SQLALCHEMY:
            raise ImportError(
                "sqlalchemy and psycopg2 are required for TimescaleStore. "
                "Install with: pip install sqlalchemy psycopg2-binary"
            )
        self._engine: Engine = create_engine(dsn, pool_size=pool_size, future=True)
        self._ensure_schema()

    # ------------------------------------------------------------------
    # Schema bootstrap
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        with self._engine.begin() as conn:
            conn.execute(text(_CREATE_BARS_TABLE))
            try:
                conn.execute(text(_CREATE_HYPERTABLE))
            except Exception as exc:
                # Timescale extension may not be installed in test env
                logger.warning("Could not create hypertable: %s", exc)

    # ------------------------------------------------------------------
    # MarketDataStore interface
    # ------------------------------------------------------------------

    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
        venue: str = "",
    ) -> pd.DataFrame:
        with self._engine.connect() as conn:
            result = conn.execute(
                text(_SELECT_BARS),
                {
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "venue": venue,
                    "start": start,
                    "end": end,
                },
            )
            rows = result.fetchall()

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=result.keys())
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        df.set_index("timestamp", inplace=True)
        df.sort_index(inplace=True)
        return df

    def upsert_bars(self, bars: Sequence[Bar]) -> int:
        if not bars:
            return 0
        rows = [
            {
                "symbol": b.symbol,
                "timestamp": b.timestamp,
                "timeframe": b.timeframe,
                "venue": b.venue,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "vwap": b.vwap,
                "bid": b.bid,
                "ask": b.ask,
            }
            for b in bars
        ]
        with self._engine.begin() as conn:
            conn.execute(text(_UPSERT_BAR), rows)
        return len(rows)

    def get_symbols(self, venue: str = "") -> List[str]:
        with self._engine.connect() as conn:
            result = conn.execute(text(_SELECT_SYMBOLS), {"venue": venue})
            return [row[0] for row in result.fetchall()]

    def latest_timestamp(
        self, symbol: str, timeframe: str, venue: str = ""
    ) -> Optional[datetime]:
        with self._engine.connect() as conn:
            result = conn.execute(
                text(_SELECT_LATEST),
                {"symbol": symbol, "timeframe": timeframe, "venue": venue},
            )
            row = result.fetchone()
        if row and row[0]:
            return pd.Timestamp(row[0]).to_pydatetime()
        return None
