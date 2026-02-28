"""
Risk engine.

Runs pre-trade checks before every order.
Halts the engine if drawdown exceeds the configured limit.

Example
-------
>>> risk = DefaultRiskEngine(max_position_pct=0.10, max_drawdown_pct=0.20)
>>> ok, reason = risk.check(order, ledger, bar)
"""

from __future__ import annotations

import logging
from typing import Optional

from trading_platform.core.interfaces import Bar, Fill, Order, PortfolioLedger, RiskEngine

logger = logging.getLogger(__name__)


class DefaultRiskEngine(RiskEngine):
    """Simple pre-trade risk checks.

    Checks
    ------
    1. Max position size as % of portfolio value.
    2. Max single order value in cash.
    3. Max drawdown halt.

    Example
    -------
    >>> risk = DefaultRiskEngine(max_position_pct=0.10, max_drawdown_pct=0.20)
    >>> ok, reason = risk.check(order, ledger, bar)
    """

    def __init__(
        self,
        max_position_pct: float = 0.10,
        max_drawdown_pct: float = 0.20,
        max_order_value: float = 50_000.0,
        enabled: bool = True,
    ) -> None:
        self.max_position_pct = max_position_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_order_value = max_order_value
        self.enabled = enabled
        self._peak_value: Optional[float] = None
        self._halted = False

    def check(
        self,
        order: Order,
        ledger: PortfolioLedger,
        bar: Optional[Bar] = None,
    ) -> tuple[bool, Optional[str]]:
        if not self.enabled:
            return True, None

        if self._halted:
            return False, "Risk engine halted due to max drawdown breach"

        price = bar.close if bar else 0.0
        order_value = order.quantity * price

        # Check max order value
        if order_value > self.max_order_value:
            return False, (
                f"Order value {order_value:.2f} exceeds max {self.max_order_value:.2f}"
            )

        # Check max position size
        if price > 0:
            portfolio_value = ledger.get_value({order.symbol: price})
            if portfolio_value > 0:
                current_pos = ledger.get_position(order.symbol)
                new_pos_value = abs(current_pos + order.quantity) * price
                if new_pos_value / portfolio_value > self.max_position_pct:
                    return False, (
                        f"Position in {order.symbol} would exceed "
                        f"{self.max_position_pct * 100:.0f}% of portfolio"
                    )

        return True, None

    def on_fill(self, fill: Fill, ledger: PortfolioLedger) -> None:
        """Update peak value and check drawdown after each fill."""
        prices = {fill.symbol: fill.price}
        current_value = ledger.get_value(prices)

        if self._peak_value is None or current_value > self._peak_value:
            self._peak_value = current_value

        if self._peak_value and self._peak_value > 0:
            drawdown = (self._peak_value - current_value) / self._peak_value
            if drawdown > self.max_drawdown_pct:
                self._halted = True
                logger.warning(
                    "Max drawdown %.1f%% breached (current %.1f%%). Engine halted.",
                    self.max_drawdown_pct * 100,
                    drawdown * 100,
                )

    def reset(self) -> None:
        """Reset risk state (call between runs)."""
        self._peak_value = None
        self._halted = False

    @property
    def is_halted(self) -> bool:
        return self._halted


def build_risk_engine(cfg: object) -> RiskEngine:
    """Build a RiskEngine from config."""
    from trading_platform.core.config import RiskConfig

    if isinstance(cfg, RiskConfig):
        return DefaultRiskEngine(
            max_position_pct=cfg.max_position_pct,
            max_drawdown_pct=cfg.max_drawdown_pct,
            max_order_value=cfg.max_order_value,
            enabled=cfg.enabled,
        )
    return DefaultRiskEngine()
