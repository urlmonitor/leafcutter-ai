"""Red-first test of DK-900e-2: the standalone phase names a missing run list source file."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_phases as bp  # noqa: E402
import build_phases_deploy_failures as deploy_failures  # noqa: E402
from build_phases_standalone_agent import (  # noqa: E402
    _runtime_files,
    build_standalone_agent_runtime,
)
from unit_tests._standalone_package_sources import copy_runtime_sources  # noqa: E402


@pytest.mark.parametrize("carried", [
    "kernel/graphs/run_control.py",
    "kernel/graphs/run_states.json",
    "kernel/persistence/run_store.py",
    "kernel/observability/tracer.py",
])
def test_build_fails_by_name_when_a_carried_run_list_file_is_missing(
    carried, tmp_path, monkeypatch,
):
    # covers: DK-900e-2
    # angle: criterion
    """A carried file missing from the package source is a deploy failure naming it."""
    assert carried in _runtime_files(ROOT), f"the standalone phase does not carry {carried}"
    package = tmp_path / "package"
    copy_runtime_sources(ROOT, package)
    (package / carried).unlink()
    monkeypatch.setattr(bp, "PACKAGE_ROOT", package)
    monkeypatch.setattr(deploy_failures, "_deploy_failures", [])

    build_standalone_agent_runtime(tmp_path / "out", {}, False, True)

    failures = deploy_failures.get_deploy_failures()
    assert [f.entry for f in failures] == [carried]
