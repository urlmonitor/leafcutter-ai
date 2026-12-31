"""
MODULE: test_dk_900g_1_ii_pins
GOAL: DK-900g-1-ii: a run engine or saved-state store pin that differs from the developer
    pin, or is missing, fails the build by name.
BUSINESS CONTEXT: An install is only proven against the versions the tests ran on.
ARCHITECTURE: One requirements file of the package copy is rewritten per case and build.py
    runs as a subprocess, so no name inside the phase is assumed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from unit_tests.standalone_agent.graph_runs_install._support import (
    GRAPH_REQUIREMENTS,
    assert_refused,
    normalised,
    output_of,
    restored,
    run_build,
)

_STORE = "langgraph-checkpoint-sqlite"
_ENGINE = "langgraph"
_DEVELOPER = "requirements-dev.txt"
# One build per distinct change; two tests read the same refusal.
_REFUSALS: dict[tuple[str, str, str, str], str] = {}


def _repin(path: Path, name: str, replacement: str) -> None:
    """Replace the pin line of name (or add one) with replacement; empty removes it."""
    text = path.read_text("utf-8")
    kept = re.sub(rf"^{re.escape(name)}==.*\n?", "", text, flags=re.M)
    path.write_text(f"{kept.rstrip()}\n{replacement}\n", encoding="utf-8")


def _refusal(
    package: Path, target: Path, file: str, name: str, replacement: str,
    shipped_store: str = f"{_STORE}==3.1.1",
) -> str:
    """Build with both shipped pins right, then one line changed; return the output."""
    case = (file, name, replacement, shipped_store)
    if case not in _REFUSALS:
        shipped, changed = package / GRAPH_REQUIREMENTS, package / file
        with restored(shipped, changed):
            _repin(shipped, _STORE, shipped_store)
            _repin(changed, name, replacement)
            _REFUSALS[case] = assert_refused(run_build(package, target))
    return _REFUSALS[case]


def _line_with(text: str, *words: str) -> None:
    """Assert one output line names all the words (package spellings folded)."""
    wanted = [normalised(word) for word in words]
    assert any(all(word in normalised(line) for word in wanted) for line in text.splitlines()), (
        f"no line names {words}: {text[-1500:]}")


def test_drifted_saved_state_pin_fails_the_build_before_success(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-ii
    # angle: reachability
    _refusal(package, tmp_path / "out", GRAPH_REQUIREMENTS, _STORE, f"{_STORE}==3.0.0")


def test_failure_names_the_package_shipped_version_and_developer_version(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-ii
    # angle: criterion
    text = _refusal(package, tmp_path / "out", GRAPH_REQUIREMENTS, _STORE, f"{_STORE}==3.0.0")
    _line_with(text, _STORE, "3.0.0", "3.1.1")


def test_run_engine_pin_drift_fails_the_same_way(package: Path, tmp_path: Path) -> None:
    # covers: DK-900g-1-ii
    # angle: criterion
    text = _refusal(package, tmp_path / "out", GRAPH_REQUIREMENTS, _ENGINE, f"{_ENGINE}==1.2.11")
    _line_with(text, _ENGINE, "1.2.11", "1.2.12")


def test_omitted_saved_state_pin_fails_naming_the_missing_package(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-ii
    # angle: criterion
    text = _refusal(package, tmp_path / "out", GRAPH_REQUIREMENTS, _STORE, "")
    _line_with(text, _STORE)


@pytest.mark.parametrize("name", [_ENGINE, _STORE])
def test_developer_requirements_without_a_graph_pin_fail_the_build(
    name: str, package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-ii
    # angle: failure
    text = _refusal(package, tmp_path / "out", _DEVELOPER, name, "")
    _line_with(text, name, _DEVELOPER)


def test_drift_is_found_when_the_package_name_is_spelled_differently(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-ii
    # angle: discrimination
    spelled = "LangGraph_Checkpoint.SQLite"
    text = _refusal(package, tmp_path / "out", GRAPH_REQUIREMENTS, _STORE, "",
                    shipped_store=f"{spelled}==3.0.0")
    _line_with(text, _STORE, "3.0.0", "3.1.1")


def test_equal_pins_in_another_spelling_still_build(package: Path, tmp_path: Path) -> None:
    # covers: DK-900g-1-ii
    # angle: boundary
    shipped = package / GRAPH_REQUIREMENTS
    with restored(shipped):
        _repin(shipped, _STORE, "LangGraph_Checkpoint.SQLite==3.1.1")
        built = run_build(package, tmp_path / "out")
    assert built.returncode == 0, output_of(built)[-3000:]
