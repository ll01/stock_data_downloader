"""
Execution engines for backtest, sim, and live modes.

All three engines implement ExecutionEngine.
The same strategy code runs in all three modes.

BacktestEngine
--------------
- Iterates over historical bars from the data store.
- Calls strategy.on_bar() for each bar.
- Executes orders via SimBrokerAdapter.
- Returns a RunResult with metrics.

SimEngine
---------
- Same as BacktestEngine but runs in real time (or at a speed multiplier).
- Useful for paper trading.

LiveEngine
----------
- Subscribes to live market data.
- Calls strategy.on_bar() for each new bar.
- Executes orders via a real BrokerAdapter.

Example
-------
>>> engine = BacktestEngine(cfg, strategy, store, universe, simulator)
>>> result = engine.run()
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from trading_platform.core.interfaces import (
    Bar,
    BrokerAdapter,
    EventJournal,
    EventKind,
    ExecutionEngine,
    FillEvent,
    MarketDataStore,
    MarketEvent,
    PortfolioLedger,
    RiskEngine,
    RunResult,
    Strategy,
    UniverseProvider,
)
from trading_platform.execution.context import DefaultStrategyContext

logger = logging.getLogger(__name__)


def _compute_metrics(
    equity_curve: pd.Series,
    fills: list,
    start: datetime,
    end: datetime,
    mode: str,
) -> RunResult:
    """Compute summary metrics from an equity curve."""
    if equity_curve.empty:
        return RunResult(
            mode=mode,
            start=start,
            end=end,
            total_return=0.0,
            sharpe_ratio=None,
            max_drawdown=0.0,
            num_trades=len(fills),
            fills=fills,
            equity_curve=equity_curve,
        )

    initial = equity_curve.iloc[0]
    final = equity_curve.iloc[-1]
    total_return = (final - initial) / initial if initial else 0.0

    # Sharpe ratio (annualised, assuming daily bars)
    returns = equity_curve.pct_change().dropna()
    if len(returns) > 1 and returns.std() > 0:
        sharpe = (returns.mean() / returns.std()) * np.sqrt(252)
    else:
        sharpe = None

    # Max drawdown
    rolling_max = equity_curve.cummax()
    drawdown = (equity_curve - rolling_max) / rolling_max
    max_drawdown = float(drawdown.min())

    return RunResult(
        mode=mode,
        start=start,
        end=end,
        total_return=float(total_return),
        sharpe_ratio=float(sharpe) if sharpe is not None else None,
        max_drawdown=max_drawdown,
        num_trades=len(fills),
        fills=fills,
        equity_curve=equity_curve,
    )


class BacktestEngine(ExecutionEngine):
    """Historical backtest engine.

    Iterates over bars from the data store in chronological order.
    Calls strategy.on_bar() for each bar.

    Example
    -------
    >>> engine = BacktestEngine(cfg, strategy, store, universe, simulator)
    >>> result = engine.run()
    """

    def __init__(
        self,
        strategy: Strategy,
        store: MarketDataStore,
        ledger: PortfolioLedger,
        broker: BrokerAdapter,
        risk: RiskEngine,
        journal: EventJournal,
        universe: UniverseProvider,
        symbols: List[str],
        timeframe: str,
        start: datetime,
        end: datetime,
        seed: Optional[int] = None,
    ) -> None:
        self._strategy = strategy
        self._store = store
        self._ledger = ledger
        self._broker = broker
        self._risk = risk
        self._journal = journal
        self._universe = universe
        self._symbols = symbols
        self._timeframe = timeframe
        self._start = start
        self._end = end
        self._seed = seed
        self._stopped = False

    @property
    def mode(self) -> str:
        return "backtest"

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> RunResult:
        """Run the backtest.  Blocks until complete."""
        return asyncio.run(self._run_async())

    async def _run_async(self) -> RunResult:
        ctx = DefaultStrategyContext(
            ledger=self._ledger,
            broker=self._broker,
            store=self._store,
            risk=self._risk,
            mode=self.mode,
        )

        self._strategy.on_start(ctx)

        # Load all bars for all symbols
        all_bars: List[Bar] = []
        for symbol in self._symbols:
            df = self._store.get_bars(symbol, self._timeframe, self._start, self._end)
            if df.empty:
                logger.warning("No bars for %s in store", symbol)
                continue
            for ts, row in df.iterrows():
                all_bars.append(
                    Bar(
                        symbol=symbol,
                        timestamp=ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts,
                        open=float(row.get("open", row.get("Open", 0))),
                        high=float(row.get("high", row.get("High", 0))),
                        low=float(row.get("low", row.get("Low", 0))),
                        close=float(row.get("close", row.get("Close", 0))),
                        volume=float(row.get("volume", row.get("Volume", 0))),
                        timeframe=self._timeframe,
                        venue=str(row.get("venue", "")),
                    )
                )

        # Sort by timestamp
        all_bars.sort(key=lambda b: b.timestamp)

        equity_points: Dict[datetime, float] = {}
        current_prices: Dict[str, float] = {}

        # Group bars by timestamp
        from itertools import groupby

        for ts, group in groupby(all_bars, key=lambda b: b.timestamp):
            if self._stopped:
                break

            bars = list(group)
            for bar in bars:
                ctx.update_bar(bar)
                current_prices[bar.symbol] = bar.close

            ctx.update_prices(current_prices)

            # Journal market event
            market_event = MarketEvent(
                kind=EventKind.MARKET,
                timestamp=ts,
                bars=bars,
            )
            self._journal.write(market_event)

            # Call strategy
            self._strategy.on_bar(ctx, bars)

            # Execute pending orders
            await ctx.flush_orders()

            # Record equity
            equity_points[ts] = self._ledger.get_value(current_prices)

        self._strategy.on_stop(ctx)
        self._journal.flush()

        # Build equity curve
        if equity_points:
            equity_curve = pd.Series(equity_points)
            equity_curve.index = pd.DatetimeIndex(equity_curve.index)
        else:
            equity_curve = pd.Series(dtype=float)

        fills = self._ledger.fills if hasattr(self._ledger, "fills") else []
        return _compute_metrics(equity_curve, fills, self._start, self._end, self.mode)


class SimEngine(ExecutionEngine):
    """Paper-trading sim engine.

    Same logic as BacktestEngine but runs in real time (or at a speed multiplier).
    Useful for testing strategies before going live.

    Example
    -------
    >>> engine = SimEngine(cfg, strategy, store, universe, simulator, speed=60.0)
    >>> engine.run()  # runs until stopped
    """

    def __init__(
        self,
        strategy: Strategy,
        store: MarketDataStore,
        ledger: PortfolioLedger,
        broker: BrokerAdapter,
        risk: RiskEngine,
        journal: EventJournal,
        universe: UniverseProvider,
        symbols: List[str],
        timeframe: str,
        start: datetime,
        end: datetime,
        speed_multiplier: float = 1.0,
        seed: Optional[int] = None,
    ) -> None:
        self._strategy = strategy
        self._store = store
        self._ledger = ledger
        self._broker = broker
        self._risk = risk
        self._journal = journal
        self._universe = universe
        self._symbols = symbols
        self._timeframe = timeframe
        self._start = start
        self._end = end
        self._speed = speed_multiplier
        self._seed = seed
        self._stopped = False

    @property
    def mode(self) -> str:
        return "sim"

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> RunResult:
        return asyncio.run(self._run_async())

    async def _run_async(self) -> RunResult:
        # Sim mode: same as backtest but with real-time pacing
        ctx = DefaultStrategyContext(
            ledger=self._ledger,
            broker=self._broker,
            store=self._store,
            risk=self._risk,
            mode=self.mode,
        )

        self._strategy.on_start(ctx)

        all_bars: List[Bar] = []
        for symbol in self._symbols:
            df = self._store.get_bars(symbol, self._timeframe, self._start, self._end)
            if df.empty:
                continue
            for ts, row in df.iterrows():
                all_bars.append(
                    Bar(
                        symbol=symbol,
                        timestamp=ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts,
                        open=float(row.get("open", row.get("Open", 0))),
                        high=float(row.get("high", row.get("High", 0))),
                        low=float(row.get("low", row.get("Low", 0))),
                        close=float(row.get("close", row.get("Close", 0))),
                        volume=float(row.get("volume", row.get("Volume", 0))),
                        timeframe=self._timeframe,
                        venue=str(row.get("venue", "")),
                    )
                )

        all_bars.sort(key=lambda b: b.timestamp)

        equity_points: Dict[datetime, float] = {}
        current_prices: Dict[str, float] = {}

        _tf_seconds = {
            "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
            "1h": 3600, "4h": 14400, "1d": 86400,
        }
        bar_seconds = _tf_seconds.get(self._timeframe, 86400)
        sleep_seconds = bar_seconds / self._speed

        from itertools import groupby

        for ts, group in groupby(all_bars, key=lambda b: b.timestamp):
            if self._stopped:
                break

            bars = list(group)
            for bar in bars:
                ctx.update_bar(bar)
                current_prices[bar.symbol] = bar.close

            ctx.update_prices(current_prices)
            self._strategy.on_bar(ctx, bars)
            await ctx.flush_orders()
            equity_points[ts] = self._ledger.get_value(current_prices)

            # Pace the simulation
            if sleep_seconds > 0:
                await asyncio.sleep(sleep_seconds)

        self._strategy.on_stop(ctx)
        self._journal.flush()

        if equity_points:
            equity_curve = pd.Series(equity_points)
            equity_curve.index = pd.DatetimeIndex(equity_curve.index)
        else:
            equity_curve = pd.Series(dtype=float)

        fills = self._ledger.fills if hasattr(self._ledger, "fills") else []
        return _compute_metrics(equity_curve, fills, self._start, self._end, self.mode)


class LiveEngine(ExecutionEngine):
    """Live trading engine.

    Subscribes to live market data and calls strategy.on_bar() for each new bar.
    Uses a real BrokerAdapter for order execution.

    Note: This engine runs until stop() is called.

    Example
    -------
    >>> engine = LiveEngine(strategy, broker, ledger, risk, journal)
    >>> engine.run()  # blocks until stop() is called
    """

    def __init__(
        self,
        strategy: Strategy,
        store: MarketDataStore,
        ledger: PortfolioLedger,
        broker: BrokerAdapter,
        risk: RiskEngine,
        journal: EventJournal,
        symbols: List[str],
        timeframe: str,
        data_source: object,  # DataSourceInterface from existing code
    ) -> None:
        self._strategy = strategy
        self._store = store
        self._ledger = ledger
        self._broker = broker
        self._risk = risk
        self._journal = journal
        self._symbols = symbols
        self._timeframe = timeframe
        self._data_source = data_source
        self._stopped = False
        self._ctx: Optional[DefaultStrategyContext] = None

    @property
    def mode(self) -> str:
        return "live"

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> RunResult:
        return asyncio.run(self._run_async())

    async def _run_async(self) -> RunResult:
        start = datetime.now(timezone.utc)
        current_prices: Dict[str, float] = {}

        self._ctx = DefaultStrategyContext(
            ledger=self._ledger,
            broker=self._broker,
            store=self._store,
            risk=self._risk,
            mode=self.mode,
        )

        self._strategy.on_start(self._ctx)

        async def _on_bar(kind: str, payload: object) -> None:
            if self._stopped:
                return
            if kind != "price_update" or not payload:
                return

            bars: List[Bar] = []
            for item in payload:
                if not isinstance(item, dict):
                    continue
                symbol = item.get("ticker", item.get("symbol", ""))
                ts_str = item.get("timestamp", "")
                try:
                    ts = datetime.fromisoformat(ts_str)
                except Exception:
                    ts = datetime.now(timezone.utc)
                bar = Bar(
                    symbol=symbol,
                    timestamp=ts,
                    open=float(item.get("open", 0)),
                    high=float(item.get("high", 0)),
                    low=float(item.get("low", 0)),
                    close=float(item.get("close", 0)),
                    volume=float(item.get("volume", 0)),
                    timeframe=self._timeframe,
                    venue="LIVE",
                )
                bars.append(bar)
                current_prices[symbol] = bar.close

            if not bars:
                return

            for bar in bars:
                self._ctx.update_bar(bar)
            self._ctx.update_prices(current_prices)

            self._strategy.on_bar(self._ctx, bars)
            await self._ctx.flush_orders()

        await self._data_source.subscribe_realtime_data(_on_bar)

        # Wait until stopped
        while not self._stopped:
            await asyncio.sleep(1)

        await self._data_source.unsubscribe_realtime_data()
        self._strategy.on_stop(self._ctx)
        self._journal.flush()

        end = datetime.now(timezone.utc)
        fills = self._ledger.fills if hasattr(self._ledger, "fills") else []
        return RunResult(
            mode=self.mode,
            start=start,
            end=end,
            total_return=0.0,
            sharpe_ratio=None,
            max_drawdown=0.0,
            num_trades=len(fills),
            fills=fills,
        )
