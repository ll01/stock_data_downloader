# TimescaleDB Guide

## What is TimescaleDB?

TimescaleDB is a PostgreSQL extension for time-series data.
It adds hypertables: tables partitioned by time.
Time-range queries are much faster than a regular table.

---

## Start the database

```bash
docker compose -f trading_platform/db/docker-compose.yml up -d
```

This starts TimescaleDB on port 5432.

Connect:

```bash
psql -h localhost -p 5432 -U trading -d trading
```

---

## Apply the schema

```bash
psql -h localhost -p 5432 -U trading -d trading \
  -f trading_platform/db/schema.sql
```

This creates all tables and hypertables.

---

## Load seed data

```bash
psql -h localhost -p 5432 -U trading -d trading \
  -f trading_platform/db/seeds/sp500_seed.sql
```

This loads a sample of S&P 500 and FTSE 100 membership history.

---

## Tables

### `bars`

Stores OHLCV bars.
Keyed by `(symbol, timestamp, timeframe, venue)`.

```sql
SELECT timestamp, open, high, low, close, volume
FROM bars
WHERE symbol    = 'AAPL'
  AND timeframe = '1d'
  AND timestamp >= '2023-01-01'
  AND timestamp <  '2024-01-01'
ORDER BY timestamp;
```

### `index_membership`

Stores point-in-time index membership.
Used to prevent survivorship bias.

```sql
-- Get S&P 500 members on 2020-01-02
SELECT symbol
FROM index_membership
WHERE index_name = 'SP500'
  AND added_date  <= '2020-01-02'
  AND (removed_date IS NULL OR removed_date > '2020-01-02')
ORDER BY symbol;
```

### `order_events`

Stores order and fill events.

```sql
-- Get all fills for a run
SELECT timestamp, symbol, side, quantity, price, fee
FROM order_events
WHERE run_id    = 'my-run-001'
  AND event_type = 'filled'
ORDER BY timestamp;
```

### `portfolio_snapshots`

Stores portfolio value over time.

```sql
-- Get equity curve for a run
SELECT timestamp, total_value
FROM portfolio_snapshots
WHERE run_id = 'my-run-001'
ORDER BY timestamp;
```

---

## Upsert bars

The platform uses idempotent upserts.
Running the same ingest job twice does not create duplicates.

```sql
INSERT INTO bars
    (symbol, timestamp, timeframe, venue, open, high, low, close, volume)
VALUES
    ('AAPL', '2024-01-02 00:00:00+00', '1d', 'YAHOO', 185.0, 187.0, 184.5, 186.0, 1000000)
ON CONFLICT (symbol, timestamp, timeframe, venue)
DO UPDATE SET
    open   = EXCLUDED.open,
    high   = EXCLUDED.high,
    low    = EXCLUDED.low,
    close  = EXCLUDED.close,
    volume = EXCLUDED.volume;
```

---

## Indexing strategy

The schema creates these indexes:

| Index | Columns | Purpose |
|-------|---------|---------|
| Primary key | `(symbol, timestamp, timeframe, venue)` | Upsert deduplication |
| `bars_symbol_timeframe_idx` | `(symbol, timeframe, timestamp DESC)` | Fast symbol + timeframe queries |
| `bars_venue_idx` | `(venue, timestamp DESC)` | Fast venue queries |
| `index_membership_lookup_idx` | `(index_name, added_date, removed_date)` | Fast PIT universe queries |

---

## Compression and retention

For high-frequency data (1m bars), enable compression:

```sql
ALTER TABLE bars SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol, timeframe, venue'
);

-- Compress chunks older than 7 days
SELECT add_compression_policy('bars', INTERVAL '7 days');
```

For retention (drop old data):

```sql
-- Drop chunks older than 5 years
SELECT add_retention_policy('bars', INTERVAL '5 years');
```

---

## Alembic migrations

The platform uses Alembic for schema migrations.

```bash
# Apply all migrations
alembic -c trading_platform/db/alembic.ini upgrade head

# Create a new migration
alembic -c trading_platform/db/alembic.ini revision \
  --autogenerate -m "add_new_table"
```

---

## Use TimescaleDB in config

```yaml
store:
  backend: timescaledb
  timescaledb:
    host: localhost
    port: 5432
    database: trading
    user: trading
    password: trading
    pool_size: 5
```

---

## Use local Parquet (no database)

```yaml
store:
  backend: parquet
  parquet:
    root_dir: ./data/parquet
```

This is the default.
No database required.
Good for development and testing.
