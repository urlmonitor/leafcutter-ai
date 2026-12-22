"""TQ-700b-2: the DEPLOYED step makes its own base run with the workspace's interpreter and compares.

Runs ``run_tests.py`` from the shared reference layout as a subprocess for a before-and-after
request in a real git project whose workspace has a .venv that the base ref does not contain.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700b1_support as B  # noqa: E402
import _tq700b2_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_makes_its_own_base_run_and_compares(shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: reachability
    """Printed comparison: comparable true, five tests sorted, both embedded runs name the
    workspace .venv interpreter (the base checkout has none), and the exit status is consumed from
    the comparison's own outcome."""
    root = tmp_path / "proj"
    sha = S.workspace_with_venv(root, {"test_cmp.py": B.CMP_PASS_BASE},
                                {"test_cmp.py": B.CMP_CURRENT})
    answer, status = B.compare_via_step(shared_reference_layout, root, sha, S.FILE)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    assert len(B.by_node(answer)) == 5
    assert answer["base"]["interpreter"]["path"].endswith(".venv/bin/python"), answer["base"]["interpreter"]
    assert answer["base"]["interpreter"] == answer["current"]["interpreter"]
    assert answer["base"]["strict"] == answer["current"]["strict"] is True
    assert answer["base"]["run_id"] != answer["current"]["run_id"]
    assert status == G.EXIT_STATUS[answer["outcome"]], (status, answer["outcome"])
