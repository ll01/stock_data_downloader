"""
Core interfaces for the trading platform.

All interfaces use Python Protocol or ABC so concrete classes
do not need to inherit from them (structural subtyping).

Glossary
--------
Bar       : One OHLCV candle for one symbol.
Order     : An instruction to buy or sell.
Fill      : A confirmed execution of an order (partial or full).
Event     : Any timestamped thing that happened (market, order, fill, …).
Universe  : The set of symbols tradeable on a given date.
PIT       : Point-in-time — data as it was known on a specific date.
Venue     : Exchange or data source (e.g. "NYSE", "BINANCE").
Timeframe : Bar duration (e.g. "1m", "1h", "1d").
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence

import pandas as pd


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Bar:
    """One OHLCV candle.

    Example
    -------
    >>> bar = Bar("AAPL", datetime(2024,1,2), 185.0, 187.0, 184.5, 186.0, 1_000_000, "1d", "NASDAQ")
    """

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    timeframe: str          # "1m", "5m", "1h", "1d", …
    venue: str              # "NASDAQ", "NYSE", "BINANCE", …
    vwap: Optional[float] = None
    bid: Optional[float] = None
    ask: Optional[float] = None


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


class OrderStatus(str, Enum):
    PENDING = "pending"
    OPEN = "open"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class Order:
    """An instruction to buy or sell a symbol.

    Example
    -------
    >>> o = Order("AAPL", OrderSide.BUY, 10.0, OrderType.MARKET)
    """

    symbol: str
    side: OrderSide
    quantity: float
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    client_order_id: Optional[str] = None
    strategy_id: Optional[str] = None
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Fill:
    """A confirmed (partial or full) execution of an order.

    Example
    -------
    >>> f = Fill("oid-1", "AAPL", OrderSide.BUY, 10.0, 186.0, 0.05)
    """

    order_id: str
    symbol: str
    side: OrderSide
    quantity: float         # shares/contracts filled
    price: float            # execution price
    fee: float              # total fee in cash
    timestamp: datetime = field(default_factory=datetime.utcnow)
    venue: str = ""
    is_partial: bool = False


@dataclass
class OrderResult:
    """Result returned after submitting an order.

    Example
    -------
    >>> r = OrderResult("oid-1", OrderStatus.FILLED, fills=[fill])
    """

    order_id: str
    status: OrderStatus
    fills: List[Fill] = field(default_factory=list)
    message: Optional[str] = None


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


class EventKind(str, Enum):
    MARKET = "market"
    ORDER = "order"
    FILL = "fill"
    SIGNAL = "signal"
    RISK = "risk"
    SYSTEM = "system"


@dataclass
class Event:
    """Base event.  All events carry a timestamp and kind."""

    kind: EventKind
    timestamp: datetime
    payload: Any = None


@dataclass
class MarketEvent(Event):
    """Fired when a new bar arrives."""

    bars: List[Bar] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.kind = EventKind.MARKET


@dataclass
class OrderEvent(Event):
    """Fired when an order is submitted or its status changes."""

    order: Optional[Order] = None
    result: Optional[OrderResult] = None

    def __post_init__(self) -> None:
        self.kind = EventKind.ORDER


@dataclass
class FillEvent(Event):
    """Fired when a fill is confirmed."""

    fill: Optional[Fill] = None

    def __post_init__(self) -> None:
        self.kind = EventKind.FILL


# ---------------------------------------------------------------------------
# Interfaces
# ---------------------------------------------------------------------------


class MarketDataStore(abc.ABC):
    """Persistent store for normalized market data.

    Implementations
    ---------------
    - TimescaleDBStore  (primary)
    - ParquetStore      (local offline fallback)

    Example
    -------
    >>> bars = store.get_bars("AAPL", "1d", start, end)
    """

    @abc.abstractmethod
    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
        venue: str = "",
    ) -> pd.DataFrame:
        """Return OHLCV bars as a DataFrame indexed by timestamp."""

    @abc.abstractmethod
    def upsert_bars(self, bars: Sequence[Bar]) -> int:
        """Insert or update bars.  Returns number of rows written."""

    @abc.abstractmethod
    def get_symbols(self, venue: str = "") -> List[str]:
        """Return all symbols available in the store."""

    @abc.abstractmethod
    def latest_timestamp(self, symbol: str, timeframe: str, venue: str = "") -> Optional[datetime]:
        """Return the most recent bar timestamp for a symbol."""


class DataIngestor(abc.ABC):
    """Fetches raw data from an external source and writes to MarketDataStore.

    Implementations
    ---------------
    - YahooFinanceIngestor
    - AlphaVantageIngestor
    - BinanceIngestor

    Example
    -------
    >>> ingestor.ingest(["AAPL", "MSFT"], "1d", start, end)
    """

    @abc.abstractmethod
    def ingest(
        self,
        symbols: List[str],
        timeframe: str,
        start: datetime,
        end: datetime,
        venue: str = "",
    ) -> int:
        """Download and store bars.  Returns number of bars written."""

    @abc.abstractmethod
    def ingest_incremental(self, symbols: List[str], timeframe: str, venue: str = "") -> int:
        """Fetch only bars newer than the latest stored timestamp."""


class UniverseProvider(abc.ABC):
    """Point-in-time universe membership.

    Prevents survivorship bias by returning only symbols that were
    in the index on a specific date.

    Implementations
    ---------------
    - SP500UniverseProvider
    - FTSE100UniverseProvider
    - StaticUniverseProvider

    Example
    -------
    >>> symbols = provider.get_universe("SP500", date(2020, 1, 2))
    """

    @abc.abstractmethod
    def get_universe(self, index_name: str, as_of: date) -> List[str]:
        """Return symbols that were in the index on `as_of` date."""

    @abc.abstractmethod
    def was_member(self, index_name: str, symbol: str, as_of: date) -> bool:
        """Return True if symbol was in the index on `as_of` date."""

    @abc.abstractmethod
    def get_membership_history(
        self, index_name: str, symbol: str
    ) -> List[Dict[str, Any]]:
        """Return list of {added: date, removed: date | None} dicts."""


class Strategy(abc.ABC):
    """Strategy interface.  Identical across backtest, sim, and live modes.

    The engine calls on_bar() for every new bar.
    The strategy calls ctx.submit_order() to place orders.

    Example
    -------
    >>> class MyStrategy(Strategy):
    ...     def on_bar(self, ctx, bars):
    ...         for bar in bars:
    ...             if bar.close > bar.open:
    ...                 ctx.submit_order(Order(bar.symbol, OrderSide.BUY, 1.0))
    """

    strategy_id: str = "unnamed"

    @abc.abstractmethod
    def on_start(self, ctx: "StrategyContext") -> None:
        """Called once before the first bar."""

    @abc.abstractmethod
    def on_bar(self, ctx: "StrategyContext", bars: List[Bar]) -> None:
        """Called on every new bar.  Place orders via ctx.submit_order()."""

    @abc.abstractmethod
    def on_fill(self, ctx: "StrategyContext", fill: Fill) -> None:
        """Called when a fill is confirmed."""

    @abc.abstractmethod
    def on_stop(self, ctx: "StrategyContext") -> None:
        """Called once after the last bar."""


class StrategyContext(abc.ABC):
    """Context passed to the strategy on every callback.

    The strategy uses this to submit orders, read portfolio state,
    and access historical data.
    """

    @abc.abstractmethod
    def submit_order(self, order: Order) -> str:
        """Submit an order.  Returns a client order ID."""

    @abc.abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""

    @abc.abstractmethod
    def get_position(self, symbol: str) -> float:
        """Return current net position in shares/contracts."""

    @abc.abstractmethod
    def get_cash(self) -> float:
        """Return available cash."""

    @abc.abstractmethod
    def get_portfolio_value(self) -> float:
        """Return total portfolio value (cash + positions)."""

    @abc.abstractmethod
    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        lookback: int,
    ) -> pd.DataFrame:
        """Return the last `lookback` bars for a symbol."""

    @property
    @abc.abstractmethod
    def current_timestamp(self) -> datetime:
        """The timestamp of the current bar."""

    @property
    @abc.abstractmethod
    def mode(self) -> str:
        """One of 'backtest', 'sim', 'live'."""


class ExecutionEngine(abc.ABC):
    """Drives the event loop for a given mode.

    Implementations
    ---------------
    - BacktestEngine
    - SimEngine
    - LiveEngine

    Example
    -------
    >>> engine = BacktestEngine(config, strategy, data_store, universe)
    >>> result = engine.run()
    """

    @abc.abstractmethod
    def run(self) -> "RunResult":
        """Start the engine.  Blocks until done (backtest) or interrupted (live)."""

    @abc.abstractmethod
    def stop(self) -> None:
        """Gracefully stop the engine."""

    @property
    @abc.abstractmethod
    def mode(self) -> str:
        """One of 'backtest', 'sim', 'live'."""


class BrokerAdapter(abc.ABC):
    """Adapter between the engine and a real or simulated broker.

    Implementations
    ---------------
    - SimBrokerAdapter   (uses Simulator)
    - HyperliquidAdapter
    - CCXTAdapter

    Example
    -------
    >>> result = await adapter.submit(order, current_bar)
    """

    @abc.abstractmethod
    async def submit(self, order: Order, bar: Bar) -> OrderResult:
        """Submit an order and return the result."""

    @abc.abstractmethod
    async def cancel(self, order_id: str) -> bool:
        """Cancel an open order."""

    @abc.abstractmethod
    async def get_open_orders(self) -> List[Order]:
        """Return all open orders."""

    @abc.abstractmethod
    async def get_balance(self) -> Dict[str, float]:
        """Return cash and position balances."""


class Simulator(abc.ABC):
    """Event-driven fill simulator.

    Applies spread, latency, fees, slippage, and partial fills.

    Implementations
    ---------------
    - DefaultSimulator      (fast, simple)
    - MicrostructureSimulator (optional, advanced)

    Example
    -------
    >>> fills = sim.process_order(order, bar, latency_ms=50)
    """

    @abc.abstractmethod
    def process_order(
        self,
        order: Order,
        bar: Bar,
        latency_ms: float = 0.0,
    ) -> List[Fill]:
        """Simulate order execution.  Returns zero or more fills."""

    @abc.abstractmethod
    def reset(self, seed: Optional[int] = None) -> None:
        """Reset RNG state for deterministic replay."""


class PortfolioLedger(abc.ABC):
    """Tracks cash, positions, and P&L.

    Example
    -------
    >>> ledger.apply_fill(fill)
    >>> print(ledger.get_value(prices))
    """

    @abc.abstractmethod
    def apply_fill(self, fill: Fill) -> None:
        """Update positions and cash from a fill."""

    @abc.abstractmethod
    def get_position(self, symbol: str) -> float:
        """Return net position in shares/contracts."""

    @abc.abstractmethod
    def get_cash(self) -> float:
        """Return available cash."""

    @abc.abstractmethod
    def get_value(self, prices: Dict[str, float]) -> float:
        """Return total portfolio value at given prices."""

    @abc.abstractmethod
    def snapshot(self) -> Dict[str, Any]:
        """Return a serialisable snapshot of the ledger."""

    @abc.abstractmethod
    def restore(self, snapshot: Dict[str, Any]) -> None:
        """Restore ledger from a snapshot."""


class RiskEngine(abc.ABC):
    """Pre-trade and post-trade risk checks.

    Example
    -------
    >>> ok, reason = risk.check(order, ledger)
    """

    @abc.abstractmethod
    def check(
        self,
        order: Order,
        ledger: PortfolioLedger,
        bar: Optional[Bar] = None,
    ) -> tuple[bool, Optional[str]]:
        """Return (True, None) if order passes, (False, reason) if rejected."""

    @abc.abstractmethod
    def on_fill(self, fill: Fill, ledger: PortfolioLedger) -> None:
        """Update risk state after a fill."""


class EventJournal(abc.ABC):
    """Append-only log of all events for deterministic replay.

    Example
    -------
    >>> journal.write(event)
    >>> for event in journal.replay(start, end):
    ...     engine.handle(event)
    """

    @abc.abstractmethod
    def write(self, event: Event) -> None:
        """Append an event to the journal."""

    @abc.abstractmethod
    def replay(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> Iterator[Event]:
        """Yield events in order, optionally filtered by time range."""

    @abc.abstractmethod
    def flush(self) -> None:
        """Flush any buffered writes to storage."""

    @abc.abstractmethod
    def close(self) -> None:
        """Close the journal."""


# ---------------------------------------------------------------------------
# Run result
# ---------------------------------------------------------------------------


@dataclass
class RunResult:
    """Summary returned by ExecutionEngine.run().

    Example
    -------
    >>> result.total_return  # 0.12 means +12%
    """

    mode: str
    start: datetime
    end: datetime
    total_return: float
    sharpe_ratio: Optional[float]
    max_drawdown: float
    num_trades: int
    fills: List[Fill] = field(default_factory=list)
    equity_curve: Optional[pd.Series] = None
    meta: Dict[str, Any] = field(default_factory=dict)
