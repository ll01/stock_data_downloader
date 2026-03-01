"""
CLI entry point for the trading platform.

Commands
--------
  ingest    Download and store market data.
  backtest  Run a historical backtest.
  sim       Run a paper-trading simulation.
  live      Run live trading.
  replay    Replay a previous run from the event journal.

Usage
-----
  python -m trading_platform.cli.main ingest --config config/backtest.yml --symbols AAPL MSFT
  python -m trading_platform.cli.main backtest --config config/backtest.yml
  python -m trading_platform.cli.main sim --config config/sim.yml
  python -m trading_platform.cli.main live --config config/live.yml
  python -m trading_platform.cli.main replay --journal ./data/journal/run-001.jsonl
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------


def cmd_ingest(args: argparse.Namespace) -> int:
    """Download and store market data."""
    from trading_platform.core.config import PlatformConfig
    from trading_platform.data.ingestors import YahooFinanceIngestor, AlphaVantageIngestor
    from trading_platform.data.store_factory import build_store

    cfg = PlatformConfig.from_yaml(args.config)
    store = build_store(cfg.store)

    symbols = args.symbols or []
    if not symbols:
        # Use universe symbols
        from trading_platform.data.universe import build_universe_provider
        from trading_platform.core.config import StaticUniverseConfig, IndexUniverseConfig

        universe = build_universe_provider(cfg.universe)
        if isinstance(cfg.universe, StaticUniverseConfig):
            symbols = cfg.universe.symbols
        elif isinstance(cfg.universe, IndexUniverseConfig) and cfg.backtest:
            from datetime import date
            as_of = date.fromisoformat(cfg.backtest.start)
            symbols = universe.get_universe(cfg.universe.index_name, as_of)

    if not symbols:
        logger.error("No symbols to ingest. Use --symbols or set universe in config.")
        return 1

    timeframe = args.timeframe or (cfg.backtest.timeframe if cfg.backtest else "1d")
    start_str = args.start or (cfg.backtest.start if cfg.backtest else "2020-01-01")
    end_str = args.end or (cfg.backtest.end if cfg.backtest else datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    start = datetime.fromisoformat(start_str).replace(tzinfo=timezone.utc)
    end = datetime.fromisoformat(end_str).replace(tzinfo=timezone.utc)

    provider = args.provider or "yahoo"
    if provider == "yahoo":
        ingestor = YahooFinanceIngestor(store)
    elif provider == "alphavantage":
        api_key = args.api_key or ""
        ingestor = AlphaVantageIngestor(store, api_key=api_key)
    else:
        logger.error("Unknown provider: %s", provider)
        return 1

    logger.info("Ingesting %d symbols from %s to %s (%s)", len(symbols), start_str, end_str, provider)
    n = ingestor.ingest(symbols, timeframe, start, end)
    logger.info("Ingested %d bars total", n)
    return 0


# ---------------------------------------------------------------------------
# backtest
# ---------------------------------------------------------------------------


def cmd_backtest(args: argparse.Namespace) -> int:
    """Run a historical backtest."""
    from trading_platform.core.config import PlatformConfig
    from trading_platform.execution.engine_factory import build_engine, load_strategy

    cfg = PlatformConfig.from_yaml(args.config)
    if cfg.mode.value != "backtest":
        logger.warning("Config mode is '%s', overriding to 'backtest'", cfg.mode.value)
        cfg = cfg.model_copy(update={"mode": "backtest"})

    strategy = load_strategy(cfg.strategy, cfg.strategy_params)
    engine = build_engine(cfg, strategy)

    logger.info("Starting backtest...")
    result = engine.run()

    _print_result(result)
    return 0


# ---------------------------------------------------------------------------
# sim
# ---------------------------------------------------------------------------


def cmd_sim(args: argparse.Namespace) -> int:
    """Run a paper-trading simulation."""
    from trading_platform.core.config import PlatformConfig
    from trading_platform.execution.engine_factory import build_engine, load_strategy

    cfg = PlatformConfig.from_yaml(args.config)
    if cfg.mode.value != "sim":
        logger.warning("Config mode is '%s', overriding to 'sim'", cfg.mode.value)
        cfg = cfg.model_copy(update={"mode": "sim"})

    strategy = load_strategy(cfg.strategy, cfg.strategy_params)
    engine = build_engine(cfg, strategy)

    logger.info("Starting sim...")
    result = engine.run()

    _print_result(result)
    return 0


# ---------------------------------------------------------------------------
# live
# ---------------------------------------------------------------------------


def cmd_live(args: argparse.Namespace) -> int:
    """Run live trading."""
    from trading_platform.core.config import PlatformConfig
    from trading_platform.execution.engine_factory import build_engine, load_strategy

    cfg = PlatformConfig.from_yaml(args.config)
    if cfg.mode.value != "live":
        logger.warning("Config mode is '%s', overriding to 'live'", cfg.mode.value)
        cfg = cfg.model_copy(update={"mode": "live"})

    strategy = load_strategy(cfg.strategy, cfg.strategy_params)
    engine = build_engine(cfg, strategy)

    logger.info("Starting live trading.  Press Ctrl+C to stop.")
    try:
        result = engine.run()
    except KeyboardInterrupt:
        logger.info("Stopping live trading...")
        engine.stop()
        result = None

    if result:
        _print_result(result)
    return 0


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------


def cmd_replay(args: argparse.Namespace) -> int:
    """Replay a previous run from the event journal."""
    from trading_platform.journal.jsonl_journal import JsonlJournal

    journal_path = Path(args.journal)
    if not journal_path.exists():
        logger.error("Journal file not found: %s", journal_path)
        return 1

    run_id = journal_path.stem
    journal_dir = str(journal_path.parent)
    journal = JsonlJournal(path=journal_dir, run_id=run_id)

    start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc) if args.start else None
    end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc) if args.end else None

    count = 0
    for event in journal.replay(start=start, end=end):
        logger.info("[%s] %s: %s", event.timestamp.isoformat(), event.kind.value, str(event.payload)[:80])
        count += 1

    logger.info("Replayed %d events", count)
    return 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _print_result(result) -> None:
    print("\n" + "=" * 50)
    print(f"  Mode:          {result.mode}")
    print(f"  Start:         {result.start}")
    print(f"  End:           {result.end}")
    print(f"  Total return:  {result.total_return * 100:.2f}%")
    if result.sharpe_ratio is not None:
        print(f"  Sharpe ratio:  {result.sharpe_ratio:.2f}")
    print(f"  Max drawdown:  {result.max_drawdown * 100:.2f}%")
    print(f"  Num trades:    {result.num_trades}")
    print("=" * 50 + "\n")


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trading-platform",
        description="Unified trading research and execution platform.",
    )
    sub = parser.add_subparsers(dest="command")

    # ingest
    p_ingest = sub.add_parser("ingest", help="Download and store market data.")
    p_ingest.add_argument("--config", required=True, help="Path to config YAML.")
    p_ingest.add_argument("--symbols", nargs="+", help="Symbols to ingest.")
    p_ingest.add_argument("--timeframe", help="Bar timeframe (e.g. 1d, 1h).")
    p_ingest.add_argument("--start", help="Start date (YYYY-MM-DD).")
    p_ingest.add_argument("--end", help="End date (YYYY-MM-DD).")
    p_ingest.add_argument("--provider", default="yahoo", help="Data provider (yahoo, alphavantage).")
    p_ingest.add_argument("--api-key", help="API key for the data provider.")

    # backtest
    p_bt = sub.add_parser("backtest", help="Run a historical backtest.")
    p_bt.add_argument("--config", required=True, help="Path to config YAML.")

    # sim
    p_sim = sub.add_parser("sim", help="Run a paper-trading simulation.")
    p_sim.add_argument("--config", required=True, help="Path to config YAML.")

    # live
    p_live = sub.add_parser("live", help="Run live trading.")
    p_live.add_argument("--config", required=True, help="Path to config YAML.")

    # replay
    p_replay = sub.add_parser("replay", help="Replay a previous run from the event journal.")
    p_replay.add_argument("--journal", required=True, help="Path to journal JSONL file.")
    p_replay.add_argument("--start", help="Start timestamp (ISO format).")
    p_replay.add_argument("--end", help="End timestamp (ISO format).")

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 1

    dispatch = {
        "ingest": cmd_ingest,
        "backtest": cmd_backtest,
        "sim": cmd_sim,
        "live": cmd_live,
        "replay": cmd_replay,
    }

    fn = dispatch.get(args.command)
    if fn is None:
        logger.error("Unknown command: %s", args.command)
        return 1

    return fn(args)


if __name__ == "__main__":
    sys.exit(main())
