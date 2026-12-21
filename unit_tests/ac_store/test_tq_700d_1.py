"""TQ-700d-1: the shared test-run step runs tests under the workspace's own interpreter.

Every test starts the DEPLOYED step (shared reference layout) as a subprocess, launched by an
interpreter other than the workspace's, on a workspace written under ``tmp_path``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d1_support as D  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_fixture_test_runs_under_the_workspace_venv_interpreter(shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: criterion
    """The fixture test itself reports the workspace .venv interpreter, not the launcher."""
    root = D.make_workspace(tmp_path / "ws")
    venv_python = D.make_venv(root)
    launcher = D.other_launcher()
    proc = D.run(shared_reference_layout, D.step_args(root), launcher=launcher)
    answer = S.one_object(proc)
    assert answer["outcome"] == "passed", (answer, proc.stderr)
    assert D.reported(root) == str(venv_python), (D.reported(root), launcher)
    assert D.reported(root) != launcher


@pytest.mark.shared_layout_reader
def test_answer_names_the_venv_interpreter_its_version_and_source_venv(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: criterion
    """Path, version and source in the answer all describe the interpreter that ran the tests."""
    root = D.make_workspace(tmp_path / "ws")
    venv_python = D.make_venv(root)
    answer = S.one_object(D.run(shared_reference_layout, D.step_args(root),
                                launcher=D.other_launcher()))
    assert answer["interpreter"]["path"] == str(venv_python), answer["interpreter"]
    assert Path(answer["interpreter"]["path"]).is_absolute()
    assert answer["interpreter"]["version"] == D.version_of(str(venv_python))
    assert answer["interpreter_source"] == "venv"
    assert answer["interpreter"]["path"] == D.reported(root)  # the answer matches what truly ran


@pytest.mark.shared_layout_reader
def test_configured_test_interpreter_command_wins_over_a_present_venv(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: boundary
    """A configured command beats a .venv; a control workspace without config uses the .venv."""
    root = D.make_workspace(tmp_path / "ws")
    D.make_venv(root)
    marker = tmp_path / "configured_ran.txt"
    wrapper = D.write_script(tmp_path / "tools" / "confpy",
                             f'echo ran >> "{marker}"\nexec "{sys.executable}" "$@"\n')
    D.configure_interpreter(root, str(wrapper))
    answer = S.one_object(D.run(shared_reference_layout, D.step_args(root)))
    assert answer["outcome"] == "passed", answer
    assert answer["interpreter_source"] == "configured", answer["interpreter_source"]
    assert marker.is_file(), "the tests did not run under the configured command"
    assert D.reported(root) == sys.executable  # not the .venv that is also present

    control = D.make_workspace(tmp_path / "control")
    control_python = D.make_venv(control)
    control_answer = S.one_object(D.run(shared_reference_layout, D.step_args(control)))
    assert control_answer["interpreter_source"] == "venv"
    assert D.reported(control) == str(control_python)


@pytest.mark.shared_layout_reader
def test_uv_managed_workspace_gives_source_uv_and_none_gives_current(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: boundary
    """uv.lock plus uv on the PATH gives uv; a workspace with none of the three gives current."""
    uv_root = D.make_workspace(tmp_path / "uvws")
    (uv_root / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    uv_marker = tmp_path / "uv_called.txt"
    bin_dir = tmp_path / "bin"
    D.fake_uv(bin_dir, uv_marker)
    uv_answer = S.one_object(D.run(shared_reference_layout, D.step_args(uv_root),
                                   path_dirs=[bin_dir]))
    assert uv_answer["outcome"] == "passed", uv_answer
    assert uv_answer["interpreter_source"] == "uv", uv_answer["interpreter_source"]
    assert "run --project" in uv_marker.read_text(encoding="utf-8")
    assert uv_answer["warnings"] == []

    bare = D.make_workspace(tmp_path / "bare")
    bare_answer = S.one_object(D.run(shared_reference_layout, D.step_args(bare),
                                     path_dirs=[bin_dir]))
    assert bare_answer["interpreter_source"] == "current", bare_answer["interpreter_source"]
    assert bare_answer["interpreter"]["path"] == sys.executable
    assert D.reported(bare) == sys.executable


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_3_tests_run_under_python3_not_the_workspace_interpreter(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: discrimination
    """Wrong versions caught: revert the fix; drop the venv condition; tests run under the
    python3 that sits first on the PATH (what finalize-feature.js did)."""
    root = D.make_workspace(tmp_path / "ws")
    venv_python = D.make_venv(root)
    marker = tmp_path / "path_python3_used.txt"
    shadow = tmp_path / "shadow"
    for name in ("python3", "python"):
        D.write_script(shadow / name, f'echo {name} >> "{marker}"\nexec "{sys.executable}" "$@"\n')
    proc = D.run(shared_reference_layout, D.step_args(root), launcher=D.other_launcher(),
                 path_dirs=[shadow])
    answer = S.one_object(proc)
    assert answer["outcome"] == "passed", (answer, proc.stderr)
    assert not marker.exists(), "tests ran under python3 taken from the PATH"
    assert D.reported(root) == str(venv_python)
    assert answer["interpreter_source"] == "venv"
