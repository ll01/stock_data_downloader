"""
Sample strategies.

These strategies run without any code changes in backtest, sim, and live modes.
The mode is available via ctx.mode but strategies should not need to check it.

MomentumStrategy
----------------
Buys when the close is above the N-bar moving average.
Sells when the close is below the moving average.

This is a simple example.  It is not a recommendation to trade.

Example
-------
>>> strategy = MomentumStrategy(lookback=20, position_size=0.05)
>>> engine = build_engine(cfg, strategy)
>>> result = engine.run()
"""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Deque, Dict, List, Optional

from trading_platform.core.interfaces import (
    Bar,
    Fill,
    Order,
    OrderSide,
    OrderType,
    Strategy,
    StrategyContext,
)

logger = logging.getLogger(__name__)


class MomentumStrategy(Strategy):
    """Simple moving-average momentum strategy.

    Rules
    -----
    - Buy when close > SMA(lookback).
    - Sell when close < SMA(lookback).
    - Size each position as `position_size` fraction of portfolio value.
    - Only one position per symbol at a time.

    This strategy is identical across backtest, sim, and live modes.
    It does not check ctx.mode.

    Parameters
    ----------
    lookback        : number of bars for the moving average (default 20)
    position_size   : fraction of portfolio per position (default 0.05 = 5%)

    Example
    -------
    >>> s = MomentumStrategy(lookback=20, position_size=0.05)
    """

    strategy_id = "momentum"

    def __init__(self, lookback: int = 20, position_size: float = 0.05) -> None:
        self.lookback = lookback
        self.position_size = position_size
        # Per-symbol price history
        self._history: Dict[str, Deque[float]] = defaultdict(
            lambda: deque(maxlen=lookback)
        )

    def on_start(self, ctx: StrategyContext) -> None:
        logger.info(
            "MomentumStrategy started in %s mode (lookback=%d, size=%.0f%%)",
            ctx.mode,
            self.lookback,
            self.position_size * 100,
        )

    def on_bar(self, ctx: StrategyContext, bars: List[Bar]) -> None:
        for bar in bars:
            self._history[bar.symbol].append(bar.close)

            # Need at least `lookback` bars
            if len(self._history[bar.symbol]) < self.lookback:
                continue

            sma = sum(self._history[bar.symbol]) / self.lookback
            close = bar.close
            position = ctx.get_position(bar.symbol)

            if close > sma and position == 0:
                # Buy signal
                portfolio_value = ctx.get_portfolio_value()
                cash = ctx.get_cash()
                target_value = portfolio_value * self.position_size
                qty = target_value / close

                if qty > 0 and cash >= qty * close:
                    order = Order(
                        symbol=bar.symbol,
                        side=OrderSide.BUY,
                        quantity=round(qty, 4),
                        order_type=OrderType.MARKET,
                    )
                    ctx.submit_order(order)
                    logger.debug(
                        "BUY %s qty=%.4f close=%.4f sma=%.4f",
                        bar.symbol, qty, close, sma,
                    )

            elif close < sma and position > 0:
                # Sell signal
                order = Order(
                    symbol=bar.symbol,
                    side=OrderSide.SELL,
                    quantity=position,
                    order_type=OrderType.MARKET,
                )
                ctx.submit_order(order)
                logger.debug(
                    "SELL %s qty=%.4f close=%.4f sma=%.4f",
                    bar.symbol, position, close, sma,
                )

    def on_fill(self, ctx: StrategyContext, fill: Fill) -> None:
        logger.info(
            "Fill: %s %s %.4f @ %.4f  fee=%.4f",
            fill.side.value, fill.symbol, fill.quantity, fill.price, fill.fee,
        )

    def on_stop(self, ctx: StrategyContext) -> None:
        logger.info(
            "MomentumStrategy stopped.  Portfolio value: %.2f",
            ctx.get_portfolio_value(),
        )


class BuyAndHoldStrategy(Strategy):
    """Buy and hold all symbols in equal weight.

    Buys on the first bar.  Never sells.
    Useful as a benchmark.

    Example
    -------
    >>> s = BuyAndHoldStrategy()
    """

    strategy_id = "buy_and_hold"

    def __init__(self) -> None:
        self._bought: set[str] = set()

    def on_start(self, ctx: StrategyContext) -> None:
        logger.info("BuyAndHoldStrategy started in %s mode", ctx.mode)

    def on_bar(self, ctx: StrategyContext, bars: List[Bar]) -> None:
        for bar in bars:
            if bar.symbol in self._bought:
                continue
            if ctx.get_position(bar.symbol) > 0:
                self._bought.add(bar.symbol)
                continue

            cash = ctx.get_cash()
            # Allocate 1/N of cash to each symbol (rough equal weight)
            qty = (cash * 0.10) / bar.close
            if qty < 0.001:
                continue

            order = Order(
                symbol=bar.symbol,
                side=OrderSide.BUY,
                quantity=round(qty, 4),
                order_type=OrderType.MARKET,
            )
            ctx.submit_order(order)
            self._bought.add(bar.symbol)

    def on_fill(self, ctx: StrategyContext, fill: Fill) -> None:
        pass

    def on_stop(self, ctx: StrategyContext) -> None:
        logger.info(
            "BuyAndHoldStrategy stopped.  Portfolio value: %.2f",
            ctx.get_portfolio_value(),
        )


class MeanReversionStrategy(Strategy):
    """Simple mean-reversion strategy using Bollinger Bands.

    Rules
    -----
    - Buy when close < lower band (oversold).
    - Sell when close > upper band (overbought).
    - Band width = mean ± (std_dev * num_std).

    Example
    -------
    >>> s = MeanReversionStrategy(lookback=20, num_std=2.0)
    """

    strategy_id = "mean_reversion"

    def __init__(self, lookback: int = 20, num_std: float = 2.0, position_size: float = 0.05) -> None:
        self.lookback = lookback
        self.num_std = num_std
        self.position_size = position_size
        self._history: Dict[str, Deque[float]] = defaultdict(
            lambda: deque(maxlen=lookback)
        )

    def on_start(self, ctx: StrategyContext) -> None:
        logger.info("MeanReversionStrategy started in %s mode", ctx.mode)

    def on_bar(self, ctx: StrategyContext, bars: List[Bar]) -> None:
        import statistics

        for bar in bars:
            self._history[bar.symbol].append(bar.close)

            if len(self._history[bar.symbol]) < self.lookback:
                continue

            prices = list(self._history[bar.symbol])
            mean = statistics.mean(prices)
            std = statistics.stdev(prices)
            upper = mean + self.num_std * std
            lower = mean - self.num_std * std
            close = bar.close
            position = ctx.get_position(bar.symbol)

            if close < lower and position == 0:
                portfolio_value = ctx.get_portfolio_value()
                cash = ctx.get_cash()
                qty = (portfolio_value * self.position_size) / close
                if qty > 0 and cash >= qty * close:
                    ctx.submit_order(
                        Order(bar.symbol, OrderSide.BUY, round(qty, 4), OrderType.MARKET)
                    )

            elif close > upper and position > 0:
                ctx.submit_order(
                    Order(bar.symbol, OrderSide.SELL, position, OrderType.MARKET)
                )

    def on_fill(self, ctx: StrategyContext, fill: Fill) -> None:
        pass

    def on_stop(self, ctx: StrategyContext) -> None:
        logger.info(
            "MeanReversionStrategy stopped.  Portfolio value: %.2f",
            ctx.get_portfolio_value(),
        )
