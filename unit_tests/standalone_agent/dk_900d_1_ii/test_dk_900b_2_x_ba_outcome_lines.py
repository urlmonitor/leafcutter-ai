"""DK-900b-2-x: each outcome of a drafted requirement has its own line and its own test intent.

# covers: DK-900b-2-x

Every test runs the public entry (run_assignment); only the claude process is replaced, so no
model is called.
"""
from __future__ import annotations

import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

from kernel.standalone_agent.parent_lookup import DRAFTS_MARK
from unit_tests.standalone_agent.dk_900d_1_ii._flowless_support import (
    PARENT, form_entry, load, run_claude, shape_of, yamls,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "ac_store"))
from _rc_test_intent import evaluate_record  # noqa: E402

pytestmark = pytest.mark.shared_layout_mutator

FORMS = ("without-a-flow", "with-a-flow")
#: The second one holds a comma and an "and" of its own: code must not split it.
OUTCOMES = ["the stored form is cleared", "the first, the second and the third are told.",
            "nothing else changes,"]
ONE_SENTENCE = "the form is cleared, and the preparer is told, and nothing else changes"


def _answer(form, then):
    return {"criteria": [form_entry(form, "detail", then=then), form_entry(form, "notify")]}


def _run(deployed, workspace, tmp_path, monkeypatch, form, then, **more):
    return run_claude(deployed, workspace, tmp_path, monkeypatch, form, _answer(form, then), **more)


def _drafted(run):
    assert run.refusal is None, f"the listed outcomes were refused: {run.refusal}"
    return next(record for record in (load(run.out, name[:-5]) for name in yamls(run.out))
                if record["title"] == "Title detail")


@pytest.mark.parametrize("form", FORMS)
def test_each_listed_outcome_is_a_line_of_its_own(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: criterion
    record = _drafted(_run(deployed, workspace, tmp_path, monkeypatch, form, OUTCOMES))

    assert record["criteria"].splitlines() == [
        "Given given detail,", "When when detail,",
        "Then the stored form is cleared,",
        "And the first, the second and the third are told,",
        "And nothing else changes."]


@pytest.mark.parametrize("form", FORMS)
def test_each_outcome_line_has_its_own_test_intent(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: seam
    record = _drafted(_run(deployed, workspace, tmp_path, monkeypatch, form, OUTCOMES))

    assert [item["clause"] for item in record["test_intent"]] == [
        "the stored form is cleared.", "the first, the second and the third are told.",
        "nothing else changes."]
    assert all(item["needs_test"] is True and item["reason"] for item in record["test_intent"])
    assert evaluate_record(None, record) == [], "the rule check must find one entry per line"


@pytest.mark.parametrize("form", FORMS)
def test_a_single_outcome_stays_one_then_line(form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: boundary
    record = _drafted(_run(deployed, workspace, tmp_path, monkeypatch, form, [ONE_SENTENCE]))

    assert record["criteria"].splitlines()[2:] == [f"Then {ONE_SENTENCE}."]
    assert [item["clause"] for item in record["test_intent"]] == [f"{ONE_SENTENCE}."]


@pytest.mark.parametrize("form", FORMS)
def test_the_analyst_is_told_what_one_outcome_is(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: reachability
    run = _run(deployed, workspace, tmp_path, monkeypatch, form, OUTCOMES)

    told = " ".join(run.calls[0].system.split())
    assert '"then" is an array of strings, one for each outcome' in told
    assert "An outcome is one observable result that a test can check on its own" in told
    assert "Never join several outcomes in one string" in told


#: What neither the shape nor our own checks accept as the outcomes of an entry.
_FAULTS = {"one-sentence": ONE_SENTENCE, "none": [], "blank": ["a", "  "], "two-lines": ["a\nAnd b"],
           "too-long": ["a", "t" * 2001], "no-text": ["a", 7], "twice": ["a", "a"], "absent": None}
#: What only our own checks can see: no text left, or one line with two test intents.
_UNSEEN = {"only-a-mark": ["a", "."], "twice-but-for-marks": ["a  b", "a b."]}


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("fault", [*_FAULTS, *_UNSEEN])
def test_any_other_form_of_the_outcomes_is_refused_and_not_repaired(
        fault, form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: failure
    then = {**_FAULTS, **_UNSEEN}[fault]
    run = _run(deployed, workspace, tmp_path, monkeypatch, form, then)

    judge = jsonschema.Draft7Validator(shape_of(run))
    assert judge.is_valid(_answer(form, OUTCOMES))
    assert judge.is_valid(_answer(form, then)) is (fault in _UNSEEN)
    assert "separate outcomes" in str(run.refusal)
    assert (len(run.calls), yamls(run.out)) == (1, [])


def test_a_draft_of_the_old_form_is_redrafted_with_one_line_per_outcome(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-x
    # angle: discrimination
    old = {"id": f"{PARENT}-1", "criteria": f"Given a,\nWhen b,\nThen {ONE_SENTENCE}.",
           "test_intent": [{"clause": f"{ONE_SENTENCE}.", "needs_test": True, "reason": "r"}]}
    goal = ("## request\nRepair it.\n\n## feedback\nOne line per outcome.\n\n## proposals\n"
            f"{DRAFTS_MARK}{yaml.safe_dump(old, sort_keys=False)}")

    run = _run(deployed, workspace, tmp_path, monkeypatch, "without-a-flow", OUTCOMES, goal=goal)

    assert yaml.safe_dump(old, sort_keys=False) in run.calls[0].sent
    record = _drafted(run)
    assert len(record["criteria"].splitlines()[2:]) == len(record["test_intent"]) == len(OUTCOMES)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [test-writer]: New module, red first. (#DK-900b-2-x)
# ====================================================================
