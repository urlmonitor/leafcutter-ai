"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_1_ii_answer_reader.py
GOAL: BO-4500d-1-ii - the answer reader published with the catch-up step maps every reply to one
    decision, and never lets a reply it does not recognise reach continue or a hand-off.
BUSINESS CONTEXT: FIN-100h: a malformed reply once defaulted to already_up_to_date. The reader is
    run as a CLI (answer on stdin, one decision on stdout) over REAL answers produced by running the
    step in real repositories, so the reader and the step cannot drift apart.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

ZERO = "0" * 40


def _text(answer: dict) -> str:
    return json.dumps(answer) + "\n"


def _real(tmp_path) -> dict[str, dict]:
    return {name: run.ans for name, run in S.six_runs(tmp_path).items()}


def test_up_to_date_and_merged_answers_map_to_continue(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: reachability
    """Real answers piped into the reader CLI; one decision object each."""
    real = _real(tmp_path)
    for status in ("up_to_date", "merged"):
        result = S.decision(_text(real[status]))
        assert result["decision"] == "continue", (status, result)


def test_conflict_answer_hands_off_to_resolver_with_exact_keys(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: criterion
    """Wrong version caught: rename a payload key of the resolver hand-off."""
    answer = _real(tmp_path)["conflict"]
    assert answer["reason_code"] == "conflict_unmerged_paths"
    result = S.decision(_text(answer))
    assert result["decision"] == "hand_off_resolver"
    assert result["payload"] == {"conflicted_files": answer["conflicted_files"], "base_branch": answer["base_branch"],
                                 "head_branch": answer["head_branch"]}


def test_conflict_markers_remain_answer_maps_to_stop_never_to_the_resolver(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: discrimination
    """Wrong versions caught: map conflict to the resolver by status alone; ignore the reason_code."""
    w, _first = S.sc_markers(tmp_path)
    answer = w.run()
    assert answer["status"] == "conflict" and answer["reason_code"] == "conflict_markers_remain", answer.ans
    result = S.decision(answer.out)
    assert result["decision"] == "stop" and result["decision"] != "hand_off_resolver"
    assert result["reason"] == answer["reason"] and result["reason_code"] == "conflict_markers_remain"
    assert result["payload"] == {"conflicted_files": answer["conflicted_files"]}


def test_hook_failed_answer_hands_off_the_check_failure(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: criterion
    """Payload is exactly hook_name, failing_files and hook_output, unchanged."""
    answer = _real(tmp_path)["hook_failed"]
    result = S.decision(_text(answer))
    assert result["decision"] == "hand_off_check"
    assert result["payload"] == {"hook_name": answer["hook_name"], "failing_files": answer["failing_files"],
                                 "hook_output": answer["hook_output"]}


def test_deletions_found_and_refused_map_to_stop_with_the_reason(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: criterion
    """deletions_found plus refused answers, step_ codes included, stop with their reason and code."""
    real = _real(tmp_path)
    refused_step = S.sc_merged(tmp_path / "audit").run(wrapper=S.Wrapper(tmp_path, S.AUDIT_FAIL))
    assert refused_step["reason_code"] == "step_audit_unreadable", refused_step.ans
    for answer in (real["deletions_found"], real["refused"], refused_step.ans):
        result = S.decision(_text(answer))
        assert result["decision"] == "stop", (answer["status"], result)
        assert result["reason"] == answer["reason"] and result["reason_code"] == answer["reason_code"]
        assert "retry" not in json.dumps(result).lower()


def _malformed(real: dict[str, dict]) -> dict[str, tuple[str, tuple[str, ...]]]:
    up, merged, conflict, refused = (real[k] for k in ("up_to_date", "merged", "conflict", "refused"))

    def with_(base, **changes):
        item = copy.deepcopy(base)
        item.update(changes)
        return _text(item)

    return {
        "empty": ("", ("empty", "no output", "nothing")),
        "not_json": ("this is not json\n", ("json",)),
        "two_objects": (_text(up) + _text(up), ("two", "more than one", "multiple", "extra", "single", "one object")),
        "status": (with_(up, status="already_up_to_date"), ("status",)),
        "version": (with_(up, answer_version=2), ("answer_version",)),
        "unlisted_code": (with_(refused, reason_code="policy_made_up_code"), ("reason_code",)),
        "wrong_family": (with_(refused, reason_code="conflict_unmerged_paths"), ("reason_code",)),
        "merged_null_sha": (with_(merged, merge_sha=None), ("merge_sha",)),
        "up_to_date_null_judged": (with_(up, judged_against=None), ("judged_against",)),
        "conflict_empty_files": (with_(conflict, conflicted_files=[]), ("conflicted_files",)),
    }


def test_each_malformed_reply_maps_to_stop_unrecognised_answer_naming_the_part(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: discrimination
    """Wrong versions caught: default an unrecognised reply to continue; read it as already up to date;
    drop the reason_code family condition; drop the status invariant."""
    cases = _malformed(_real(tmp_path))
    assert len(cases) == 10
    for name, (text, terms) in cases.items():
        result = S.decision(text)
        assert result["decision"] == "stop", (name, result)
        reason = str(result["reason"]).lower()
        assert reason.startswith("unrecognised answer"), (name, reason)
        assert any(term in reason for term in terms), (name, reason)


def test_no_malformed_reply_maps_to_continue_or_a_hand_off(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: discrimination
    """The same ten replies over stdin never continue or hand off; the six real answers keep their decisions."""
    real = _real(tmp_path)
    for name, (text, _terms) in _malformed(real).items():
        proc = S.run_reader(text)
        assert proc.stdout.strip(), (name, proc.stderr[-200:])
        result = json.loads(proc.stdout)
        assert result["decision"] not in ("continue", "hand_off_resolver", "hand_off_check"), (name, result)
    expected = {"up_to_date": "continue", "merged": "continue", "conflict": "hand_off_resolver",
                "deletions_found": "stop", "hook_failed": "hand_off_check", "refused": "stop"}
    assert {name: S.decision(_text(real[name]))["decision"] for name in expected} == expected


def test_up_to_date_or_merged_answer_breaking_a_continue_invariant_never_continues(tmp_path):
    # covers: BO-4500d-1-ii
    # angle: discrimination
    """Wrong versions caught: drop any one continue invariant (audit present, compared_against equals
    judged_against, no shared deletions, zero files only with equal trees)."""
    real = _real(tmp_path)
    changes = {
        "audit_null": (lambda a: a.update(audit=None), ("audit",)),
        "compared_against": (lambda a: a["audit"].update(compared_against=ZERO), ("compared_against", "judged_against")),
        "deleted_shared_content": (lambda a: a.update(
            deleted_shared_content=[{"path": "x.txt", "deleted_lines": 1, "whole_file": False}]), ("deleted_shared_content",)),
        "zero_files_different_trees": (lambda a: a["audit"].update(
            files_differing=0, result_tree="1" * 40, shared_tree="2" * 40), ("files_differing", "tree")),
    }
    for status in ("up_to_date", "merged"):
        base = real[status]
        assert S.decision(_text(base))["decision"] == "continue", status
        for name, (mutate, terms) in changes.items():
            broken = copy.deepcopy(base)
            mutate(broken)
            result = S.decision(_text(broken))
            reason = str(result["reason"]).lower()
            assert result["decision"] == "stop" and reason.startswith("unrecognised answer"), (status, name, result)
            assert any(term in reason for term in terms), (status, name, reason)
        equal = copy.deepcopy(base)
        equal["audit"].update(files_differing=0, result_tree="3" * 40, shared_tree="3" * 40)
        assert S.decision(_text(equal))["decision"] == "continue", status
