"""
MODULE: tests.kernel.integration.run_list._last_change
GOAL: A settable clock, a recorder of every run.json write and the reader of last_status_change
    for the tests of BO-4600g-2.
BUSINESS CONTEXT: A person must see who or what changed a run last, when and why. The tests need
    distinct instants for every change and must see each write, not only the final file.
ARCHITECTURE: The clock replaces the `datetime` that kernel.contracts.base.utc_now asks, so every
    default clock of the kernel reads it. The recorder wraps the one atomic writer of the file
    run store and keeps each run.json as written.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

from kernel.persistence import run_store
from tests.kernel.integration.run_list._runs import instant

KEYS = {"by", "channel", "at", "why"}


def moment(hour: int, minute: int, second: int = 0) -> datetime:
    """Return an instant of 2026-12-22 in UTC."""
    return datetime(2026, 12, 22, hour, minute, second, tzinfo=UTC)


class Clock:
    """The time the kernel reads; a test sets `now`."""

    def __init__(self, now: datetime) -> None:
        """Start at `now`."""
        self.now = now


@contextmanager
def clock_at(now: datetime) -> Iterator[Clock]:
    """Make utc_now return the clock's time until the block ends."""
    clock = Clock(now)

    class _Frozen(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return clock.now

    with mock.patch("kernel.contracts.base.datetime", _Frozen):
        yield clock


@contextmanager
def run_json_writes() -> Iterator[list[dict[str, Any]]]:
    """Collect every run.json the file store replaces, in the order written."""
    writes: list[dict[str, Any]] = []
    original = run_store.atomic_write_bytes

    def recording(path: Path, data: bytes) -> None:
        original(path, data)
        if path.name == "run.json":
            writes.append(json.loads(data))

    with mock.patch.object(run_store, "atomic_write_bytes", recording):
        yield writes


def change(value: Any) -> tuple[Any, Any, datetime, str]:
    """Return (by, channel, at, why) of a last_status_change, which must have just those keys."""
    assert isinstance(value, dict), f"no last change was recorded: {value!r}"
    assert set(value) == KEYS, f"wrong fields: {sorted(value)}"
    return value["by"], value["channel"], instant(value["at"]), value["why"]


def stored(run_root: Path, run_id: str) -> dict[str, Any]:
    """Return run.json as it is on disk."""
    path = run_root / "runs" / run_id / "run.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Support for the red-first tests. (#BO-4600g-2)
# ====================================================================
