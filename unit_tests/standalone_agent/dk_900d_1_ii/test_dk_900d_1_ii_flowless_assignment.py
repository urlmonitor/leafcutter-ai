"""DK-900d-1-ii: a business-analyst assignment without a flow.

# covers: DK-900d-1-ii

Every test runs the public entry (run_assignment) on the fixture consumer. A live answer is
given by a local replacement of run_installed_role, so no model is called.
"""
import json

import jsonschema
import pytest
import yaml

from kernel.contracts.capability import RequestedModel
from kernel.standalone_agent import runner
from kernel.standalone_agent.errors import (
    AdmissionError, ContextAllowanceExceeded, OutputRejectedError,
)
from kernel.standalone_agent.providers import Allowance
from tests.conftest import load_fixture
from unit_tests.standalone_agent.dk_900d_1_ii._flowless_support import (
    PARENT,
    FLOW_KEYS,
    SEVEN_KEYS,
    assignment_of,
    put,
    entry,
    answer,
    run_once,
    yamls,
    load,
)

def _stored_set(workspace):
    put(workspace, "UXP-920a-1", "L2", "Stored one")
    put(workspace, "UXP-920a-1-i", "L3", "Stored one i")
    put(workspace, "UXP-920a-1-iii", "L3", "Stored one iii")
    put(workspace, "UXP-920a-4", "L2", "Stored four")


def _four(relates=None):
    return [entry("a", "", relates), entry("b", "UXP-920a-1", relates),
            entry("c", "a", relates), entry("d", "UXP-920a-1", relates)]


