"""
Parquet-based local market data store.

This is the offline fallback when TimescaleDB is not available.
Data is stored as Parquet files partitioned by symbol and timeframe.

Layout
------
{root_dir}/
  {venue}/
    {timeframe}/
      {symbol}.parquet

Example
-------
>>> store = ParquetStore("./data/parquet")
>>> store.upsert_bars(bars)
>>> df = store.get_bars("AAPL", "1d", start, end)
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

import pandas as pd

from trading_platform.core.interfaces import Bar, MarketDataStore

logger = logging.getLogger(__name__)

_COLS = ["symbol", "open", "high", "low", "close", "volume", "vwap", "bid", "ask", "timeframe", "venue"]


class ParquetStore(MarketDataStore):
    """Local Parquet store.  Thread-safe for reads; single-writer assumed."""

    def __init__(self, root_dir: str = "./data/parquet") -> None:
        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _path(self, symbol: str, timeframe: str, venue: str) -> Path:
        p = self.root / (venue or "default") / timeframe
        p.mkdir(parents=True, exist_ok=True)
        return p / f"{symbol}.parquet"

    def _load(self, symbol: str, timeframe: str, venue: str) -> pd.DataFrame:
        path = self._path(symbol, timeframe, venue)
        if not path.exists():
            return pd.DataFrame()
        df = pd.read_parquet(path)
        if not df.empty:
            if not isinstance(df.index, pd.DatetimeIndex):
                df.index = pd.to_datetime(df.index, utc=True)
            elif df.index.tz is None:
                df.index = df.index.tz_localize("UTC")
            else:
                df.index = df.index.tz_convert("UTC")
        return df

    def _load_all_venues(self, symbol: str, timeframe: str) -> pd.DataFrame:
        """Load bars for a symbol across all venues."""
        frames = []
        for venue_dir in self.root.iterdir():
            if not venue_dir.is_dir():
                continue
            tf_dir = venue_dir / timeframe
            if not tf_dir.is_dir():
                continue
            path = tf_dir / f"{symbol}.parquet"
            if path.exists():
                df = self._load(symbol, timeframe, venue_dir.name)
                if not df.empty:
                    frames.append(df)
        if not frames:
            return pd.DataFrame()
        combined = pd.concat(frames)
        combined.sort_index(inplace=True)
        return combined

    def _save(self, df: pd.DataFrame, symbol: str, timeframe: str, venue: str) -> None:
        path = self._path(symbol, timeframe, venue)
        df.to_parquet(path, engine="pyarrow", compression="snappy")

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
        if venue:
            df = self._load(symbol, timeframe, venue)
        else:
            df = self._load_all_venues(symbol, timeframe)
        if df.empty:
            return df

        def _to_utc(ts) -> pd.Timestamp:
            t = pd.Timestamp(ts)
            return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")

        mask = (df.index >= _to_utc(start)) & (df.index <= _to_utc(end))
        return df.loc[mask].copy()

    def upsert_bars(self, bars: Sequence[Bar]) -> int:
        """Upsert bars keyed by (symbol, timestamp, timeframe, venue)."""
        if not bars:
            return 0

        # Group by (symbol, timeframe, venue)
        groups: dict[tuple[str, str, str], list[Bar]] = {}
        for bar in bars:
            key = (bar.symbol, bar.timeframe, bar.venue)
            groups.setdefault(key, []).append(bar)

        written = 0
        for (symbol, timeframe, venue), group in groups.items():
            existing = self._load(symbol, timeframe, venue)

            def _to_utc_ts(ts) -> pd.Timestamp:
                """Convert a datetime to a UTC-aware pd.Timestamp safely."""
                t = pd.Timestamp(ts)
                if t.tzinfo is None:
                    return t.tz_localize("UTC")
                return t.tz_convert("UTC")

            new_rows = pd.DataFrame(
                [
                    {
                        "symbol": b.symbol,
                        "open": b.open,
                        "high": b.high,
                        "low": b.low,
                        "close": b.close,
                        "volume": b.volume,
                        "vwap": b.vwap,
                        "bid": b.bid,
                        "ask": b.ask,
                        "timeframe": b.timeframe,
                        "venue": b.venue,
                    }
                    for b in group
                ],
                index=pd.DatetimeIndex(
                    [_to_utc_ts(b.timestamp) for b in group],
                    name="timestamp",
                ),
            )

            if existing.empty:
                combined = new_rows
            else:
                # Upsert: new rows overwrite existing rows at same timestamp
                combined = pd.concat([existing, new_rows])
                combined = combined[~combined.index.duplicated(keep="last")]
                combined.sort_index(inplace=True)

            self._save(combined, symbol, timeframe, venue)
            written += len(group)

        return written

    def get_symbols(self, venue: str = "") -> List[str]:
        symbols: set[str] = set()
        if venue:
            venue_dir = self.root / venue
            if not venue_dir.exists():
                return []
            for tf_dir in venue_dir.iterdir():
                if tf_dir.is_dir():
                    for f in tf_dir.glob("*.parquet"):
                        symbols.add(f.stem)
        else:
            # Search all venue directories
            if not self.root.exists():
                return []
            for venue_dir in self.root.iterdir():
                if not venue_dir.is_dir():
                    continue
                for tf_dir in venue_dir.iterdir():
                    if tf_dir.is_dir():
                        for f in tf_dir.glob("*.parquet"):
                            symbols.add(f.stem)
        return sorted(symbols)

    def latest_timestamp(
        self, symbol: str, timeframe: str, venue: str = ""
    ) -> Optional[datetime]:
        if venue:
            df = self._load(symbol, timeframe, venue)
        else:
            df = self._load_all_venues(symbol, timeframe)
        if df.empty:
            return None
        ts = df.index.max()
        if hasattr(ts, "to_pydatetime"):
            return ts.to_pydatetime()
        return ts
