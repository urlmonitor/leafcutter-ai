"""TQ-700d-3-ii: staleness is judged by content, so a shadowing stale copy is caught, an untouched one not."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d3_support as T  # noqa: E402


@pytest.fixture
def ws(tmp_path):
    return T.private_workspace(tmp_path)


@pytest.mark.shared_layout_mutator
def test_untouched_copy_with_changed_modification_time_is_still_fresh(ws):
    # covers: TQ-700d-3-ii
    # angle: boundary
    """Same content, sources both newer and older than their copies: fresh, and the test runs."""
    T.shift_every_modification_time(ws)
    answer = T.answer_of(T.run_source_step(ws, T.ORIG_REL))
    assert answer["layout"] == "fresh", answer
    assert answer["outcome"] == "passed", answer
    assert T.ran(ws, "ran_orig.txt")


@pytest.mark.shared_layout_mutator
def test_shadowing_stale_copy_is_refused_naming_fx_shadow_before_any_session(ws):
    # covers: TQ-700d-3-ii
    # angle: discrimination
    """Only fx_shadow.py differs; the test imports it by bare name, so the copy would be found first."""
    marker = T.make_shadowing_copy(ws)
    answer = T.answer_of(T.run_source_step(ws, T.SHADOW_REL))
    assert answer["outcome"] == "error" and answer["reason"] == "layout_stale", answer
    assert answer["layout"] == "refused", answer
    assert answer["stale_sources"] == [T.FX_SHADOW_REL], answer
    assert "fx_shadow.py" in str(answer["cause"]) + "".join(answer["stale_sources"]), answer
    assert not marker.exists(), "the stale copy was imported by a test session"
    assert not T.ran(ws, "ran_shadow.txt")
    # every differing file is compared, not only the first: with fx_mod's source changed as well,
    # both sources are named (a check that stops at the first difference names one)
    T.change_source_keeping_old_time(ws)
    both = T.answer_of(T.run_source_step(ws, T.SHADOW_REL))
    assert both["stale_sources"] == sorted([T.FX_MOD_REL, T.FX_SHADOW_REL]), both
    assert not marker.exists(), "the stale copy was imported by a test session"


@pytest.mark.shared_layout_mutator
def test_regression_ki_tq_004_bare_name_module_caching_stale_copy_shadows_canonical(ws):
    # covers: TQ-700d-3-ii
    # angle: discrimination
    """KI-TQ-004: the stale copy must never run in any session, not even a collection-only one."""
    marker = T.make_shadowing_copy(ws)
    answer = T.answer_of(T.run_source_step(ws, T.SHADOW_REL))
    assert not marker.exists(), "the stale copy was imported before the staleness check"
    assert answer["outcome"] != "passed", answer
    assert answer["collected"] == 0 and answer["tests"] == [], answer
    assert answer["exit_code"] is None, answer


@pytest.mark.shared_layout_mutator
def test_content_staleness_check_is_reachable_from_the_deployed_step(ws):
    # covers: TQ-700d-3-ii
    # angle: reachability
    """Run the deployed run_tests.py on an untouched copy: stdout says fresh and the run passes."""
    proc = T.run_deployed_step(ws, T.ORIG_REL)
    answer = T.answer_of(proc)
    assert answer["layout"] == "fresh", answer
    assert answer["outcome"] == "passed", answer
    assert proc.returncode == 0
