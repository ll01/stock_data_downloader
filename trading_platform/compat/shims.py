"""
Migration shims.

These adapters let you use the new trading_platform interfaces
with the existing stock_data_downloader code.

Rollout plan
------------
1. Wrap existing DataSourceInterface with LegacyDataSourceAdapter.
2. Wrap existing ExchangeInterface with LegacyExchangeAdapter.
3. Use the new BacktestEngine with the wrapped adapters.
4. Gradually replace wrapped adapters with native implementations.

Example
-------
>>> from stock_data_downloader.websocket_server.DataSource.BacktestDataSource import BacktestDataSource
>>> from trading_platform.compat import wrap_data_source
>>> ds = BacktestDataSource(config)
>>> new_ds = wrap_data_source(ds)  # now usable with LiveEngine
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from trading_platform.core.interfaces import (
    Bar,
    BrokerAdapter,
    Fill,
    Order,
    OrderResult,
    OrderSide,
    OrderStatus,
)

logger = logging.getLogger(__name__)


class LegacyDataSourceAdapter:
    """Wraps a stock_data_downloader DataSourceInterface.

    Makes it usable with the new LiveEngine.

    Example
    -------
    >>> adapter = LegacyDataSourceAdapter(legacy_ds)
    >>> await adapter.subscribe_realtime_data(callback)
    """

    def __init__(self, legacy_ds: Any) -> None:
        self._ds = legacy_ds

    async def subscribe_realtime_data(self, callback) -> None:
        await self._ds.subscribe_realtime_data(callback)

    async def unsubscribe_realtime_data(self) -> None:
        await self._ds.unsubscribe_realtime_data()

    async def get_historical_data(self, tickers: List[str] = [], interval: str = "") -> List[Any]:
        return await self._ds.get_historical_data(tickers, interval)


class LegacyExchangeAdapter(BrokerAdapter):
    """Wraps a stock_data_downloader ExchangeInterface.

    Makes it usable with the new execution engines.

    Example
    -------
    >>> from stock_data_downloader.websocket_server.ExchangeInterface.HyperliquidExchange import HyperliquidExchange
    >>> adapter = LegacyExchangeAdapter(exchange)
    >>> result = await adapter.submit(order, bar)
    """

    def __init__(self, legacy_exchange: Any) -> None:
        self._exchange = legacy_exchange

    async def submit(self, order: Order, bar: Bar) -> OrderResult:
        """Convert new Order to legacy Order and submit."""
        try:
            from stock_data_downloader.websocket_server.ExchangeInterface.Order import (
                Order as LegacyOrder,
            )
        except ImportError:
            logger.error("stock_data_downloader not available")
            return OrderResult(
                order_id=str(uuid.uuid4()),
                status=OrderStatus.REJECTED,
                message="stock_data_downloader not available",
            )

        order_id = order.client_order_id or str(uuid.uuid4())
        legacy = LegacyOrder(
            symbol=order.symbol,
            side=order.side.value.upper(),
            quantity=order.quantity,
            price=order.limit_price or bar.close,
            timestamp=datetime.now(timezone.utc).isoformat(),
            cloid=order_id,
        )

        results = await self._exchange.place_order([legacy])
        if not results:
            return OrderResult(order_id=order_id, status=OrderStatus.REJECTED)

        r = results[0]
        fills = []
        if r.success:
            fills.append(
                Fill(
                    order_id=order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=r.quantity,
                    price=r.price,
                    fee=r.fee_paid,
                    timestamp=datetime.now(timezone.utc),
                    venue="LEGACY",
                )
            )
        status = OrderStatus.FILLED if r.success else OrderStatus.REJECTED
        return OrderResult(order_id=order_id, status=status, fills=fills)

    async def cancel(self, order_id: str) -> bool:
        return await self._exchange.cancel_order(order_id)

    async def get_open_orders(self) -> List[Order]:
        return []

    async def get_balance(self) -> Dict[str, float]:
        return await self._exchange.get_balance()


def wrap_data_source(legacy_ds: Any) -> LegacyDataSourceAdapter:
    """Wrap a legacy DataSourceInterface for use with LiveEngine."""
    return LegacyDataSourceAdapter(legacy_ds)


def wrap_exchange(legacy_exchange: Any) -> LegacyExchangeAdapter:
    """Wrap a legacy ExchangeInterface for use with execution engines."""
    return LegacyExchangeAdapter(legacy_exchange)


def bars_from_legacy_ticker_data(ticker_data_list: List[Any], timeframe: str = "1d") -> List[Bar]:
    """Convert a list of legacy TickerData to new Bar objects.

    Example
    -------
    >>> bars = bars_from_legacy_ticker_data(ticker_data_list, "1d")
    """
    bars = []
    for td in ticker_data_list:
        if hasattr(td, "model_dump"):
            d = td.model_dump()
        elif isinstance(td, dict):
            d = td
        else:
            continue

        try:
            ts_str = d.get("timestamp", "")
            ts = datetime.fromisoformat(ts_str) if ts_str else datetime.now(timezone.utc)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except Exception:
            ts = datetime.now(timezone.utc)

        bars.append(
            Bar(
                symbol=str(d.get("ticker", "")),
                timestamp=ts,
                open=float(d.get("open", 0)),
                high=float(d.get("high", 0)),
                low=float(d.get("low", 0)),
                close=float(d.get("close", 0)),
                volume=float(d.get("volume", 0)),
                timeframe=timeframe,
                venue="LEGACY",
            )
        )
    return bars
