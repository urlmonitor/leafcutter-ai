"""DK-900d-1-iv: the test designer's starting context is cut to its allowance by leaving out
the tests that only mention a declared file, the largest first.

# covers: DK-900d-1-iv

Every test runs the public entry (run_assignment) with the offline author on the pinned store
of the planning roles. What the author is sent is recorded at the author's own boundary; the
prompt sizes are the ones the run itself reports.
"""

from __future__ import annotations

from itertools import count
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from kernel.standalone_agent.errors import ContextAllowanceExceeded, OutputRejectedError
from kernel.standalone_agent.families.planning import authors, design, family
from kernel.standalone_agent.providers import Allowance
from kernel.standalone_agent.runner import run_assignment
from unit_tests.standalone_agent.planning_roles import _planning_store as ps

SHOP = "unit_tests/shop/"
SMALL, MEDIUM, LARGE = (SHOP + "test_mention_small.py", SHOP + "test_mention_medium.py",
                        SHOP + "test_mention_large.py")
NAMED = SHOP + "test_existing.py"
DECLARED = "src/shop/availability.py"
MENTIONING = frozenset({SMALL, MEDIUM, LARGE})
AMPLE = 10**9


def _mention(pad: int) -> str:
    return ("from src.shop.availability import availability\n\n\ndef test_it():\n"
            "    assert availability(0)\n# " + "x" * pad + "\n")


def _workspace(tmp_path: Path, *, record_names_a_test: bool = False) -> Path:
    """The designer's consumer with three mentioning tests; optionally one the record names."""
    ws = ps.build_workspace(tmp_path, ps.DESIGNER)
    ps.put(ws / SMALL, _mention(100))
    ps.put(ws / MEDIUM, _mention(2_000))
    ps.put(ws / LARGE, _mention(6_000))
    if record_names_a_test:
        # The named test mentions the declared file too and is the largest of all.
        ps.put(ws / NAMED, _mention(9_000))
        ps.write_record(ws, {**ps.stored(ws, ps.L2_IDS[0]),
                             "test_spec": [{"convention_test_file": NAMED}]})
    # The report lists the tests of the declared file, so it is taken after they are written.
    ps._put_pre_pass(ws)
    ps.put(ws / "assignment.json", json.dumps(ps.assignment(ws, ps.DESIGNER)))
    return ws


@pytest.fixture
def designer(deployed, monkeypatch):
    """Run the design step once; ``designer.sent`` holds the evidence of every author call."""
    sent: list[dict] = []
    runs = count()
    real = authors.scripted

    def recording(profile, case):
        sent.append(case.evidence)
        return real(profile, case)

    monkeypatch.setattr(authors, "scripted", recording)

    def run(ws: Path, limit: int | None = None) -> SimpleNamespace:
        out = ws / f"results-{next(runs)}"
        allowance = None if limit is None else Allowance(allowance_tokens=limit, overhead_tokens=0)
        data = json.loads((ws / "assignment.json").read_text(encoding="utf-8"))
        _, result = run_assignment(data, workspace=ws, install_root=deployed, output_dir=out,
                                   provider="scripted", allowance=allowance)
        return SimpleNamespace(result=result, out=out, evidence=sent[-1],
                               size=result.diagnostics.get("precall_tokens"))

    return SimpleNamespace(run=run, sent=sent)


def _mentions_sent(run: SimpleNamespace) -> set[str]:
    return set(run.evidence["files"]) & MENTIONING


def test_the_largest_mentioning_tests_are_left_out_until_the_prompt_fits(designer, tmp_path):
    # covers: DK-900d-1-iv
    # angle: criterion
    ws = _workspace(tmp_path)
    full = designer.run(ws, AMPLE)
    assert _mentions_sent(full) == MENTIONING
    one = designer.run(ws, full.size - 1)
    assert _mentions_sent(one) == {SMALL, MEDIUM}
    # no more than that takes: exactly the size reached is enough
    assert _mentions_sent(designer.run(ws, one.size)) == {SMALL, MEDIUM}
    assert _mentions_sent(designer.run(ws, one.size - 1)) == {SMALL}


