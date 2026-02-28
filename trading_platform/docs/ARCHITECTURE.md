# Architecture

## Overview

The platform has four layers:

```
┌─────────────────────────────────────────────────────┐
│  Strategy layer                                     │
│  Strategy.on_bar()  →  ctx.submit_order()           │
└────────────────────────┬────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────┐
│  Execution layer                                    │
│  BacktestEngine / SimEngine / LiveEngine            │
│  StrategyContext  →  BrokerAdapter                  │
│  RiskEngine  →  PortfolioLedger                     │
└────────────────────────┬────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────┐
│  Data layer                                         │
│  MarketDataStore  (Parquet or TimescaleDB)           │
│  DataIngestor  (Yahoo, AlphaVantage, Binance)        │
│  UniverseProvider  (Static, CSV, DB)                │
└────────────────────────┬────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────┐
│  Infrastructure                                     │
│  TimescaleDB  /  Parquet files                      │
│  EventJournal  (JSONL)                              │
└─────────────────────────────────────────────────────┘
```

---

## Key design decisions

### 1. Same strategy code in all modes

The `Strategy` interface is identical in backtest, sim, and live modes.
The engine calls `on_bar()` with the same `Bar` objects.
The strategy calls `ctx.submit_order()` with the same `Order` objects.

The engine handles the difference between modes.
The strategy does not need to know which mode it is in.

### 2. No survivorship bias

The `UniverseProvider` returns only symbols that were in the index on a specific date.
This is called point-in-time (PIT) membership.

Example:
- Enron was in the S&P 500 from 1999 to 2001.
- A backtest on 2000-01-01 should include Enron.
- A backtest on 2002-01-01 should not include Enron.

Use `CSVUniverseProvider` or `DBUniverseProvider` for PIT membership.
Use `StaticUniverseProvider` only for quick tests.

### 3. Realistic simulation

The `DefaultSimulator` models:
- Bid/ask spread (configurable in basis points)
- Taker and maker fees
- Slippage (normal distribution)
- Latency (configurable in milliseconds)
- Partial fills (configurable probability)
- Random rejects (configurable probability)

The optional `MicrostructureSimulator` adds:
- Order-book depth
- Price impact (inspired by arXiv:2502.07071)

### 4. Deterministic replay

Every run writes events to an `EventJournal` (JSONL file).
You can replay any run exactly by reading the journal.

Seeds are stored in the config.
The same seed always produces the same fills.

### 5. Data architecture

```
Raw source data
    ↓  (DataIngestor)
Normalized bars  (MarketDataStore)
    ↓  (BacktestEngine)
Derived features  (Strategy)
```

The store is keyed by `(symbol, timestamp, timeframe, venue)`.
Upserts are idempotent.

---

## File structure

```
trading_platform/
├── core/
│   ├── interfaces.py      # All abstract interfaces
│   └── config.py          # Pydantic config schema
├── data/
│   ├── parquet_store.py   # Local Parquet store
│   ├── timescale_store.py # TimescaleDB store
│   ├── store_factory.py   # Build store from config
│   ├── ingestors.py       # Yahoo, AlphaVantage ingestors
│   └── universe.py        # PIT universe providers
├── execution/
│   ├── simulator.py       # DefaultSimulator, MicrostructureSimulator
│   ├── portfolio.py       # InMemoryPortfolioLedger
│   ├── broker_adapter.py  # SimBrokerAdapter, HyperliquidAdapter, CCXTAdapter
│   ├── context.py         # DefaultStrategyContext
│   ├── engines.py         # BacktestEngine, SimEngine, LiveEngine
│   └── engine_factory.py  # Build engine from config
├── risk/
│   └── engine.py          # DefaultRiskEngine
├── journal/
│   └── jsonl_journal.py   # JsonlJournal, NullJournal
├── strategy/
│   └── examples.py        # MomentumStrategy, BuyAndHoldStrategy, MeanReversionStrategy
├── compat/
│   └── shims.py           # Migration shims from stock_data_downloader
├── cli/
│   └── main.py            # CLI entry point
├── db/
│   ├── schema.sql         # TimescaleDB schema
│   ├── docker-compose.yml # Local TimescaleDB
│   ├── alembic.ini        # Alembic config
│   ├── migrations/        # Alembic migrations
│   └── seeds/             # Seed data (S&P 500, FTSE 100)
├── config/
│   ├── backtest.yml       # Backtest config example
│   ├── sim.yml            # Sim config example
│   └── live.yml           # Live config example
├── tests/
│   ├── test_determinism.py
│   ├── test_parity.py
│   ├── test_survivorship_bias.py
│   └── test_ingestion.py
└── docs/
    ├── README.md
    ├── ARCHITECTURE.md
    ├── GLOSSARY.md
    └── TIMESCALEDB.md
```

---

## Event flow

### Backtest mode

```
BacktestEngine.run()
  → load bars from MarketDataStore
  → for each bar:
      → MarketEvent → EventJournal
      → Strategy.on_bar(ctx, bars)
      → ctx.submit_order(order)
      → RiskEngine.check(order)
      → SimBrokerAdapter.submit(order, bar)
      → DefaultSimulator.process_order(order, bar)
      → Fill → PortfolioLedger.apply_fill(fill)
      → FillEvent → EventJournal
  → RunResult
```

### Live mode

```
LiveEngine.run()
  → DataSource.subscribe_realtime_data(callback)
  → on new bar:
      → Strategy.on_bar(ctx, bars)
      → ctx.submit_order(order)
      → RiskEngine.check(order)
      → BrokerAdapter.submit(order, bar)  ← real broker
      → Fill → PortfolioLedger.apply_fill(fill)
```

---

## Open decisions

1. **Alembic migrations**: The `migrations/` folder has an `env.py` but no actual migration files.
   Run `alembic revision --autogenerate` to generate the first migration.

2. **Live data source**: The `LiveEngine` bridges to the existing `DataSourceInterface`.
   A native async data source would be cleaner.

3. **Multi-asset fills**: The current `PortfolioLedger` does not handle margin or cross-asset netting.
   This is sufficient for equity strategies but not for derivatives.

4. **Distributed execution**: The platform is single-process.
   For high-frequency strategies, consider a message queue (e.g. Redis Streams).
