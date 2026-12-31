"""One run per test, waiting at the business-analyst gate with its 25 drafted records."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run.edit import _support as edits


@pytest.fixture
def waiting(install, tmp_path, monkeypatch):
    return edits.at_ba_gate(install, Path(tmp_path), monkeypatch)
