"""TQ-700d-1-i: a uv-managed workspace without uv on the PATH says it fell back."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d1_support as D  # noqa: E402
import _tq700g1_support as S  # noqa: E402


def _uv_workspace_without_uv(tmp_path: Path) -> tuple[Path, Path]:
    """A uv-managed workspace (uv.lock, no .venv, no config) and a PATH directory that is empty."""
    root = D.make_workspace(tmp_path / "uvws")
    (root / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    empty = tmp_path / "emptybin"
    empty.mkdir()
    return root, empty


def _run_without_uv(layout: Path, root: Path, empty: Path):
    return D.run(layout, D.step_args(root), path_dirs=[empty], only_path_dirs=True)


@pytest.mark.shared_layout_reader
def test_uv_managed_workspace_without_uv_falls_back_to_current_and_says_so(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-i
    # angle: failure
    """The fallback is the launching interpreter, named as current; the tests did run."""
    root, empty = _uv_workspace_without_uv(tmp_path)
    proc = _run_without_uv(shared_reference_layout, root, empty)
    answer = S.one_object(proc)
    assert answer["outcome"] == "passed", (answer, proc.stderr)
    assert answer["interpreter_source"] == "current", answer["interpreter_source"]
    assert answer["interpreter"]["path"] == sys.executable
    assert D.reported(root) == sys.executable


@pytest.mark.shared_layout_reader
def test_fallback_adds_one_warning_naming_uv_managed_and_uv_not_found(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-i
    # angle: failure
    """Exactly one warning; a control (uv present) carries none, so the warning is the fallback's."""
    root, empty = _uv_workspace_without_uv(tmp_path)
    answer = S.one_object(_run_without_uv(shared_reference_layout, root, empty))
    assert len(answer["warnings"]) == 1, answer["warnings"]
    text = str(answer["warnings"][0]).lower()
    assert "uv-managed" in text, text
    assert "not found" in text, text

    control = D.make_workspace(tmp_path / "control")
    (control / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    D.fake_uv(bin_dir, tmp_path / "uv_called.txt")
    control_answer = S.one_object(D.run(shared_reference_layout, D.step_args(control),
                                        path_dirs=[bin_dir]))
    assert control_answer["warnings"] == []
    assert control_answer["interpreter_source"] == "uv"


@pytest.mark.shared_layout_reader
def test_fallback_run_is_not_reported_as_workspace_sourced(shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-i
    # angle: boundary
    """interpreter_source is never venv, configured or uv in the fallback answer."""
    root, empty = _uv_workspace_without_uv(tmp_path)
    answer = S.one_object(_run_without_uv(shared_reference_layout, root, empty))
    assert answer["interpreter_source"] not in {"venv", "configured", "uv"}
    assert answer["interpreter_source"] == "current"
    assert str(root) not in answer["interpreter"]["path"]


@pytest.mark.shared_layout_reader
def test_step_cli_warns_when_uv_is_missing_for_a_uv_workspace(shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-i
    # angle: reachability
    """Run the deployed step as a command: the warning is in the printed answer, not only stderr."""
    root, empty = _uv_workspace_without_uv(tmp_path)
    proc = _run_without_uv(shared_reference_layout, root, empty)
    answer = S.one_object(proc)
    assert proc.returncode == S.EXIT_STATUS["passed"], proc.stderr
    assert any("uv-managed" in str(w).lower() and "not found" in str(w).lower()
               for w in answer["warnings"]), answer["warnings"]
