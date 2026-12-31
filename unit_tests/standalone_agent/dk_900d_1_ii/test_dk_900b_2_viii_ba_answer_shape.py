"""DK-900b-2-viii: Claude is given the shape of the business analyst's answer as a JSON Schema.

# covers: DK-900b-2-viii

Every test runs the public entry (run_assignment); only the claude process or the role call is
replaced, so no model is called.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest

from kernel.standalone_agent import runner
from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.errors import OutputRejectedError
from unit_tests.standalone_agent.dk_900d_1_ii._flowless_support import (
    PARENT, SEVEN_KEYS, answer, assignment_of, entry, load, put, run_once, yamls,
)

pytestmark = pytest.mark.shared_layout_mutator

SONNET = "claude-sonnet-5-5"
FORMS = ("without-a-flow", "with-a-flow")
CHILD = f"{PARENT}-1"


def _entry(form, name, **over):
    if form == "without-a-flow":
        return entry(name, **over)
    return {"node": name, "title": f"Title {name}", "given": f"given {name}",
            "when": f"when {name}", "then": f"then {name}", **over}


def _good(form):
    return {"criteria": [_entry(form, "detail"), _entry(form, "notify")]}


def _run(deployed, workspace, tmp_path, monkeypatch, form, given, **result):
    """Run the assignment with one tool answer of the process; return refusal, folder and calls."""
    counts = {"input_tokens": 5, "output_tokens": 40}
    ending = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2,
              "permission_denials": [], "result": "Done.", "structured_output": given,
              "usage": counts, "modelUsage": {SONNET: {}}, **result}
    lines = [{"type": "assistant", "message": {"id": "m1", "model": SONNET, "usage": counts, "content": [
        {"type": "tool_use", "id": "t1", "name": "StructuredOutput", "input": given}]}}, ending]
    calls = []

    def run(argv, **_kwargs):
        system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text("utf-8")
        calls.append(SimpleNamespace(argv=argv, system=system))
        return subprocess.CompletedProcess(argv, 0, "\n".join(map(json.dumps, lines)), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    out, refusal = workspace / "results" / tmp_path.name, None
    try:
        runner.run_assignment(
            assignment_of(workspace, flowless=form == "without-a-flow"), workspace=workspace,
            install_root=deployed, output_dir=out, provider="claude")
    except OutputRejectedError as exc:
        refusal = exc
    return SimpleNamespace(refusal=refusal, out=out, calls=calls)


def _shape(run):
    argv = run.calls[0].argv
    assert "--json-schema" in argv, "Claude was not given the shape of the answer"
    return json.loads(argv[argv.index("--json-schema") + 1])


@pytest.mark.parametrize("form", FORMS)
def test_the_analyst_answers_in_the_shape_it_was_given(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-viii
    # angle: reachability
    run = _run(deployed, workspace, tmp_path, monkeypatch, form, _good(form))

    keys = set(SEVEN_KEYS) if form == "without-a-flow" else {"node", "title", "given", "when", "then"}
    assert set(_shape(run)["properties"]["criteria"]["items"]["required"]) == keys
    if form == "without-a-flow":  # named last, the real model left it out every time
        required = _shape(run)["properties"]["criteria"]["items"]["required"]
        assert required.index("relates_to") < required.index("title")
    assert "StructuredOutput" in run.calls[0].system
    assert "Return only a JSON object" not in run.calls[0].system
    assert "Do not request tools" not in run.calls[0].system
    assert run.refusal is None, f"the answer of that shape was refused: {run.refusal}"
    assert len(yamls(run.out)) == 2


def _faulty(form):
    """Answers our own checks refuse for their form, each with one fault."""
    good = _entry(form, "detail")
    entries = [{key: value for key, value in good.items() if key != gone} for gone in good]
    entries += [{**good, "extra": "x"}, {**good, "then": "  "}, {**good, "when": "a\nb"},
                {**good, "title": "t" * 2001}, {**good, "given": 7}]
    if form == "without-a-flow":
        entries += [{**good, "relates_to": "UXP-1"}, {**good, "relates_to": ["UXP-999z"]}]
        return [*({"criteria": [item]} for item in entries), {"criteria": []}, {"other": []}]
    other = _entry(form, "notify")
    return [*({"criteria": [item, other]} for item in entries),
            {"criteria": [_entry(form, "unknown"), other]}, {"criteria": [good]}, {"other": []}]


@pytest.mark.parametrize("form", FORMS)
def test_the_shape_refuses_what_our_own_checks_refuse(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-viii
    # angle: discrimination
    put(workspace, CHILD, "L2", "Stored child")
    shape = _shape(_run(deployed, workspace, tmp_path, monkeypatch, form, _good(form)))
    judge = jsonschema.Draft7Validator(shape)

    assert judge.is_valid(_good(form))
    if form == "without-a-flow":
        assert judge.is_valid({"criteria": [_entry(form, "a", under=CHILD, relates=[PARENT, CHILD])]})
    assert [bad for bad in _faulty(form) if judge.is_valid(bad)] == []


@pytest.mark.parametrize("form", FORMS)
def test_an_answer_that_still_lacks_a_key_is_refused_and_not_filled_in(
        form, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-viii
    # angle: failure
    given = _good(form)
    del given["criteria"][0]["relates_to" if form == "without-a-flow" else "title"]

    run = _run(deployed, workspace, tmp_path, monkeypatch, form, given)

    assert "Unexpected Claude BA fields" in str(run.refusal)
    assert (len(run.calls), yamls(run.out)) == (1, [])


def _placed(deployed, workspace, tmp_path, monkeypatch, entries):
    run = run_once(deployed, workspace, tmp_path, monkeypatch, provider="claude",
                   response=answer(entries))
    assert run.exc is None, f"the answer was refused: {run.exc}"
    return {name[:-5]: load(run.out, name[:-5])["title"] for name in yamls(run.out)}


def test_the_parent_named_as_the_place_means_directly_below_it(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-viii
    # angle: criterion
    put(workspace, CHILD, "L2", "Stored child")

    placed = _placed(deployed, workspace, tmp_path, monkeypatch, [
        entry("a", PARENT), entry("b", "a"), entry("c", CHILD), entry("d", "")])

    assert placed == {f"{PARENT}-2": "Title a", f"{PARENT}-2-i": "Title b",
                      f"{CHILD}-i": "Title c", f"{PARENT}-3": "Title d"}


def test_an_entry_whose_key_is_the_parents_id_still_takes_its_own_children(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900b-2-viii
    # angle: boundary
    placed = _placed(deployed, workspace, tmp_path, monkeypatch, [
        entry(PARENT, ""), entry("b", PARENT)])

    assert placed == {f"{PARENT}-1": f"Title {PARENT}", f"{PARENT}-1-i": "Title b"}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [test-writer]: New module, red first. (#DK-900b-2-viii)
# ====================================================================
