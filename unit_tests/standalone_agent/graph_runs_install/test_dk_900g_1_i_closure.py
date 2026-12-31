"""
MODULE: test_dk_900g_1_i_closure
GOAL: DK-900g-1-i: the build refuses a run package that reads a module or a data file the
    graph-run phase does not carry, naming the reader and the file.
BUSINESS CONTEXT: A missing data file raises no import error and breaks only at the adopter.
ARCHITECTURE: The package copy's declaration GRAPH_RUN_FILES is narrowed by appended code,
    so the coder's layout of that list does not matter; build.py runs as a subprocess.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from unit_tests.standalone_agent.graph_runs_install._support import (
    assert_refused,
    install_python,
    output_of,
    require_phase_module,
    restored,
    run_build,
)

_DATA = "kernel/graphs/run_states.json"
_MODULE = "kernel/observability/tracer.py"
# One build per distinct narrowing; several tests read the same refusal.
_BUILT: dict[tuple[str, ...], tuple[subprocess.CompletedProcess[str], Path]] = {}


def _build_without(
    package: Path, target: Path, *withheld: str,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Build the copy with the named files taken out of the phase's declaration."""
    if withheld in _BUILT:
        return _BUILT[withheld]
    module = require_phase_module(package)
    with restored(module):
        narrowed = (f"\nassert set({withheld!r}) <= set(GRAPH_RUN_FILES)\n"
                    "GRAPH_RUN_FILES = tuple(p for p in GRAPH_RUN_FILES "
                    f"if p not in {withheld!r})\n")
        module.write_text(module.read_text("utf-8") + narrowed, encoding="utf-8")
        _BUILT[withheld] = run_build(package, target), target
    return _BUILT[withheld]


def _findings(text: str, missing: str) -> list[str]:
    """Return the guard lines that report one file as undeployed."""
    return [line for line in text.replace("\\", "/").splitlines()
            if "[CLOSURE GUARD] UNDEPLOYED DEPENDENCY" in line and f"'{missing}'" in line]


def test_build_fails_before_success_when_a_read_data_file_and_module_are_not_carried(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-i
    # angle: reachability
    built, target = _build_without(package, tmp_path / "out", _DATA, _MODULE)
    assert_refused(built)
    assert not (target / ".leafcutter" / "kernel").exists(), "the guard ran after the phases"


def test_failure_names_the_reading_run_package_and_each_missing_file_once(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-i
    # angle: criterion
    text = assert_refused(_build_without(package, tmp_path / "out", _DATA, _MODULE)[0])
    for missing in (_DATA, _MODULE):
        lines = _findings(text, missing)
        assert len(lines) == 1, f"expected one finding for {missing}: {lines}"
        reader = lines[0].split("deployed script '")[1].split("'")[0]
        assert reader.startswith("kernel/") and reader != missing
        assert "build_graph_runs_runtime" in lines[0], lines[0]


def test_data_file_is_reported_although_leaving_it_out_raises_no_import_error(
    shop: Path, package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-i
    # angle: discrimination
    incomplete = tmp_path / "incomplete"
    shutil.copytree(shop / ".leafcutter" / "kernel", incomplete / "kernel")
    (incomplete / _DATA).unlink()
    ran = install_python(incomplete, "import kernel.graphs.record_fields")
    assert ran.returncode == 0, "the premise broke: the import noticed the data file"

    text = assert_refused(_build_without(package, tmp_path / "out", _DATA)[0])
    assert len(_findings(text, _DATA)) == 1, text[-2000:]


def test_build_passes_after_the_two_files_are_added_to_the_carried_set(
    package: Path, tmp_path: Path,
) -> None:
    # covers: DK-900g-1-i
    # angle: criterion
    assert_refused(_build_without(package, tmp_path / "refused", _DATA, _MODULE)[0])
    target = tmp_path / "out"
    built = run_build(package, target)
    assert built.returncode == 0, output_of(built)[-3000:]
    for name in (_DATA, _MODULE):
        assert (target / ".leafcutter" / name).is_file()
