"""One install built into "plant shop" and one mutable package copy for these tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from unit_tests.standalone_agent.graph_runs_install._support import (
    ROOT,
    copy_package,
    output_of,
    run_build,
)


@pytest.fixture(scope="session")
def shop(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the real source tree once into an unrelated project with a space in its path."""
    target = tmp_path_factory.mktemp("dk900g") / "plant shop"
    built = run_build(ROOT, target)
    assert built.returncode == 0, output_of(built)[-3000:]
    return target


@pytest.fixture(scope="module")
def package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A private package copy; a test that changes it restores it with `restored`."""
    return copy_package(tmp_path_factory.mktemp("dk900g-package") / "package")
