"""
MODULE: test_dk_900g_1_packaging
GOAL: DK-900g-1: the run files are classified, carried by their own phase, and a build
    without one of them fails by name.
BUSINESS CONTEXT: A green build with a missing run package blocks adopters later.
ARCHITECTURE: Static reads of the boundary and build.py; subprocess builds of a package copy.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from unit_tests.standalone_agent.graph_runs_install._support import (
    ROOT,
    assert_refused,
    declared_run_files,
    require_phase_module,
    restored,
    run_build,
)

_PARTIAL = ("persistence", "interaction", "observability")


def test_run_packages_are_classified_in_the_package_boundary() -> None:
    # covers: DK-900g-1
    # angle: criterion
    boundary = json.loads((ROOT / "config" / "package_boundary.json").read_text("utf-8"))
    items = {
        name: kind
        for section in boundary["sections"].values() if section.get("live_dir") == "kernel"
        for name, kind in section["items"].items()
    }
    # persistence, interaction and observability are carried in part: file by file only.
    assert not set(_PARTIAL) & items.keys()
    unclassified = [
        name for name in declared_run_files()
        if items.get(name.removeprefix("kernel/")) != "portable"
        and items.get(name.split("/")[1]) != "portable"
    ]
    assert unclassified == [], f"not classified as portable: {unclassified}"


def test_run_packages_are_carried_by_their_own_phase_beside_the_standalone_one() -> None:
    # covers: DK-900g-1
    # angle: criterion
    module = ast.parse(require_phase_module().read_text("utf-8"))
    imported = {node.module for node in ast.walk(module) if isinstance(node, ast.ImportFrom)}
    assert "build_phases_standalone_agent" in imported, "the standalone phase is not reused"
    calls = {node.func.attr if isinstance(node.func, ast.Attribute) else
             getattr(node.func, "id", "")
             for node in ast.walk(module) if isinstance(node, ast.Call)}
    assert not {"copy", "copy2", "copyfile", "copytree", "write_bytes"} & calls

    build = ast.parse((ROOT / "scripts" / "build.py").read_text("utf-8"))
    for node in ast.walk(build):
        if not isinstance(node, ast.List):
            continue
        phases = [entry.elts[1].id for entry in node.elts
                  if isinstance(entry, ast.Tuple) and len(entry.elts) == 2
                  and isinstance(entry.elts[1], ast.Name)]
        if "build_standalone_agent_runtime" in phases:
            after = phases[phases.index("build_standalone_agent_runtime") + 1:]
            assert after[:1] == ["build_graph_runs_runtime"], phases
            return
    pytest.fail("build.py has no phase list holding the standalone agent runtime")


@pytest.mark.parametrize("withheld", [
    "kernel/persistence/checkpointer.py", "kernel/interaction/core.py",
])
def test_build_without_a_run_package_fails_naming_the_first_missing_package(
    withheld: str, package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1
    # angle: discrimination
    with restored(package / withheld):
        (package / withheld).unlink()
        text = assert_refused(run_build(package, tmp_path / "out"))
    assert withheld in text.replace("\\", "/")
