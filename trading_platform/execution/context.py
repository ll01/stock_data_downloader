"""
StrategyContext implementation.

The context is passed to the strategy on every callback.
It provides a uniform API across all three modes.

Example
-------
>>> ctx = DefaultStrategyContext(ledger, broker, store, mode="backtest")
>>> ctx.submit_order(Order("AAPL", OrderSide.BUY, 10.0))
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Dict, List, Optional

import pandas as pd

from trading_platform.core.interfaces import (
    Bar,
    BrokerAdapter,
    MarketDataStore,
    Order,
    PortfolioLedger,
    RiskEngine,
    StrategyContext,
)

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class DefaultStrategyContext(StrategyContext):
    """Default strategy context.

    Wraps the ledger, broker adapter, and data store.
    Provides a uniform API for all three modes.

    Example
    -------
    >>> ctx = DefaultStrategyContext(ledger, broker, store, mode="backtest")
    >>> ctx.submit_order(Order("AAPL", OrderSide.BUY, 10.0))
    """

    def __init__(
        self,
        ledger: PortfolioLedger,
        broker: BrokerAdapter,
        store: MarketDataStore,
        risk: RiskEngine,
        mode: str,
        current_bar: Optional[Bar] = None,
    ) -> None:
        self._ledger = ledger
        self._broker = broker
        self._store = store
        self._risk = risk
        self._mode = mode
        self._current_bar = current_bar
        self._current_prices: Dict[str, float] = {}
        self._pending_orders: List[tuple[Order, Bar]] = []

    def update_bar(self, bar: Bar) -> None:
        """Called by the engine to update the current bar."""
        self._current_bar = bar
        self._current_prices[bar.symbol] = bar.close

    def update_prices(self, prices: Dict[str, float]) -> None:
        self._current_prices.update(prices)

    def submit_order(self, order: Order) -> str:
        """Submit an order.  Returns a client order ID."""
        if order.client_order_id is None:
            order.client_order_id = str(uuid.uuid4())

        bar = self._current_bar
        if bar is None:
            logger.warning("submit_order called with no current bar; order queued")
            self._pending_orders.append((order, None))
            return order.client_order_id

        # Risk check
        ok, reason = self._risk.check(order, self._ledger, bar)
        if not ok:
            logger.warning("Order rejected by risk engine: %s", reason)
            return order.client_order_id

        # Queue for async execution
        self._pending_orders.append((order, bar))
        return order.client_order_id

    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        loop = asyncio.get_event_loop()
        return loop.run_until_complete(self._broker.cancel(order_id))

    def get_position(self, symbol: str) -> float:
        return self._ledger.get_position(symbol)

    def get_cash(self) -> float:
        return self._ledger.get_cash()

    def get_portfolio_value(self) -> float:
        return self._ledger.get_value(self._current_prices)

    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        lookback: int,
    ) -> pd.DataFrame:
        if self._current_bar is None:
            return pd.DataFrame()
        end = self._current_bar.timestamp
        # Approximate start from lookback
        from datetime import timedelta

        # Rough estimate: 1 bar per day for daily, 1 per minute for 1m, etc.
        _tf_seconds = {
            "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
            "1h": 3600, "4h": 14400, "1d": 86400, "1wk": 604800,
        }
        seconds = _tf_seconds.get(timeframe, 86400)
        start = end - timedelta(seconds=seconds * lookback * 2)
        df = self._store.get_bars(symbol, timeframe, start, end)
        return df.tail(lookback)

    @property
    def current_timestamp(self) -> datetime:
        if self._current_bar:
            return self._current_bar.timestamp
        return datetime.now(timezone.utc)

    @property
    def mode(self) -> str:
        return self._mode

    async def flush_orders(self) -> None:
        """Execute all pending orders.  Called by the engine after on_bar()."""
        for order, bar in self._pending_orders:
            if bar is None:
                logger.warning("Skipping order with no bar: %s", order.client_order_id)
                continue
            result = await self._broker.submit(order, bar)
            logger.debug("Order %s: %s", order.client_order_id, result.status.value)
        self._pending_orders.clear()
