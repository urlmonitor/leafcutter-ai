"""
MODULE: tests.kernel.integration.run_wait._clock
GOAL: Count the looks of a wait and change the run between them, without waiting real time.
BUSINESS CONTEXT: DK-900e-3. A wait that settles over many one-second looks must be provable in
    no time, and "it looked N times before it spoke" must be countable.
ARCHITECTURE: Not a test module. The seam is the name `time` in kernel.graphs.following.wait:
    the wait sleeps between two looks through `time.sleep`, so the n-th sleep lies after look n.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from kernel.graphs.following import wait as wait_module

#: A wait that sleeps more often than this never ends on its own.
_LIMIT = 60


class Clock:
    """A sleep that returns at once, records its calls and runs what the test planned."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sleeps: list[float] = []
        self.plan: dict[int, Callable[[], object]] = {}
        monkeypatch.setattr(wait_module, "time", SimpleNamespace(sleep=self._sleep))

    def _sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        assert len(self.sleeps) < _LIMIT, "the wait never ended"
        action = self.plan.get(len(self.sleeps))
        if action is not None:
            action()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Counted looks for the settling tests. (#DK-900e-3)
# ====================================================================
