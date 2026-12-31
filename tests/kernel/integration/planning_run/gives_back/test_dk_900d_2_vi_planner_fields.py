"""DK-900d-2-vi through a whole planning run: the technical planner's fields are written by code.

The run starts and drives as in production. The it-po's step uses the claude provider over a
stubbed ``claude``, so no model is called.
"""

# criterion: DK-900d-2-vi
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.families.profiles import PROFILES
from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.asked_again import _stub as stub
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st

pytestmark = pytest.mark.shared_layout_reader

HARD = "It returns {a: b}, not more: the level is named: L9 # really"


def _entry(record: dict) -> dict:
    lines = [line.strip() for line in str(record["criteria"]).splitlines()]
    clauses = [line.split(" ", 1)[1] for line in lines
               if line.startswith(("Then ", "And "))]
    return {
        "id": record["id"],
        "assigned_agent": "python-coder",
        "change_target": ["code"],
        "declared_files": [{"path": _answers.SOURCE_FILE, "state": "existing"}],
        "estimated_complexity": "S",
        "delivers_to": None,
        "expects_from": None,
        "it_requirements": [HARD],
        "test_required": True,
        "test_intent": [{"clause": clause, "needs_test": True, "reason": HARD}
                        for clause in clauses],
    }


def _to_the_planner(project: Any, monkeypatch: Any, change: Any = None) -> tuple[Any, list[dict]]:
    """Drive a run to the gate after the it-po; ``change`` edits an answer by call number."""
    calls: list[dict] = []

    def run(argv: Any, **kwargs: Any) -> Any:
        sent, _ = json.JSONDecoder().raw_decode(kwargs["input"])
        prompt = Path(argv[argv.index("--system-prompt-file") + 1])
        shape = json.loads(argv[argv.index("--json-schema") + 1])
        calls.append({**sent, "system": prompt.read_text(encoding="utf-8"), "shape": shape})
        assert len(calls) < 6, "the step is asked again and again"
        answer = {"records": [_entry(record) for record in sent["records"]], "anomalies": []}
        if change:
            change(answer, len(calls))
        return subprocess.CompletedProcess(argv, 0, json.dumps(stub.envelope(answer, 1)), "")

    sup.scenario(project, monkeypatch)
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {"author_itpo": {"provider": "claude", "model_tier": "smart"}},
    }), encoding="utf-8")
    return sup.advance_to(project, sup.start(project), "itpo"), calls


def _record_keys(calls: list[dict]) -> set[str]:
    properties = calls[0]["shape"]["properties"]["records"]["items"]["properties"]
    return set(properties) - {"id"}


def _without(text: bytes, keys: set[str]) -> list[str]:
    """The lines of a record's text without the top-level fields named in ``keys``."""
    decoded = text.decode("utf-8")
    node = yaml.compose(decoded, Loader=yaml.SafeLoader)
    lines = decoded.splitlines(keepends=True)
    starts = [key.start_mark.line for key, _ in node.value]
    drop: set[int] = set()
    for index, (key, _) in enumerate(node.value):
        if key.value in keys:
            stop = starts[index + 1] if index + 1 < len(starts) else len(lines)
            drop.update(range(starts[index], stop))
    return [line for number, line in enumerate(lines) if number not in drop]


def test_the_gate_shows_the_planners_fields_in_otherwise_unchanged_records(project, monkeypatch):
    # covers: DK-900d-2-vi
    # angle: reachability
    outcome, calls = _to_the_planner(project, monkeypatch)

    assert (outcome.status, outcome.gate and outcome.gate.stage) == (
        "waiting_human", "itpo"), project.record().failure
    assert len(calls) == 1
    drafts = project.workspace / outcome.gate.draft_dir
    owned = _record_keys(calls) | {"readiness"}
    assert len(calls[0]["records"]) >= 1
    assert len(list(drafts.glob("*.yaml"))) == len(calls[0]["records"])
    for record in calls[0]["records"]:
        (path,) = project.records()[record["id"]]
        stored = path.read_bytes()
        drafted = (drafts / f"{record['id']}.yaml").read_bytes()
        assert _without(drafted, owned) == _without(stored, owned)
        data = yaml.safe_load(drafted)
        assert {**data, **_entry(record), "readiness": "reviewed"} == data
        assert data["readiness"] == "reviewed"
        assert "delivers_to" in data and data["delivers_to"] is None


