"""TQ-700d-1-ii: tests deep under a project load the project's own settings and plugins.

The step is started from the directory ``/`` with a test root ABOVE the project, so only the step's
own rootdir anchoring can reach the project's pytest.ini and the plugin module beside it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d1_support as D  # noqa: E402
import _tq700g1_support as S  # noqa: E402

PLUGIN = "import pytest\n\n\n@pytest.fixture\ndef fx_token():\n    return 'token'\n"
DEEP_TEST = "def test_q(fx_token):\n    assert fx_token == 'token'\n"
BARE_TEST = "def test_x():\n    assert True\n"


def _fx_project(base: Path) -> tuple[Path, str]:
    """``base/fx-proj`` with a plugin beside pytest.ini and a test at a/b/c; returns (project, rel)."""
    project = base / "fx-proj"
    (project / "a" / "b" / "c").mkdir(parents=True)
    (project / "pytest.ini").write_text("[pytest]\naddopts = -p fx_plugin\n", encoding="utf-8")
    (project / "fx_plugin.py").write_text(PLUGIN, encoding="utf-8")
    (project / "a" / "b" / "c" / "test_q.py").write_text(DEEP_TEST, encoding="utf-8")
    return project.resolve(), "fx-proj/a/b/c/test_q.py"


def _run(layout: Path, test_root: Path, rel: str):
    return D.run(layout, ["--test-root", str(test_root), "--paths", rel], cwd="/")


@pytest.mark.shared_layout_reader
def test_deep_test_loads_project_settings_and_plugins_from_any_start_directory(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-ii
    # angle: criterion
    """test_q needs fx_token from the plugin named in the project's pytest.ini."""
    _, rel = _fx_project(tmp_path)
    proc = _run(shared_reference_layout, tmp_path, rel)
    answer = S.one_object(proc)
    outcomes = {t["nodeid"].rsplit("::", 1)[-1]: t["outcome"] for t in answer["tests"]}
    assert outcomes == {"test_q": "passed"}, (answer["tests"], proc.stderr)
    assert answer["outcome"] == "passed"


@pytest.mark.shared_layout_reader
def test_answer_rootdir_is_the_project_root(shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-ii
    # angle: criterion
    """The reported rootdir is the project that holds pytest.ini, not the start or test root."""
    project, rel = _fx_project(tmp_path)
    answer = S.one_object(_run(shared_reference_layout, tmp_path, rel))
    assert answer["rootdir"] == str(project), answer["rootdir"]
    assert answer["rootdir"] != str(tmp_path.resolve())


@pytest.mark.shared_layout_reader
def test_file_with_no_settings_above_it_gets_its_own_directory_as_rootdir(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-ii
    # angle: boundary
    """No settings above the file: rootdir is the file's own directory, not an ancestor."""
    own_dir = tmp_path / "bare" / "sub"
    own_dir.mkdir(parents=True)
    (own_dir / "test_x.py").write_text(BARE_TEST, encoding="utf-8")
    answer = S.one_object(_run(shared_reference_layout, tmp_path / "bare", "sub/test_x.py"))
    assert answer["outcome"] == "passed", answer
    assert answer["rootdir"] == str(own_dir.resolve()), answer["rootdir"]
    assert answer["rootdir"] not in (str(Path.home()), str(tmp_path.resolve()))


@pytest.mark.shared_layout_reader
def test_step_cli_anchors_rootdir_on_the_project_not_the_start_directory(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-1-ii
    # angle: reachability
    """Run the deployed step as a command from /: its printed rootdir and exit status are read."""
    project, rel = _fx_project(tmp_path)
    proc = _run(shared_reference_layout, tmp_path, rel)
    answer = S.one_object(proc)
    assert answer["rootdir"] == str(project)
    assert proc.returncode == S.EXIT_STATUS["passed"], proc.stderr