def test_the_role_is_asked_with_request_parent_children_and_named_records(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: criterion
    put(workspace, "UXP-920a-1", "L2", "Stored child title")
    put(workspace, "UXP-920a-1-i", "L3", "Stored grandchild title")
    put(workspace, "UXP-930a", "L1", "Named other L1 title")
    assignment = assignment_of(workspace)
    assignment["goal"] = assignment.get("goal", "") + " Repair UXP-930a and see UXP-999z."
    parent = yaml.safe_load(next(workspace.rglob(f"{PARENT}.yaml")).read_text(encoding="utf-8"))
    asked = RequestedModel(tier="large", model="the-asked-model")
    run = run_once(deployed, workspace, tmp_path, monkeypatch, assignment=assignment,
               provider="claude", response=answer([entry("a", "")]), model=asked)
    assert run.exc is None, f"the flowless assignment was refused: {run.exc}"
    assert len(run.calls) == 1, "the role must be asked exactly once"
    call = run.calls[0]
    for key in SEVEN_KEYS:
        assert f'"{key}"' in call.frame, f"the frame must name '{key}'"
    sent = json.loads(call.evidence)
    assert sent["goal"] == assignment["goal"], "the request must reach the role"
    assert sent["parent"] == {"id": PARENT, "title": parent["title"], "criteria": parent["criteria"]}
    assert {item["id"] for item in sent["children"]} == {"UXP-920a-1", "UXP-920a-1-i"}, \
        "every stored requirement below the parent must be sent"
    assert [(item["id"], item["title"]) for item in sent["named"]] == \
        [("UXP-930a", "Named other L1 title")], "exactly the named stored record must be sent"
    assert call.kwargs["model"] == asked, "the call must be made with the context's model"


def test_answers_become_new_l2_and_l3_records_after_the_stored_ones(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: discrimination
    _stored_set(workspace)
    run = run_once(deployed, workspace, tmp_path, monkeypatch, provider="claude",
               response=answer(_four()))
    assert run.exc is None, f"the answer was refused: {run.exc}"
    expected = {"UXP-920a-5.yaml", "UXP-920a-1-iv.yaml", "UXP-920a-5-i.yaml", "UXP-920a-1-v.yaml"}
    assert set(yamls(run.out)) == expected
    schema = json.loads((deployed / "schemas" / "ac_store_schema.json").read_text(encoding="utf-8"))
    levels = {"UXP-920a-5": "L2", "UXP-920a-1-iv": "L3", "UXP-920a-5-i": "L3", "UXP-920a-1-v": "L3"}
    for rid, level in levels.items():
        record = load(run.out, rid)
        jsonschema.validate(record, schema)
        assert record["level"] == level and record["readiness"] == "draft"
    titles = {rid: load(run.out, rid)["title"] for rid in levels}
    assert titles == {"UXP-920a-5": "Title a", "UXP-920a-1-iv": "Title b",
                      "UXP-920a-5-i": "Title c", "UXP-920a-1-v": "Title d"}


def test_records_are_linked_both_ways_and_carry_no_flow_link(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: criterion
    _stored_set(workspace)
    run = run_once(deployed, workspace, tmp_path, monkeypatch, provider="claude",
               response=answer(_four(["UXP-920a-1"])))
    assert run.exc is None, f"the answer was refused: {run.exc}"
    new_l2 = load(run.out, "UXP-920a-5")
    assert new_l2["depends_on"] == [PARENT]
    assert new_l2["covered_by"] == ["UXP-920a-5-i"]
    assert load(run.out, "UXP-920a-5-i")["depends_on"] == ["UXP-920a-5"]
    assert load(run.out, "UXP-920a-1-iv")["depends_on"] == ["UXP-920a-1"]
    for rid in ("UXP-920a-5", "UXP-920a-5-i", "UXP-920a-1-iv", "UXP-920a-1-v"):
        record = load(run.out, rid)
        assert "UXP-920a-1" in str(record.get("notes")), f"{rid} must name its related requirement"
        assert "product_truth" not in record
        assert record["doc_links"] == []


def _unusable(case):
    """The answer text of one unusable case of the fixture table."""
    given = load_fixture("dk_900d_1_ii_flowless_assignment/unusable_answers")[case]
    if "raw" in given:
        return given["raw"]
    return answer([entry(**over) for over in given["entries"]])


@pytest.mark.parametrize("case", [
    "empty-list", "unknown-under", "under-stored-l3", "under-done-l2", "under-later-key",
    "duplicate-key", "unsupplied-relation", "blank-clause", "extra-key", "no-json"])
def test_unusable_answers_are_refused_and_write_nothing(
        case, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: failure
    put(workspace, "UXP-920a-1", "L2", "Stored one")
    put(workspace, "UXP-920a-1-i", "L3", "Stored one i")
    put(workspace, "UXP-920a-2", "L2", "Stored done", work="done")
    run = run_once(deployed, workspace, tmp_path, monkeypatch, provider="claude",
               response=_unusable(case))
    assert len(run.calls) == 1, f"the role was not asked ({run.exc!r}); the answer was never judged"
    assert isinstance(run.exc, OutputRejectedError), f"expected a refused answer, got {run.exc!r}"
    assert yamls(run.out) == [], "a refused answer must write no file"


def test_a_partly_named_flow_is_refused_before_the_provider(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: discrimination
    counts = {"n": 0}
    real = runner.run_provider

    def counting(*args, **kwargs):
        counts["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "run_provider", counting)
    full = assignment_of(workspace, flowless=False)
    subsets = [(k,) for k in FLOW_KEYS] + [
        tuple(k for k in FLOW_KEYS if k != gone) for gone in FLOW_KEYS]
    for index, keep in enumerate(subsets):
        assignment = assignment_of(workspace)
        for key in keep:
            assignment[key] = full[key]
        sub = tmp_path / f"s{index}"
        sub.mkdir()
        run = run_once(deployed, workspace, sub, monkeypatch, assignment=assignment)
        assert isinstance(run.exc, AdmissionError), f"{keep} must be refused at admission"
    assert counts["n"] == 0, "the provider must not be reached for a partly named flow"
    none = tmp_path / "none"
    none.mkdir()
    run = run_once(deployed, workspace, none, monkeypatch)
    assert run.exc is None, f"an assignment with none of the three must be admitted: {run.exc}"
    assert counts["n"] == 1


def test_an_assignment_with_a_flow_keeps_its_records_and_coverage_check(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: discrimination
    from kernel.standalone_agent import output
    from kernel.standalone_agent.ba.records import Proposal
    from kernel.standalone_agent.flow_resolution import load_flow, resolve_nodes
    from kernel.standalone_agent.read_budget import ReadLedger

    assignment = assignment_of(workspace, flowless=False)
    run = run_once(deployed, workspace, tmp_path, monkeypatch, assignment=assignment)
    assert run.exc is None, f"the flow assignment must still run: {run.exc}"
    names = yamls(run.out)
    assert len(names) == len(assignment["nodes"])
    proposals = []
    for name in names:
        data = load(run.out, name[:-5])
        assert len(data["product_truth"]) == 1 and data["doc_links"], name
        assert assignment["flow"] in data["doc_links"][0]["path"]
        proposals.append(Proposal(name, data))
    schema = json.loads((deployed / "schemas" / "ac_store_schema.json").read_text(encoding="utf-8"))
    roots = list(assignment["role_policy"]["read_roots"])
    doc = load_flow(workspace, assignment["flow"], roots, ReadLedger(limit=100))
    flow_ctx = resolve_nodes(doc, assignment["flow"], list(assignment["nodes"]))

    def publish(folder, props, **kwargs):
        target = tmp_path / folder
        try:
            output.write_batch(target, props, [p.filename for p in props], schema, **kwargs)
        except OutputRejectedError as err:
            return err, target
        except (TypeError, AttributeError) as err:
            raise AssertionError(f"write_batch broke instead of refusing: {err}") from None
        return None, target

    keep = dict(parent=assignment["parent"], flow=flow_ctx, catalog=assignment["mock_data"])
    err, target = publish("missing-node", proposals[:-1], **keep)
    assert err is not None and yamls(target) == [], "a batch lacking a selected node must be refused"
    err, target = publish("neither", proposals)
    assert err is not None, "a batch with neither a flow nor a link check must be refused"
    assert yamls(target) == []


def test_the_allowance_counts_the_flowless_prompt(deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: boundary
    def run_at(limit):
        folder = tmp_path / f"at-{limit}"
        folder.mkdir()
        return run_once(deployed, workspace, folder, monkeypatch, provider="claude",
                    response=answer([entry("a")]),
                    allowance=Allowance(allowance_tokens=limit, overhead_tokens=0))

    refused = run_at(1)
    assert isinstance(refused.exc, ContextAllowanceExceeded), f"got {refused.exc!r}"
    measured = refused.exc.measured_tokens
    below = run_at(measured - 1)
    assert isinstance(below.exc, ContextAllowanceExceeded), f"got {below.exc!r}"
    assert below.calls == [] and yamls(below.out) == [], "no author may run over the allowance"
    run = run_at(measured)
    assert run.exc is None, f"at the measured size the run must go on: {run.exc}"
    assert yamls(run.out) == ["UXP-920a-1.yaml"] and len(run.calls) == 1
    sent = run.calls[0].frame + run.calls[0].evidence
    assert measured * 2 >= len(sent.encode("utf-8")), "the whole flowless prompt must be counted"


def test_flowless_assignment_runs_through_the_public_entry(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: reachability
    first = tmp_path / "first"
    first.mkdir()
    run = run_once(deployed, workspace, first, monkeypatch)
    assert run.exc is None, f"the flowless assignment was refused: {run.exc}"
    assert run.result.status.value == "completed"
    assert yamls(run.out) == ["UXP-920a-1.yaml"]
    put(workspace, "UXP-920a-1", "L2", "Stored one")
    second = tmp_path / "second"
    second.mkdir()
    run = run_once(deployed, workspace, second, monkeypatch)
    assert run.exc is None, f"the flowless assignment was refused: {run.exc}"
    assert yamls(run.out) == ["UXP-920a-1-i.yaml"]