def test_left_out_tests_are_named_as_not_supplied(designer, tmp_path):
    # covers: DK-900d-1-iv
    # angle: criterion
    ws = _workspace(tmp_path)
    full = designer.run(ws, AMPLE)
    one = designer.run(ws, full.size - 1)
    two = designer.run(ws, one.size - 1)
    before = full.evidence["files_not_supplied"]
    assert sorted(two.evidence["files_not_supplied"]) == sorted([*before, LARGE, MEDIUM])
    assert not {LARGE, MEDIUM} & set(two.evidence["files"])


def _claiming(claim: str, path: str):
    """The design stage's stand-in, changed to claim ``path`` as opened or as its convention."""
    def stand_in(case):
        files = {}
        for name, text in design.stand_in_design(case).items():
            data = yaml.safe_load(text)
            if claim == "opened" and "test_design_opened_files" in data:
                data["test_design_opened_files"] = [*data["test_design_opened_files"], path]
            if claim == "convention":
                for entry in data.get("test_spec") or []:
                    entry["convention_test_file"] = path
            files[name] = yaml.safe_dump(data, sort_keys=False)
        return files

    return stand_in


@pytest.mark.parametrize("claim", ["opened", "convention"])
def test_claiming_a_left_out_test_is_refused(designer, tmp_path, monkeypatch, claim):
    # covers: DK-900d-1-iv
    # angle: discrimination
    ws = _workspace(tmp_path)
    limit = designer.run(ws, AMPLE).size - 1
    stage = family.STAGES["design"]
    # the same claim about a test that was sent is accepted
    monkeypatch.setitem(family.STAGES, "design", stage._replace(stand_in=_claiming(claim, SMALL)))
    assert designer.run(ws, limit).result.status.value == "completed"

    monkeypatch.setitem(family.STAGES, "design", stage._replace(stand_in=_claiming(claim, LARGE)))
    before = {p.as_posix() for p in ws.rglob("*") if p.is_file()}
    with pytest.raises(OutputRejectedError, match="test_mention_large"):
        designer.run(ws, limit)
    assert {p.as_posix() for p in ws.rglob("*") if p.is_file()} == before


def test_declared_and_named_files_are_never_left_out(designer, tmp_path):
    # covers: DK-900d-1-iv
    # angle: boundary
    ws = _workspace(tmp_path, record_names_a_test=True)
    with pytest.raises(ContextAllowanceExceeded) as floor:
        designer.run(ws, 1)
    needed = floor.value.measured_tokens
    with pytest.raises(ContextAllowanceExceeded) as below:
        designer.run(ws, needed - 1)
    assert str(needed) in str(below.value) and str(needed - 1) in str(below.value)
    assert designer.sent == [], "no author may be called over the allowance"

    fitted = designer.run(ws, needed)
    assert {DECLARED, NAMED} <= set(fitted.evidence["files"])
    assert _mentions_sent(fitted) == set()


def test_a_prompt_within_its_allowance_is_sent_unchanged(designer, tmp_path):
    # covers: DK-900d-1-iv
    # angle: discrimination
    ws = _workspace(tmp_path)
    unlimited = designer.run(ws)
    assert _mentions_sent(unlimited) == MENTIONING
    measured = designer.run(ws, AMPLE).size
    exact = designer.run(ws, measured)
    assert exact.evidence["files"] == unlimited.evidence["files"]
    assert exact.evidence["files_not_supplied"] == unlimited.evidence["files_not_supplied"]


def test_the_design_step_starts_through_the_public_entry(designer, tmp_path):
    # covers: DK-900d-1-iv
    # angle: reachability
    ws = _workspace(tmp_path)
    run = designer.run(ws, designer.run(ws, AMPLE).size - 1)
    assert run.result.status.value == "completed"
    designed = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in run.out.rglob("*.yaml")]
    opened = {path for doc in designed for path in doc.get("test_design_opened_files") or []}
    assert SMALL in opened and LARGE not in opened
