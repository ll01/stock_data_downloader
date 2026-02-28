"""
JSONL event journal.

Writes one JSON object per line.
Supports deterministic replay by reading events back in order.

File layout
-----------
{path}/
  {run_id}.jsonl

Each line is a JSON object with fields:
  kind, timestamp, payload

Example
-------
>>> journal = JsonlJournal("./data/journal")
>>> journal.write(event)
>>> for event in journal.replay():
...     print(event)
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from trading_platform.core.interfaces import (
    Event,
    EventJournal,
    EventKind,
    FillEvent,
    MarketEvent,
    OrderEvent,
)

logger = logging.getLogger(__name__)


def _serialize_event(event: Event) -> str:
    """Serialize an event to a JSON string."""
    payload = event.payload

    # Serialize known event types
    if isinstance(event, MarketEvent):
        payload = [
            {
                "symbol": b.symbol,
                "timestamp": b.timestamp.isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "timeframe": b.timeframe,
                "venue": b.venue,
            }
            for b in event.bars
        ]
    elif isinstance(event, FillEvent) and event.fill:
        f = event.fill
        payload = {
            "order_id": f.order_id,
            "symbol": f.symbol,
            "side": f.side.value,
            "quantity": f.quantity,
            "price": f.price,
            "fee": f.fee,
            "timestamp": f.timestamp.isoformat(),
            "venue": f.venue,
            "is_partial": f.is_partial,
        }
    elif isinstance(event, OrderEvent):
        payload = {}
        if event.order:
            o = event.order
            payload["order"] = {
                "symbol": o.symbol,
                "side": o.side.value,
                "quantity": o.quantity,
                "order_type": o.order_type.value,
                "client_order_id": o.client_order_id,
            }
        if event.result:
            r = event.result
            payload["result"] = {
                "order_id": r.order_id,
                "status": r.status.value,
                "message": r.message,
            }

    record = {
        "kind": event.kind.value,
        "timestamp": event.timestamp.isoformat(),
        "payload": payload,
    }
    return json.dumps(record, default=str)


def _deserialize_event(line: str) -> Optional[Event]:
    """Deserialize a JSON line to an Event."""
    try:
        record = json.loads(line)
        kind = EventKind(record["kind"])
        ts = datetime.fromisoformat(record["timestamp"])
        return Event(kind=kind, timestamp=ts, payload=record.get("payload"))
    except Exception as exc:
        logger.warning("Failed to deserialize event: %s — %s", line[:80], exc)
        return None


class JsonlJournal(EventJournal):
    """JSONL-backed event journal.

    Example
    -------
    >>> journal = JsonlJournal("./data/journal", run_id="run-001")
    >>> journal.write(event)
    >>> for e in journal.replay():
    ...     print(e.kind, e.timestamp)
    """

    def __init__(self, path: str = "./data/journal", run_id: str = "default") -> None:
        self._dir = Path(path)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._run_id = run_id
        self._file_path = self._dir / f"{run_id}.jsonl"
        self._fh = open(self._file_path, "a", encoding="utf-8")

    def write(self, event: Event) -> None:
        line = _serialize_event(event)
        self._fh.write(line + "\n")

    def replay(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> Iterator[Event]:
        if not self._file_path.exists():
            return
        with open(self._file_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                event = _deserialize_event(line)
                if event is None:
                    continue
                if start and event.timestamp < start:
                    continue
                if end and event.timestamp > end:
                    continue
                yield event

    def flush(self) -> None:
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __del__(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


class NullJournal(EventJournal):
    """No-op journal.  Use when journaling is disabled."""

    def write(self, event: Event) -> None:
        pass

    def replay(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> Iterator[Event]:
        return iter([])

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


def build_journal(cfg: object, run_id: str = "default") -> EventJournal:
    """Build an EventJournal from config."""
    from trading_platform.core.config import JournalConfig

    if isinstance(cfg, JournalConfig):
        if not cfg.enabled:
            return NullJournal()
        return JsonlJournal(path=cfg.path, run_id=run_id)

    return NullJournal()
