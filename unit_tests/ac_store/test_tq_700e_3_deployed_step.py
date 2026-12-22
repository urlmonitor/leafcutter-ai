"""TQ-700e-3 reachability: the DEPLOYED run_tests.py reports a collection error and a setup error."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700e3_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_reports_a_collection_error_and_a_setup_error(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-3
    # angle: reachability
    """Run the deployed copy as a subprocess; the run outcome is error on stdout and in the status."""
    proc = S.run_step(shared_reference_layout, T.error_request(tmp_path))
    answer = S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["outcome"] not in ("passed", "failed"), answer
    assert proc.returncode == S.EXIT_STATUS["error"] != 0
    file_entry = T.one_entry(answer, "tests/test_a.py")
    assert file_entry["nodeid"] == "tests/test_a.py", file_entry
    assert file_entry.get("reason") == "collection_error", file_entry
    setup = T.one_entry(answer, "tests/test_b.py::test_setup")
    assert (setup["outcome"], setup["kind"]) == ("error", "not-run"), setup
    assert T.one_entry(answer, "tests/test_b.py::test_ok")["outcome"] == "passed", answer
