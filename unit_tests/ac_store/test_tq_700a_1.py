"""TQ-700a-1: each of the three scopes is reported as it resolved, not as it was asked for.

Every test drives the DEPLOYED step from the shared reference layout as a subprocess on a 5-test
workspace (see ``_tq700a1_support``): AC FX-100a-1 is linked by test_one and test_two in
tests/test_fx.py, which also holds an unlinked test_three; tests/test_other.py holds two more.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a1_support as W  # noqa: E402


@pytest.mark.shared_layout_reader
def test_ac_id_request_resolves_to_linked_file_and_exact_nodeids(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1
    # angle: criterion
    """An AC-id request answers kind ac_ids, the id, tests/test_fx.py, exactly test_one and test_two.

    Wrong versions caught: scope resolved to every test of the linked FILE (test_three would
    appear and collected would be 3); the linked file resolved but nodeids left empty.
    """
    root, store = W.scope_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, W.ac_request(root, store))
    scope = answer["scope"]
    assert scope["kind"] == "ac_ids", scope
    assert scope["requested"] == [W.AC_ID], scope
    assert scope["files"] == [W.FX_FILE], scope
    assert sorted(scope["nodeids"]) == sorted([W.ONE, W.TWO]), scope
    assert answer["collected"] == 2, answer
    assert answer["whole_suite"] is False, answer
    assert W.result_ids(answer) == {W.ONE, W.TWO}, answer["tests"]


@pytest.mark.shared_layout_reader
def test_path_request_lists_every_collected_nodeid(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1
    # angle: criterion
    """A path request answers kind paths with the file and every nodeid pytest collected from it.

    Wrong versions caught: the path answer narrowed to the linked tests only (test_three missing);
    nodeids taken from the whole suite instead of the requested file.
    """
    root, store = W.scope_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, ["--test-root", str(root), "--paths", W.FX_FILE])
    scope = answer["scope"]
    assert scope["kind"] == "paths", scope
    assert scope["requested"] == [W.FX_FILE], scope
    assert scope["files"] == [W.FX_FILE], scope
    assert sorted(scope["nodeids"]) == sorted([W.ONE, W.TWO, W.THREE]), scope
    assert answer["collected"] == 3, answer
    assert answer["whole_suite"] is False, answer


@pytest.mark.shared_layout_reader
def test_full_suite_request_counts_all_five_collected_tests(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1
    # angle: criterion
    """A full-suite request answers kind full, collected 5 and all 5 nodeids listed.

    Wrong versions caught: the old kind name "suite" kept; a count that stops at the files it
    could name; nodeids missing from the full scope.
    """
    root, store = W.scope_workspace(tmp_path)
    answer = W.answer_of(shared_reference_layout, W.full_request(root, store))
    scope = answer["scope"]
    assert scope["kind"] == "full", scope
    assert answer["collected"] == 5, answer
    assert set(scope["nodeids"]) == W.ALL_FIVE, scope
    assert len(scope["nodeids"]) == 5, scope
    assert sorted(scope["files"]) == sorted([W.FX_FILE, W.OTHER_FILE]), scope
    assert answer["whole_suite"] is True, answer


@pytest.mark.shared_layout_reader
def test_scope_is_what_pytest_resolved_not_the_request_text(shared_reference_layout, tmp_path):
    # covers: TQ-700a-1
    # angle: boundary
    """On all three requests the scope carries files and nodeids the request text never named.

    Wrong versions caught: scope echoing the request (requested copied into files, nodeids empty);
    a count computed from the request instead of from what was collected. Control: the request
    text (an id, a file) is itself kept under ``requested`` so the difference is visible.
    """
    root, store = W.scope_workspace(tmp_path)
    layout = shared_reference_layout
    requests = {
        "ac_ids": (W.ac_request(root, store), [W.AC_ID]),
        "paths": (["--test-root", str(root), "--paths", W.FX_FILE], [W.FX_FILE]),
        "full": (W.full_request(root, store), []),
    }
    for kind, (args, requested) in requests.items():
        answer = W.answer_of(layout, args)
        scope = answer["scope"]
        assert scope["kind"] == kind, (kind, scope)
        assert scope["requested"] == requested, (kind, scope)
        assert scope["files"], (kind, scope)
        assert scope["nodeids"], (kind, scope)
        assert all("::" in n for n in scope["nodeids"]), (kind, scope)
        assert scope["nodeids"] != requested, (kind, scope)
        assert scope["files"] != scope["requested"] or kind == "paths", (kind, scope)
        assert answer["collected"] == len(scope["nodeids"]), (kind, answer)
    # the ac_ids answer in particular: the id is not a file, and the nodeids are not the id
    ac_scope = W.answer_of(layout, W.ac_request(root, store))["scope"]
    assert W.AC_ID not in ac_scope["files"] and W.AC_ID not in ac_scope["nodeids"], ac_scope
