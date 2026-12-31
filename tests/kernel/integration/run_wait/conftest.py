"""One project per test; its waiting processes are ended afterwards."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.kernel.integration.run_wait._support import Project, project


@pytest.fixture
def plant(tmp_path: Path) -> Iterator[Project]:
    with project(tmp_path) as made:
        yield made
