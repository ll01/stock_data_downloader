# Glossary

Plain-language definitions for terms used in this platform.

---

**Bar**
One OHLCV candle.
Contains: symbol, timestamp, open, high, low, close, volume, timeframe, venue.
Example: AAPL on 2024-01-02, daily bar, close = $186.

---

**Backtest**
Running a strategy on historical data.
No real money is used.
The goal is to see how the strategy would have performed.

---

**Basis point (bps)**
One hundredth of one percent.
100 bps = 1%.
Used to express fees and spreads.
Example: 5 bps fee = 0.05% fee.

---

**Bid/ask spread**
The difference between the buy price (ask) and sell price (bid).
You buy at the ask and sell at the bid.
The spread is a cost of trading.

---

**BrokerAdapter**
The interface between the engine and a broker or exchange.
In backtest/sim mode: uses a Simulator.
In live mode: uses a real broker API.

---

**Corporate action**
An event that changes a stock's price or shares outstanding.
Examples: stock split, dividend, spinoff.
Must be adjusted for in historical data.

---

**DataIngestor**
Downloads raw data from an external source and stores it.
Examples: YahooFinanceIngestor, AlphaVantageIngestor.

---

**Drawdown**
The peak-to-trough decline in portfolio value.
Max drawdown = the largest such decline over a period.
Example: portfolio goes from $100k to $80k = 20% drawdown.

---

**Equity curve**
A time series of portfolio value over time.
Used to visualise strategy performance.

---

**EventJournal**
An append-only log of all events (market, order, fill).
Used for deterministic replay.

---

**ExecutionEngine**
Drives the event loop for a given mode.
Calls `Strategy.on_bar()` for each new bar.
Handles order submission and fill processing.

---

**Fee**
A cost charged by the broker for each trade.
Expressed in basis points or as a flat amount.
Taker fee: for market orders (takes liquidity).
Maker fee: for limit orders (adds liquidity).

---

**Fill**
A confirmed execution of an order.
May be partial (only part of the order was filled).

---

**Hypertable**
A TimescaleDB table partitioned by time.
Queries on time ranges are much faster than a regular table.

---

**Latency**
The delay between submitting an order and it being executed.
In live trading: network and exchange processing time.
In simulation: configurable (default 50 ms).

---

**Ledger**
See PortfolioLedger.

---

**Live mode**
Trading with a real broker using real money.
The same strategy code runs as in backtest and sim modes.

---

**MarketDataStore**
Stores and retrieves normalized OHLCV bars.
Implementations: ParquetStore (local), TimescaleStore (database).

---

**Mode**
One of: `backtest`, `sim`, `live`.
Set in the config file.

---

**OHLCV**
Open, High, Low, Close, Volume.
The standard format for a price bar.
Note: "OCLH" is a typo for "OHLC".

---

**Order**
An instruction to buy or sell a symbol.
Types: market, limit, stop.

---

**PortfolioLedger**
Tracks cash, positions, and P&L.
Updated after each fill.

---

**PIT (Point-in-time)**
Data as it was known on a specific date.
Used to prevent look-ahead bias and survivorship bias.

---

**Partial fill**
When only part of an order is executed.
Example: you order 100 shares but only 60 are filled.

---

**RiskEngine**
Checks orders before they are submitted.
Rejects orders that violate risk limits.
Example: max position size, max drawdown.

---

**Seed**
A number used to initialise a random number generator.
The same seed always produces the same random numbers.
Used for deterministic replay.

---

**Sharpe ratio**
A measure of risk-adjusted return.
Higher is better.
Formula: (mean return - risk-free rate) / std dev of returns.
Annualised by multiplying by sqrt(252) for daily returns.

---

**Sim mode**
Paper trading in real time (or at a speed multiplier).
No real money is used.
Uses the same simulator as backtest mode.

---

**Simulator**
Models order execution in backtest and sim modes.
Applies spread, fees, slippage, latency, and partial fills.

---

**Slippage**
The difference between the expected price and the actual fill price.
Caused by market impact and latency.
Modelled as a normal distribution in the DefaultSimulator.

---

**Strategy**
User-defined trading logic.
Implements `on_start()`, `on_bar()`, `on_fill()`, `on_stop()`.
The same code runs in all three modes.

---

**StrategyContext**
Passed to the strategy on every callback.
Provides: `submit_order()`, `get_position()`, `get_cash()`, `get_bars()`.

---

**Survivorship bias**
The error of only including assets that survived to the present.
Example: a backtest that only includes current S&P 500 members
will overestimate returns because it excludes companies that went bankrupt.
Fix: use point-in-time universe membership.

---

**Timeframe**
The duration of one bar.
Examples: `1m` (1 minute), `1h` (1 hour), `1d` (1 day).

---

**TimescaleDB**
A PostgreSQL extension for time-series data.
Uses hypertables for fast time-range queries.

---

**Universe**
The set of symbols tradeable on a given date.
See UniverseProvider.

---

**UniverseProvider**
Returns the set of symbols in an index on a specific date.
Prevents survivorship bias.
Implementations: StaticUniverseProvider, CSVUniverseProvider, DBUniverseProvider.

---

**Venue**
The exchange or data source.
Examples: `NASDAQ`, `NYSE`, `BINANCE`, `YAHOO`.

---

**VWAP**
Volume-weighted average price.
The average price weighted by volume.
Used as a benchmark for execution quality.
