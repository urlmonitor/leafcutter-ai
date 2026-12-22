"""TQ-700a-1: the deployed step answers a scoped request from the consumer layout.

Runs the deployed run_tests.py (shared reference layout, never a build.py of its own) as a
subprocess, so a new module missing from AC_STORE_DEPLOY_MAP makes it fail.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700a1_support as W  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_answers_a_scoped_request_from_the_consumer_layout(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1
    # angle: reachability
    """The deployed step resolves FX-100a-1 to its file and exactly two nodeids, and exits by them.

    Wrong versions caught: _rt_scope.py created but left out of AC_STORE_DEPLOY_MAP (the deployed
    step crashes or answers an error); a source-tree-only resolution.
    """
    layout = Path(shared_reference_layout)
    deployed = layout / ".leafcutter" / "scripts" / "ac_store"
    assert (deployed / "_rt_scope.py").is_file(), "_rt_scope.py is not deployed"
    root, store = W.scope_workspace(tmp_path)
    proc = W.S.run_step(layout, W.ac_request(root, store))
    answer = W.S.one_object(proc)
    scope = answer["scope"]
    assert scope["kind"] == "ac_ids", answer
    assert scope["requested"] == [W.AC_ID] and scope["files"] == [W.FX_FILE], scope
    assert sorted(scope["nodeids"]) == sorted([W.ONE, W.TWO]), scope
    assert answer["collected"] == 2 and answer["outcome"] == "passed", answer
    assert proc.returncode == W.S.EXIT_STATUS["passed"]