def test_the_call_asks_for_the_planners_fields_only(project, monkeypatch):
    # covers: DK-900d-2-vi
    # angle: criterion
    outcome, calls = _to_the_planner(project, monkeypatch)

    assert outcome.status == "waiting_human", project.record().failure
    shape = calls[0]["shape"]
    assert set(shape["properties"]) == {"anomalies", "records"}
    record = shape["properties"]["records"]["items"]
    assert set(record["properties"]) == {"id", *PROFILES["it-po"].own_fields}
    assert record["required"] == ["id"]
    system = " ".join(calls[0]["system"].split("Output schema:")[0].split())
    assert "Never return YAML" in system
    assert "every handed record" in system
    assert "an answer that leaves one out is refused" in system
    assert "complete new text" not in system


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_a_record_written_by_hand_keeps_every_other_byte(
        install, tmp_path, monkeypatch, capsys, ending):
    # covers: DK-900d-2-vi
    # angle: real_artifact
    ws = real.shop(tmp_path, st.ITPO)
    ac_id = st.L2_IDS[0]
    base = st.record(ac_id, "L2", "PLT-100a", st.BA)
    other = {key: value for key, value in base.items()
             if key not in ("id", "title", "readiness", "assigned_agent")}
    head = ("# a remark line\n"
            f"id: {ac_id}  # the id\n"
            "title: 'It''s sold out: notify me'\n"
            "assigned_agent: null\n"
            "# a second remark\n")
    tail = (yaml.safe_dump(other, sort_keys=False, default_flow_style=None, width=60)
            + "notes: >\n  First paragraph of the notes.\n\n\n  Second paragraph.\n"
            + "# a last remark\n")
    original = (head + "readiness: draft\n" + tail).replace("\n", ending).encode("utf-8")
    (ws / st.STORE / f"{ac_id}.yaml").write_bytes(original)
    stored = {i: yaml.safe_load((ws / st.STORE / f"{i}.yaml").read_bytes())
              for i in st.L2_IDS}
    answer = {"records": [_entry(stored[i]) for i in st.L2_IDS], "anomalies": []}

    code, _, _, _ = real.call(install, ws, st.ITPO, real.shop_inputs(ws, st.ITPO),
                              json.dumps(answer), monkeypatch, capsys)

    assert code == 0
    result = (ws / "results" / f"{ac_id}.yaml").read_bytes()
    if ending == "\r\n":
        assert b"\n" not in result.replace(b"\r\n", b"")
    else:
        assert b"\r" not in result
    wanted_head = head.replace("assigned_agent: null", "assigned_agent: python-coder")
    prefix = (wanted_head + "readiness: reviewed\n" + tail).replace("\n", ending).encode("utf-8")
    assert result.startswith(prefix)
    for i in st.L2_IDS:
        parsed = yaml.safe_load((ws / "results" / f"{i}.yaml").read_bytes())
        assert parsed == {**stored[i], **_entry(stored[i]), "readiness": "reviewed"}


@pytest.mark.parametrize("extra", [
    {"title": "Another"}, {"readiness": "approved"}, {"test_intent": "- clause: x"}])
def test_a_field_it_does_not_own_or_of_another_form_is_refused(project, monkeypatch, extra):
    # covers: DK-900d-2-vi
    # angle: discrimination
    def spoil(answer: dict, number: int) -> None:
        if number == 1:
            answer["records"][0].update(extra)

    outcome, calls = _to_the_planner(project, monkeypatch, spoil)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert next(iter(extra)) in told


def test_a_record_left_out_is_asked_for_and_never_filled_in(project, monkeypatch):
    # covers: DK-900d-2-vi
    # angle: failure
    dropped: list[str] = []

    def leave_out(answer: dict, number: int) -> None:
        if number == 1:
            dropped.append(answer["records"].pop()["id"])

    outcome, calls = _to_the_planner(project, monkeypatch, leave_out)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    assert dropped
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert f"Missing: {dropped[0]}" in told


def test_a_record_without_a_builder_is_not_given_one(project, monkeypatch):
    # covers: DK-900d-2-vi
    # angle: boundary
    def no_builder(answer: dict, number: int) -> None:
        if number == 1:
            answer["records"][0]["assigned_agent"] = None

    outcome, calls = _to_the_planner(project, monkeypatch, no_builder)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    assert "assigned_agent is missing" in calls[1]["goal"]


def test_a_record_named_by_its_id_alone_keeps_its_text_and_is_reviewed(
        install, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-2-vi
    # angle: criterion
    ws = real.shop(tmp_path, st.ITPO)
    for ac_id in st.L2_IDS:  # the planning fields, the files included, are already stored
        st.write_record(ws, st.record(ac_id, "L2", "PLT-100a", st.BA, **st.planned_fields()))
    stored = {i: (ws / st.STORE / f"{i}.yaml").read_bytes() for i in st.L2_IDS}
    answer = {"records": [{"id": ac_id} for ac_id in st.L2_IDS], "anomalies": []}

    code, receipt, _, _ = real.call(install, ws, st.ITPO, real.shop_inputs(ws, st.ITPO),
                                    json.dumps(answer), monkeypatch, capsys)

    assert code == 0, receipt
    for ac_id, before in stored.items():
        drafted = (ws / "results" / f"{ac_id}.yaml").read_bytes()
        assert drafted != before
        assert drafted == before.replace(b"readiness: draft", b"readiness: reviewed", 1)


def test_the_installed_planning_family_starts(install):
    # covers: DK-900d-2-vi
    # angle: seam
    code = ("import kernel.standalone_agent.families.planning.family as f\n"
            "print(f.__file__)\n"
            "print(f.STAGES['enrich'].form is not None)\n")
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=install, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=300, check=False,
        env={**os.environ, "PYTHONPATH": str(install)})

    assert done.returncode == 0, done.stderr
    assert str(install) in done.stdout, done.stderr
    assert done.stdout.strip().endswith("True"), done.stderr
