"""TQ-700d-4 reachability: the DEPLOYED run_tests.py checks a named altered copy."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700d1_support as D  # noqa: E402
import _tq700d4_support as F  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_checks_an_altered_copy(shared_reference_layout, tmp_path):
    # covers: TQ-700d-4
    # angle: reachability
    """Run the deployed step as a command: stdout names the copy and the exit status reads failed.

    The project has no prepared copy at all, so test_value can only fail (not error on import) if
    the step put the named copy on the import path.
    """
    project = F.make_bare_project(tmp_path / "project")
    copy = F.make_altered_copy(tmp_path / "outside")
    proc = D.run(shared_reference_layout, F.request(project, "tests/test_fx.py", copy))
    answer = S.one_object(proc)
    assert answer["code_root"] == str(copy), answer
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"] != 0
    assert [t["outcome"] for t in answer["tests"]] == ["failed"], answer["tests"]
