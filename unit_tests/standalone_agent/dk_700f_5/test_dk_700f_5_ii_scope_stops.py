"""DK-700f-5-ii: a scope breach or an empty staged diff stops after one call, never retried."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader

CASES = [
    pytest.param(s.renamed("UXP-930-1"), "stopped-scope-breach", ["UXP-930-1"], id="out-of-scope"),
    pytest.param(s.renamed("UXP-920a"), "stopped-scope-breach", ["UXP-920a"], id="occupied"),
    pytest.param(s.nothing, "stopped-empty-diff", [], id="empty-diff"),
]


def _run(shared_reference_layout, tmp_path, monkeypatch, mutate):
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    calls = s.script_specialist(monkeypatch, mutate)
    return s.run_loop(loop, root, workspace, base), calls, workspace


@pytest.mark.parametrize(("mutate", "disposition", "offending"), CASES)
def test_scope_breach_and_empty_diff_stop_after_one_call(
    shared_reference_layout, tmp_path, monkeypatch, mutate, disposition, offending,
):
    # covers: DK-700f-5-ii
    # angle: discrimination
    run, calls, workspace = _run(shared_reference_layout, tmp_path, monkeypatch, mutate)

    assert run.disposition == disposition
    assert len(calls) == 1
    assert s.published(workspace) == []
    assert [o["id"] for o in run.rounds[0].get("offending", [])] == offending
    assert all(o["rule"] for o in run.rounds[0].get("offending", []))
    assert run.rounds[0]["staged_diff_file_count"] == 0


@pytest.mark.parametrize(("mutate", "disposition", "offending"), CASES)
def test_stop_cases_do_not_consume_correction_budget_or_retry(
    shared_reference_layout, tmp_path, monkeypatch, mutate, disposition, offending,
):
    # covers: DK-700f-5-ii
    # angle: criterion
    run, calls, workspace = _run(shared_reference_layout, tmp_path, monkeypatch, mutate)

    assert len(calls) == 1
    assert [(r["kind"], r["disposition"]) for r in run.rounds] == [("draft", disposition)]
    assert [r["kind"] for r in s.evidence(workspace)] == ["draft"]


def test_scope_stop_is_reachable_through_loop_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-ii
    # angle: reachability
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    for name, mutate, disposition in (
        ("scope", s.renamed("UXP-930-1"), "stopped-scope-breach"),
        ("empty", s.nothing, "stopped-empty-diff"),
    ):
        workspace, base = s.make_repo(tmp_path, name)
        with monkeypatch.context() as patch:
            calls = s.script_specialist(patch, mutate)
            run = s.run_loop(loop, root, workspace, base)
        assert run.disposition == disposition
        assert len(calls) == 1
        assert s.published(workspace) == []
        assert s.evidence(workspace)[0]["disposition"] == disposition
