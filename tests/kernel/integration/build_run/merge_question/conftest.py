"""The fixtures of the merge-question tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.build_run.merge_question import _support as mq

@pytest.fixture
def started(shared_reference_layout, tmp_path, monkeypatch):
    """Return a function that starts a build run which waits for the checks of its request."""
    def make(name: str = "run", **options):
        return mq.started(Path(shared_reference_layout), tmp_path / name, monkeypatch, **options)

    return make
