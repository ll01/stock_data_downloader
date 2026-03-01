"""
Concrete data ingestors.

Each ingestor fetches raw data from an external source and writes
normalized bars to a MarketDataStore.

Ingestors are idempotent: running them twice does not create duplicates.
They use incremental ingestion by default (only fetch new bars).

Example
-------
>>> ingestor = YahooFinanceIngestor(store)
>>> ingestor.ingest(["AAPL", "MSFT"], "1d", start, end)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

import pandas as pd

from trading_platform.core.interfaces import Bar, DataIngestor, MarketDataStore

logger = logging.getLogger(__name__)


def _to_bar(row: pd.Series, symbol: str, timeframe: str, venue: str) -> Bar:
    """Convert a DataFrame row to a Bar."""
    ts = row.name
    if not isinstance(ts, datetime):
        ts = pd.Timestamp(ts).to_pydatetime()
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return Bar(
        symbol=symbol,
        timestamp=ts,
        open=float(row.get("Open", row.get("open", 0.0))),
        high=float(row.get("High", row.get("high", 0.0))),
        low=float(row.get("Low", row.get("low", 0.0))),
        close=float(row.get("Close", row.get("close", 0.0))),
        volume=float(row.get("Volume", row.get("volume", 0.0))),
        timeframe=timeframe,
        venue=venue,
    )


class YahooFinanceIngestor(DataIngestor):
    """Download OHLCV bars from Yahoo Finance via yfinance.

    Example
    -------
    >>> ingestor = YahooFinanceIngestor(store)
    >>> n = ingestor.ingest(["AAPL"], "1d", datetime(2020,1,1), datetime(2023,12,31))
    """

    VENUE = "YAHOO"

    def __init__(self, store: MarketDataStore) -> None:
        self.store = store

    def ingest(
        self,
        symbols: List[str],
        timeframe: str,
        start: datetime,
        end: datetime,
        venue: str = "",
    ) -> int:
        try:
            import yfinance as yf
        except ImportError:
            raise ImportError("yfinance is required: pip install yfinance")

        venue = venue or self.VENUE
        total = 0

        for symbol in symbols:
            try:
                df = yf.download(
                    symbol,
                    start=start.strftime("%Y-%m-%d"),
                    end=end.strftime("%Y-%m-%d"),
                    interval=timeframe,
                    auto_adjust=True,
                    progress=False,
                )
                if df.empty:
                    logger.warning("No data returned for %s", symbol)
                    continue

                # yfinance may return MultiIndex columns
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)

                bars = [_to_bar(row, symbol, timeframe, venue) for _, row in df.iterrows()]
                written = self.store.upsert_bars(bars)
                total += written
                logger.info("Ingested %d bars for %s", written, symbol)
            except Exception as exc:
                logger.error("Failed to ingest %s: %s", symbol, exc)

        return total

    def ingest_incremental(
        self, symbols: List[str], timeframe: str, venue: str = ""
    ) -> int:
        venue = venue or self.VENUE
        total = 0
        now = datetime.now(timezone.utc)

        for symbol in symbols:
            latest = self.store.latest_timestamp(symbol, timeframe, venue)
            if latest is None:
                # No data yet — fetch 5 years
                start = datetime(now.year - 5, 1, 1, tzinfo=timezone.utc)
            else:
                start = latest
            total += self.ingest([symbol], timeframe, start, now, venue)

        return total


class AlphaVantageIngestor(DataIngestor):
    """Download OHLCV bars from Alpha Vantage.

    Requires an API key.  Free tier: 5 requests/minute.

    Example
    -------
    >>> ingestor = AlphaVantageIngestor(store, api_key="YOUR_KEY")
    >>> n = ingestor.ingest(["AAPL"], "1d", start, end)
    """

    VENUE = "ALPHAVANTAGE"
    _AV_INTERVAL_MAP = {
        "1m": "1min",
        "5m": "5min",
        "15m": "15min",
        "30m": "30min",
        "1h": "60min",
        "1d": "daily",
        "1wk": "weekly",
        "1mo": "monthly",
    }

    def __init__(self, store: MarketDataStore, api_key: str = "") -> None:
        self.store = store
        self.api_key = api_key

    def ingest(
        self,
        symbols: List[str],
        timeframe: str,
        start: datetime,
        end: datetime,
        venue: str = "",
    ) -> int:
        try:
            import requests
        except ImportError:
            raise ImportError("requests is required: pip install requests")

        venue = venue or self.VENUE
        av_interval = self._AV_INTERVAL_MAP.get(timeframe, "daily")
        total = 0

        for symbol in symbols:
            try:
                if av_interval in ("daily", "weekly", "monthly"):
                    func = f"TIME_SERIES_{av_interval.upper()}_ADJUSTED"
                    key = f"Time Series ({av_interval.capitalize()})"
                else:
                    func = "TIME_SERIES_INTRADAY"
                    key = f"Time Series ({av_interval})"

                url = (
                    f"https://www.alphavantage.co/query"
                    f"?function={func}&symbol={symbol}&interval={av_interval}"
                    f"&outputsize=full&apikey={self.api_key}"
                )
                resp = requests.get(url, timeout=30)
                resp.raise_for_status()
                data = resp.json()

                if key not in data:
                    logger.warning("No data key '%s' for %s: %s", key, symbol, list(data.keys()))
                    continue

                bars: List[Bar] = []
                for ts_str, ohlcv in data[key].items():
                    ts = pd.Timestamp(ts_str, tz="UTC").to_pydatetime()
                    if ts < start or ts > end:
                        continue
                    bars.append(
                        Bar(
                            symbol=symbol,
                            timestamp=ts,
                            open=float(ohlcv.get("1. open", ohlcv.get("open", 0))),
                            high=float(ohlcv.get("2. high", ohlcv.get("high", 0))),
                            low=float(ohlcv.get("3. low", ohlcv.get("low", 0))),
                            close=float(ohlcv.get("4. close", ohlcv.get("close", 0))),
                            volume=float(ohlcv.get("5. volume", ohlcv.get("volume", 0))),
                            timeframe=timeframe,
                            venue=venue,
                        )
                    )

                written = self.store.upsert_bars(bars)
                total += written
                logger.info("Ingested %d bars for %s", written, symbol)
            except Exception as exc:
                logger.error("Failed to ingest %s: %s", symbol, exc)

        return total

    def ingest_incremental(
        self, symbols: List[str], timeframe: str, venue: str = ""
    ) -> int:
        venue = venue or self.VENUE
        total = 0
        now = datetime.now(timezone.utc)

        for symbol in symbols:
            latest = self.store.latest_timestamp(symbol, timeframe, venue)
            start = latest if latest else datetime(now.year - 2, 1, 1, tzinfo=timezone.utc)
            total += self.ingest([symbol], timeframe, start, now, venue)

        return total
