"""The fixtures of the answered planning-run tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run.answer import _support as ans


@pytest.fixture
def waiting(install, tmp_path, monkeypatch):
    """Return a function that brings a fresh planning run to the gate of one stage."""
    def at(stage: str) -> ans.Waiting:
        return ans.waiting_at(install, Path(tmp_path), monkeypatch, stage)

    return at
