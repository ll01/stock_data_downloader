# Trading Platform

A unified trading research and execution platform.

The same strategy code runs in three modes:

| Mode | What it does |
|------|-------------|
| `backtest` | Replays historical data. Fast. No real money. |
| `sim` | Paper trades in real time. No real money. |
| `live` | Trades with a real broker. Real money. |

---

## Quick start

### 1. Install

```bash
pip install -e ".[trading]"
```

Or with uv:

```bash
uv pip install -e ".[trading]"
```

### 2. Start TimescaleDB (optional, for production)

```bash
docker compose -f trading_platform/db/docker-compose.yml up -d
```

Skip this step if you want to use the local Parquet store (default).

### 3. Download data

```bash
python -m trading_platform.cli.main ingest \
  --config trading_platform/config/backtest.yml \
  --symbols AAPL MSFT GOOG \
  --start 2020-01-01 \
  --end 2023-12-31
```

### 4. Run a backtest

```bash
python -m trading_platform.cli.main backtest \
  --config trading_platform/config/backtest.yml
```

### 5. Run a sim

```bash
python -m trading_platform.cli.main sim \
  --config trading_platform/config/sim.yml
```

### 6. Run live

```bash
python -m trading_platform.cli.main live \
  --config trading_platform/config/live.yml
```

### 7. Replay a run

```bash
python -m trading_platform.cli.main replay \
  --journal ./data/journal/run-abc123.jsonl
```

---

## Write a strategy

```python
# my_strategy.py
from trading_platform.core.interfaces import Bar, Fill, Order, OrderSide, OrderType, Strategy, StrategyContext
from typing import List

class MyStrategy(Strategy):
    strategy_id = "my_strategy"

    def on_start(self, ctx: StrategyContext) -> None:
        print(f"Started in {ctx.mode} mode")

    def on_bar(self, ctx: StrategyContext, bars: List[Bar]) -> None:
        for bar in bars:
            # Buy 1 share of every symbol on every bar
            if ctx.get_position(bar.symbol) == 0:
                ctx.submit_order(Order(
                    symbol=bar.symbol,
                    side=OrderSide.BUY,
                    quantity=1.0,
                    order_type=OrderType.MARKET,
                ))

    def on_fill(self, ctx: StrategyContext, fill: Fill) -> None:
        print(f"Filled: {fill.side.value} {fill.quantity} {fill.symbol} @ {fill.price}")

    def on_stop(self, ctx: StrategyContext) -> None:
        print(f"Final portfolio value: {ctx.get_portfolio_value():.2f}")
```

Point the config at your strategy:

```yaml
strategy: my_strategy.MyStrategy
```

This strategy runs without any changes in backtest, sim, and live modes.

---

## Run tests

```bash
pytest trading_platform/tests/ -v
```

---

## See also

- [Architecture](ARCHITECTURE.md)
- [Glossary](GLOSSARY.md)
- [TimescaleDB](TIMESCALEDB.md)
