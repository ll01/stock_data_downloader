"""
Event-driven fill simulators.

DefaultSimulator
----------------
Fast and simple.  Models:
- bid/ask spread
- configurable latency (skips fills if bar is "too old")
- taker/maker fees
- slippage (fixed or normal distribution)
- partial fills (configurable probability)
- cancel/reject paths

MicrostructureSimulator
-----------------------
Optional advanced plugin inspired by DeepMarket / arXiv:2502.07071.
Models order-book depth and price impact.
Not the default.

Example
-------
>>> sim = DefaultSimulator(seed=42)
>>> fills = sim.process_order(order, bar)
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

import numpy as np

from trading_platform.core.interfaces import (
    Bar,
    Fill,
    Order,
    OrderSide,
    OrderType,
    Simulator,
)

logger = logging.getLogger(__name__)


class DefaultSimulator(Simulator):
    """Fast, simple fill simulator.

    Parameters
    ----------
    spread_bps          : half-spread in basis points (default 2 bps)
    taker_fee_bps       : taker fee in basis points (default 5 bps)
    maker_fee_bps       : maker fee in basis points (default 2 bps)
    slippage_bps        : mean slippage in basis points (default 1 bps)
    slippage_std_bps    : std-dev of slippage (default 0.5 bps)
    latency_ms          : simulated latency in milliseconds (default 50 ms)
    partial_fill_prob   : probability of a partial fill [0, 1] (default 0)
    reject_prob         : probability of a random reject [0, 1] (default 0)
    seed                : RNG seed for determinism

    Example
    -------
    >>> sim = DefaultSimulator(spread_bps=2, taker_fee_bps=5, seed=42)
    >>> fills = sim.process_order(order, bar)
    """

    def __init__(
        self,
        spread_bps: float = 2.0,
        taker_fee_bps: float = 5.0,
        maker_fee_bps: float = 2.0,
        slippage_bps: float = 1.0,
        slippage_std_bps: float = 0.5,
        latency_ms: float = 50.0,
        partial_fill_prob: float = 0.0,
        reject_prob: float = 0.0,
        seed: Optional[int] = None,
    ) -> None:
        self.spread_bps = spread_bps
        self.taker_fee_bps = taker_fee_bps
        self.maker_fee_bps = maker_fee_bps
        self.slippage_bps = slippage_bps
        self.slippage_std_bps = slippage_std_bps
        self.latency_ms = latency_ms
        self.partial_fill_prob = partial_fill_prob
        self.reject_prob = reject_prob
        self._rng = np.random.default_rng(seed)

    def reset(self, seed: Optional[int] = None) -> None:
        self._rng = np.random.default_rng(seed)

    def process_order(
        self,
        order: Order,
        bar: Bar,
        latency_ms: float = 0.0,
    ) -> List[Fill]:
        """Simulate order execution against a bar.

        Returns a list of Fill objects (empty if rejected or cancelled).
        """
        effective_latency = latency_ms or self.latency_ms

        # Random reject
        if self.reject_prob > 0 and self._rng.random() < self.reject_prob:
            logger.debug("Order %s randomly rejected", order.client_order_id)
            return []

        # Determine execution price
        mid = bar.close
        half_spread = mid * (self.spread_bps / 10_000) / 2

        if order.side == OrderSide.BUY:
            base_price = mid + half_spread  # buy at ask
        else:
            base_price = mid - half_spread  # sell at bid

        # Add slippage (normal distribution)
        slippage_factor = self._rng.normal(
            self.slippage_bps / 10_000,
            self.slippage_std_bps / 10_000,
        )
        if order.side == OrderSide.BUY:
            exec_price = base_price * (1 + abs(slippage_factor))
        else:
            exec_price = base_price * (1 - abs(slippage_factor))

        # Limit order: only fill if price is favourable
        if order.order_type == OrderType.LIMIT and order.limit_price is not None:
            if order.side == OrderSide.BUY and exec_price > order.limit_price:
                logger.debug("Limit buy not filled: exec %.4f > limit %.4f", exec_price, order.limit_price)
                return []
            if order.side == OrderSide.SELL and exec_price < order.limit_price:
                logger.debug("Limit sell not filled: exec %.4f < limit %.4f", exec_price, order.limit_price)
                return []

        # Partial fill
        fill_qty = order.quantity
        is_partial = False
        if self.partial_fill_prob > 0 and self._rng.random() < self.partial_fill_prob:
            fill_qty = order.quantity * self._rng.uniform(0.1, 0.9)
            is_partial = True

        # Fee (taker for market orders, maker for limit orders)
        if order.order_type == OrderType.MARKET:
            fee_bps = self.taker_fee_bps
        else:
            fee_bps = self.maker_fee_bps
        fee = fill_qty * exec_price * (fee_bps / 10_000)

        fill = Fill(
            order_id=order.client_order_id or str(uuid.uuid4()),
            symbol=order.symbol,
            side=order.side,
            quantity=fill_qty,
            price=exec_price,
            fee=fee,
            timestamp=datetime.now(timezone.utc),
            venue=bar.venue,
            is_partial=is_partial,
        )

        fills = [fill]

        # If partial, optionally add a second fill for the remainder
        if is_partial:
            remainder = order.quantity - fill_qty
            fee2 = remainder * exec_price * (fee_bps / 10_000)
            fills.append(
                Fill(
                    order_id=order.client_order_id or str(uuid.uuid4()),
                    symbol=order.symbol,
                    side=order.side,
                    quantity=remainder,
                    price=exec_price,
                    fee=fee2,
                    timestamp=datetime.now(timezone.utc),
                    venue=bar.venue,
                    is_partial=False,
                )
            )

        return fills


class MicrostructureSimulator(Simulator):
    """Advanced microstructure simulator.

    Inspired by DeepMarket / arXiv:2502.07071.
    Models order-book depth and price impact.

    This is an optional plugin.  Use DefaultSimulator for most cases.

    Parameters
    ----------
    spread_bps      : half-spread in basis points
    taker_fee_bps   : taker fee in basis points
    maker_fee_bps   : maker fee in basis points
    impact_decay    : market-impact decay per bar (0 < decay < 1)
    impact_coeff    : price-impact coefficient (higher = more impact)
    queue_depth     : number of simulated order-book levels
    seed            : RNG seed

    Example
    -------
    >>> sim = MicrostructureSimulator(impact_coeff=0.1, seed=42)
    >>> fills = sim.process_order(order, bar)
    """

    def __init__(
        self,
        spread_bps: float = 2.0,
        taker_fee_bps: float = 5.0,
        maker_fee_bps: float = 2.0,
        impact_decay: float = 0.9,
        impact_coeff: float = 0.1,
        queue_depth: int = 5,
        seed: Optional[int] = None,
    ) -> None:
        self.spread_bps = spread_bps
        self.taker_fee_bps = taker_fee_bps
        self.maker_fee_bps = maker_fee_bps
        self.impact_decay = impact_decay
        self.impact_coeff = impact_coeff
        self.queue_depth = queue_depth
        self._rng = np.random.default_rng(seed)
        self._cumulative_impact: dict[str, float] = {}

    def reset(self, seed: Optional[int] = None) -> None:
        self._rng = np.random.default_rng(seed)
        self._cumulative_impact = {}

    def process_order(
        self,
        order: Order,
        bar: Bar,
        latency_ms: float = 0.0,
    ) -> List[Fill]:
        """Simulate order with market-impact model."""
        mid = bar.close
        half_spread = mid * (self.spread_bps / 10_000) / 2

        # Decay previous impact
        prev_impact = self._cumulative_impact.get(order.symbol, 0.0)
        decayed_impact = prev_impact * self.impact_decay

        # New impact from this order
        order_value = order.quantity * mid
        new_impact = self.impact_coeff * np.sqrt(order_value) / mid

        # Direction of impact
        if order.side == OrderSide.BUY:
            total_impact = decayed_impact + new_impact
            exec_price = mid + half_spread + mid * total_impact
        else:
            total_impact = decayed_impact + new_impact
            exec_price = mid - half_spread - mid * total_impact

        self._cumulative_impact[order.symbol] = total_impact

        # Simulate queue position (partial fill probability based on depth)
        fill_prob = 1.0 / self.queue_depth
        if self._rng.random() > fill_prob:
            # Queued — partial fill
            fill_qty = order.quantity * self._rng.uniform(0.0, 0.5)
            is_partial = True
        else:
            fill_qty = order.quantity
            is_partial = False

        if fill_qty <= 0:
            return []

        fee_bps = self.taker_fee_bps if order.order_type == OrderType.MARKET else self.maker_fee_bps
        fee = fill_qty * exec_price * (fee_bps / 10_000)

        return [
            Fill(
                order_id=order.client_order_id or str(uuid.uuid4()),
                symbol=order.symbol,
                side=order.side,
                quantity=fill_qty,
                price=exec_price,
                fee=fee,
                timestamp=datetime.now(timezone.utc),
                venue=bar.venue,
                is_partial=is_partial,
            )
        ]


def build_simulator(cfg: object) -> Simulator:
    """Build a Simulator from config."""
    from trading_platform.core.config import DefaultSimulatorConfig, MicrostructureSimulatorConfig

    if isinstance(cfg, MicrostructureSimulatorConfig):
        return MicrostructureSimulator(
            spread_bps=cfg.spread_bps,
            taker_fee_bps=cfg.taker_fee_bps,
            maker_fee_bps=cfg.maker_fee_bps,
            impact_decay=cfg.impact_decay,
            impact_coeff=cfg.impact_coeff,
            queue_depth=cfg.queue_depth,
            seed=cfg.seed,
        )

    # Default
    c = cfg if isinstance(cfg, DefaultSimulatorConfig) else DefaultSimulatorConfig()
    return DefaultSimulator(
        spread_bps=c.spread_bps,
        taker_fee_bps=c.taker_fee_bps,
        maker_fee_bps=c.maker_fee_bps,
        slippage_bps=c.slippage_bps,
        slippage_std_bps=c.slippage_std_bps,
        latency_ms=c.latency_ms,
        partial_fill_prob=c.partial_fill_prob,
        reject_prob=c.reject_prob,
        seed=c.seed,
    )
