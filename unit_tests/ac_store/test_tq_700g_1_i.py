"""TQ-700g-1-i: output printed by tests or by the step's diagnostics never corrupts the answer.

Drives the DEPLOYED step (shared reference layout) as a subprocess on a fixture whose failing test
prints '{"outcome": "passed"' and a lone '}' line and whose collection emits a deprecation warning.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402


def _noisy_run(layout: Path, tmp_path: Path):
    root = S.make_project(tmp_path / "noisy", {"test_noisy.py": S.NOISY})
    return S.run_step(layout, S.path_request(root, "tests/test_noisy.py"))


def _outside_object(stdout: str) -> str:
    """Return whatever stdout holds around its one leading JSON object."""
    text = stdout.strip()
    _, end = json.JSONDecoder().raw_decode(text)
    return text[end:].strip()


@pytest.mark.shared_layout_reader
def test_stdout_still_parses_as_one_object_with_outcome_failed_despite_noisy_tests(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-i
    # angle: discrimination
    """Caught: test output forwarded to the step's stdout; the object not the only thing there."""
    proc = _noisy_run(shared_reference_layout, tmp_path)
    answer = S.one_object(proc)
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"]


@pytest.mark.shared_layout_reader
def test_printed_text_and_warning_do_not_appear_outside_the_object_on_stdout(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-i
    # angle: boundary
    """With the object removed, stdout holds neither the printed text nor either warning."""
    proc = _noisy_run(shared_reference_layout, tmp_path)
    S.one_object(proc)
    leftover = _outside_object(proc.stdout)
    assert leftover == "", leftover
    assert not proc.stdout.lstrip().startswith('{"outcome": "passed"\n')
    for marker in ("COLLECTION-DEPRECATION-MARKER", "RUNTIME-DEPRECATION-MARKER"):
        assert marker not in leftover


@pytest.mark.shared_layout_reader
def test_step_diagnostic_lines_appear_only_on_the_error_stream(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-i
    # angle: boundary
    """A request the step must refuse logs its cause on stderr and on no line of stdout."""
    proc = S.run_step(shared_reference_layout, ["--frobnicate"])
    answer = S.one_object(proc)
    assert "frobnicate" in proc.stderr, proc.stderr
    assert _outside_object(proc.stdout) == ""
    stderr_lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
    assert stderr_lines
    # no diagnostic line leaks into stdout outside the object
    for line in stderr_lines:
        assert line.strip() not in _outside_object(proc.stdout)
    assert answer["outcome"] == "error"


@pytest.mark.shared_layout_reader
def test_noisy_fixture_run_through_the_step_cli_keeps_stdout_clean(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-i
    # angle: reachability
    """Deployed copy, real subprocess: stdout is one object, outcome failed, status failed."""
    proc = _noisy_run(shared_reference_layout, tmp_path)
    answer = S.one_object(proc)
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"]
    assert _outside_object(proc.stdout) == ""
