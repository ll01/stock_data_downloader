-- TimescaleDB schema for the trading platform
-- -----------------------------------------------
-- Run this file once to set up the database.
-- All tables use idempotent CREATE IF NOT EXISTS.
--
-- Usage:
--   psql -U trading -d trading -f schema.sql

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------------------------------------------------------------------------
-- OHLCV bars
-- ---------------------------------------------------------------------------
-- Primary time-series table.
-- Keyed by (symbol, timestamp, timeframe, venue).
-- Upserts are idempotent.

CREATE TABLE IF NOT EXISTS bars (
    symbol      TEXT             NOT NULL,
    timestamp   TIMESTAMPTZ      NOT NULL,
    timeframe   TEXT             NOT NULL,
    venue       TEXT             NOT NULL DEFAULT '',
    open        DOUBLE PRECISION NOT NULL,
    high        DOUBLE PRECISION NOT NULL,
    low         DOUBLE PRECISION NOT NULL,
    close       DOUBLE PRECISION NOT NULL,
    volume      DOUBLE PRECISION NOT NULL,
    vwap        DOUBLE PRECISION,
    bid         DOUBLE PRECISION,
    ask         DOUBLE PRECISION,
    PRIMARY KEY (symbol, timestamp, timeframe, venue)
);

-- Convert to hypertable (partitioned by timestamp)
SELECT create_hypertable(
    'bars', 'timestamp',
    if_not_exists => TRUE,
    migrate_data  => TRUE
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS bars_symbol_timeframe_idx
    ON bars (symbol, timeframe, timestamp DESC);

CREATE INDEX IF NOT EXISTS bars_venue_idx
    ON bars (venue, timestamp DESC);

-- Compression policy: compress chunks older than 7 days
-- (only for high-frequency data; adjust for daily bars)
-- ALTER TABLE bars SET (
--     timescaledb.compress,
--     timescaledb.compress_segmentby = 'symbol, timeframe, venue'
-- );
-- SELECT add_compression_policy('bars', INTERVAL '7 days');

-- Retention policy: drop chunks older than 5 years
-- SELECT add_retention_policy('bars', INTERVAL '5 years');


-- ---------------------------------------------------------------------------
-- Trades / quotes (optional, high-frequency)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS trades (
    symbol      TEXT             NOT NULL,
    timestamp   TIMESTAMPTZ      NOT NULL,
    venue       TEXT             NOT NULL DEFAULT '',
    price       DOUBLE PRECISION NOT NULL,
    quantity    DOUBLE PRECISION NOT NULL,
    side        TEXT,            -- 'buy' or 'sell'
    trade_id    TEXT,
    PRIMARY KEY (symbol, timestamp, venue, trade_id)
);

SELECT create_hypertable(
    'trades', 'timestamp',
    if_not_exists => TRUE,
    migrate_data  => TRUE
);

CREATE INDEX IF NOT EXISTS trades_symbol_idx
    ON trades (symbol, timestamp DESC);


-- ---------------------------------------------------------------------------
-- Corporate actions
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS corporate_actions (
    symbol          TEXT        NOT NULL,
    action_date     DATE        NOT NULL,
    action_type     TEXT        NOT NULL,  -- 'split', 'dividend', 'spinoff'
    ratio           DOUBLE PRECISION,      -- split ratio (e.g. 4.0 for 4:1 split)
    amount          DOUBLE PRECISION,      -- dividend amount
    notes           TEXT,
    PRIMARY KEY (symbol, action_date, action_type)
);

CREATE INDEX IF NOT EXISTS corporate_actions_symbol_idx
    ON corporate_actions (symbol, action_date DESC);


-- ---------------------------------------------------------------------------
-- Point-in-time index membership
-- ---------------------------------------------------------------------------
-- Prevents survivorship bias.
-- A symbol is in the index from added_date to removed_date (exclusive).
-- removed_date is NULL if the symbol is still in the index.

CREATE TABLE IF NOT EXISTS index_membership (
    index_name      TEXT    NOT NULL,  -- 'SP500', 'FTSE100', etc.
    symbol          TEXT    NOT NULL,
    added_date      DATE    NOT NULL,
    removed_date    DATE,              -- NULL = still in index
    notes           TEXT,
    PRIMARY KEY (index_name, symbol, added_date)
);

CREATE INDEX IF NOT EXISTS index_membership_lookup_idx
    ON index_membership (index_name, added_date, removed_date);

-- Example query: get S&P 500 members on 2020-01-02
-- SELECT symbol
-- FROM index_membership
-- WHERE index_name = 'SP500'
--   AND added_date  <= '2020-01-02'
--   AND (removed_date IS NULL OR removed_date > '2020-01-02')
-- ORDER BY symbol;


-- ---------------------------------------------------------------------------
-- Order / execution events
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS order_events (
    event_id        TEXT        NOT NULL,
    run_id          TEXT        NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    event_type      TEXT        NOT NULL,  -- 'submitted', 'filled', 'cancelled', 'rejected'
    order_id        TEXT        NOT NULL,
    symbol          TEXT        NOT NULL,
    side            TEXT        NOT NULL,  -- 'buy' or 'sell'
    quantity        DOUBLE PRECISION NOT NULL,
    price           DOUBLE PRECISION,
    fee             DOUBLE PRECISION,
    status          TEXT,
    message         TEXT,
    PRIMARY KEY (event_id)
);

SELECT create_hypertable(
    'order_events', 'timestamp',
    if_not_exists => TRUE,
    migrate_data  => TRUE
);

CREATE INDEX IF NOT EXISTS order_events_run_idx
    ON order_events (run_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS order_events_order_idx
    ON order_events (order_id, timestamp DESC);


-- ---------------------------------------------------------------------------
-- Portfolio ledger snapshots
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    snapshot_id     TEXT        NOT NULL,
    run_id          TEXT        NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL,
    cash            DOUBLE PRECISION NOT NULL,
    total_value     DOUBLE PRECISION NOT NULL,
    positions       JSONB,      -- {symbol: {qty, avg_cost}}
    PRIMARY KEY (snapshot_id)
);

SELECT create_hypertable(
    'portfolio_snapshots', 'timestamp',
    if_not_exists => TRUE,
    migrate_data  => TRUE
);

CREATE INDEX IF NOT EXISTS portfolio_snapshots_run_idx
    ON portfolio_snapshots (run_id, timestamp DESC);


-- ---------------------------------------------------------------------------
-- Example queries
-- ---------------------------------------------------------------------------

-- 1. Get daily bars for AAPL in 2023
-- SELECT timestamp, open, high, low, close, volume
-- FROM bars
-- WHERE symbol = 'AAPL'
--   AND timeframe = '1d'
--   AND timestamp >= '2023-01-01'
--   AND timestamp <  '2024-01-01'
-- ORDER BY timestamp;

-- 2. Get S&P 500 members on 2020-01-02 (PIT universe)
-- SELECT symbol
-- FROM index_membership
-- WHERE index_name = 'SP500'
--   AND added_date  <= '2020-01-02'
--   AND (removed_date IS NULL OR removed_date > '2020-01-02')
-- ORDER BY symbol;

-- 3. Get all fills for a run
-- SELECT timestamp, symbol, side, quantity, price, fee
-- FROM order_events
-- WHERE run_id = 'my-run-001'
--   AND event_type = 'filled'
-- ORDER BY timestamp;

-- 4. Get equity curve for a run
-- SELECT timestamp, total_value
-- FROM portfolio_snapshots
-- WHERE run_id = 'my-run-001'
-- ORDER BY timestamp;

-- 5. Backtest window: AAPL bars from 2020-01-01 to 2023-12-31
-- SELECT timestamp, close
-- FROM bars
-- WHERE symbol = 'AAPL'
--   AND timeframe = '1d'
--   AND timestamp BETWEEN '2020-01-01' AND '2023-12-31'
-- ORDER BY timestamp;
