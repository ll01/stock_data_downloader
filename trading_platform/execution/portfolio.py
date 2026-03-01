"""
Portfolio ledger.

Tracks cash, positions, and P&L.
Supports snapshots for deterministic replay.

Example
-------
>>> ledger = InMemoryPortfolioLedger(initial_cash=100_000)
>>> ledger.apply_fill(fill)
>>> print(ledger.get_value({"AAPL": 186.0}))
"""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from trading_platform.core.interfaces import Fill, OrderSide, PortfolioLedger

logger = logging.getLogger(__name__)


class InMemoryPortfolioLedger(PortfolioLedger):
    """In-memory portfolio ledger.

    Positions are stored as net quantity (positive = long, negative = short).
    Average cost is tracked per symbol.

    Example
    -------
    >>> ledger = InMemoryPortfolioLedger(100_000)
    >>> ledger.apply_fill(Fill("oid", "AAPL", OrderSide.BUY, 10, 186.0, 0.09))
    >>> ledger.get_position("AAPL")  # 10.0
    """

    def __init__(self, initial_cash: float = 100_000.0) -> None:
        self._initial_cash = initial_cash
        self._cash = initial_cash
        # {symbol: (net_qty, avg_cost)}
        self._positions: Dict[str, tuple[float, float]] = {}
        self._fills: List[Fill] = []

    # ------------------------------------------------------------------
    # PortfolioLedger interface
    # ------------------------------------------------------------------

    def apply_fill(self, fill: Fill) -> None:
        """Update cash and positions from a fill."""
        qty = fill.quantity
        price = fill.price
        fee = fill.fee
        symbol = fill.symbol

        current_qty, current_avg = self._positions.get(symbol, (0.0, 0.0))

        if fill.side == OrderSide.BUY:
            # Deduct cash
            self._cash -= qty * price + fee
            # Update average cost
            new_qty = current_qty + qty
            if new_qty != 0:
                new_avg = (current_qty * current_avg + qty * price + fee) / new_qty
            else:
                new_avg = 0.0
            self._positions[symbol] = (new_qty, new_avg)
        else:  # SELL
            # Add cash
            self._cash += qty * price - fee
            new_qty = current_qty - qty
            if new_qty == 0:
                self._positions.pop(symbol, None)
            else:
                self._positions[symbol] = (new_qty, current_avg)

        self._fills.append(fill)
        logger.debug(
            "Fill applied: %s %s %.2f @ %.4f  cash=%.2f",
            fill.side.value,
            symbol,
            qty,
            price,
            self._cash,
        )

    def get_position(self, symbol: str) -> float:
        return self._positions.get(symbol, (0.0, 0.0))[0]

    def get_cash(self) -> float:
        return self._cash

    def get_value(self, prices: Dict[str, float]) -> float:
        """Total portfolio value = cash + sum(qty * price) for all positions."""
        position_value = sum(
            qty * prices.get(sym, avg)
            for sym, (qty, avg) in self._positions.items()
        )
        return self._cash + position_value

    def snapshot(self) -> Dict[str, Any]:
        return {
            "initial_cash": self._initial_cash,
            "cash": self._cash,
            "positions": deepcopy(self._positions),
            "fills": [
                {
                    "order_id": f.order_id,
                    "symbol": f.symbol,
                    "side": f.side.value,
                    "quantity": f.quantity,
                    "price": f.price,
                    "fee": f.fee,
                    "timestamp": f.timestamp.isoformat(),
                    "venue": f.venue,
                    "is_partial": f.is_partial,
                }
                for f in self._fills
            ],
        }

    def restore(self, snapshot: Dict[str, Any]) -> None:
        self._initial_cash = snapshot["initial_cash"]
        self._cash = snapshot["cash"]
        self._positions = deepcopy(snapshot["positions"])
        self._fills = []
        for fd in snapshot.get("fills", []):
            self._fills.append(
                Fill(
                    order_id=fd["order_id"],
                    symbol=fd["symbol"],
                    side=OrderSide(fd["side"]),
                    quantity=fd["quantity"],
                    price=fd["price"],
                    fee=fd["fee"],
                    timestamp=datetime.fromisoformat(fd["timestamp"]),
                    venue=fd.get("venue", ""),
                    is_partial=fd.get("is_partial", False),
                )
            )

    # ------------------------------------------------------------------
    # Extra helpers
    # ------------------------------------------------------------------

    @property
    def initial_cash(self) -> float:
        return self._initial_cash

    @property
    def fills(self) -> List[Fill]:
        return list(self._fills)

    @property
    def positions(self) -> Dict[str, tuple[float, float]]:
        """Return {symbol: (qty, avg_cost)} dict."""
        return dict(self._positions)

    def total_return(self, prices: Dict[str, float]) -> float:
        """Return total return as a fraction (0.12 = +12%)."""
        if self._initial_cash == 0:
            return 0.0
        return (self.get_value(prices) - self._initial_cash) / self._initial_cash
