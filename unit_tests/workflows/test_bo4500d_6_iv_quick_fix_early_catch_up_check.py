"""
MODULE: unit_tests/workflows/test_bo4500d_6_iv_quick_fix_early_catch_up_check.py
GOAL: BO-4500d-6-iv - quick-fix stops in its Guards phase, before any costly work, when the project's
    install lacks sync_with_main.py or sync_with_main_answer.py.
BUSINESS CONTEXT: run wf_2530c38a-978 worked for about two hours and committed, then stopped at the
    catch-up step because the install had no sync_with_main.py. quick-fix.js runs under the
    workflow-engine harness. The label of the early listing step is not fixed by the AC, so it is found by
    its command (an `ls` shell step dispatched in Guards) and then answered in a second run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bo4500d6_support import command_of  # noqa: E402
from _quick_fix_harness import (  # noqa: E402
    _JS_PATH,
    _full_success_responses,
    _labels,
    run_workflow_under_e2,
    shell_step_reply,
)

DIAGNOSIS = {"target_file": "stub/target.py", "location_hint": "f()", "symptom": "s", "root_cause": "r"}
# The repository the harness's maker-location probe answers with, plus the rendered output root.
SCRIPTS = "/tmp/harness-default-repo/.leafcutter/scripts"
STEP, READER = "sync_with_main.py", "sync_with_main_answer.py"
COSTLY = ("guard-checks", "ac-creation", "test-writer", "commit", "commit/changelog")


def _listing(*names: str) -> dict:
    return shell_step_reply("".join(f"{n}\n" for n in ("build.py", "worktree.py", *names)), 0)


def _is_listing(call) -> bool:
    command = command_of(call.prompt)
    return call.phase_name == "Guards" and bool(command) and command.startswith("ls ")


def _run_with_listing(tmp_path: Path, reply):
    """Run quick-fix; if it dispatches a folder listing in Guards, run it again answering that label with
    ``reply``. Without such a dispatch the first run is returned, so the caller's assertions judge it."""
    js = tmp_path / "quick-fix.js"
    js.write_text(_JS_PATH.read_text(encoding="utf-8").replace("{{config.output_root}}", ".leafcutter"),
                  encoding="utf-8")
    result = run_workflow_under_e2(js, timeout=60, label_responses=_full_success_responses(), args=DIAGNOSIS)
    assert result.error == "", f"harness error: {result.error}"
    listing = [c for c in result.agent_calls if _is_listing(c)]
    if listing:
        responses = _full_success_responses(**{listing[0].label: reply})
        result = run_workflow_under_e2(js, timeout=60, label_responses=responses, args=DIAGNOSIS)
        assert result.error == "", f"harness error: {result.error}"
    return result


@pytest.mark.parametrize(
    ("reply", "missing"),
    [
        pytest.param(_listing(READER), (STEP,), id="lacks-step"),
        pytest.param(_listing(STEP), (READER,), id="lacks-reader"),
        pytest.param(shell_step_reply("", 2, "ls: cannot access: No such file or directory"),
                     (STEP, READER), id="folder-missing"),
    ],
)
def test_bo_4500d_6_iv_install_without_a_catch_up_script_blocks_in_guards(tmp_path, reply, missing):
    # covers: BO-4500d-6-iv
    # angle: criterion
    """A missing step, reader or scripts folder blocks in Guards, naming folder, file(s) and remedy."""
    result = _run_with_listing(tmp_path, reply)
    outcome = result.result
    assert (outcome.get("status"), outcome.get("phase")) == ("blocked", "Guards"), (
        f"expected blocked in Guards, got {outcome!r}; dispatched: {_labels(result)}")
    assert outcome.get("halt_reason") not in (None, "", "catch_up_stopped"), outcome
    for wanted in (SCRIPTS, "build.py", *missing):
        assert wanted in outcome["message"], f"message does not name {wanted!r}: {outcome['message']}"
    assert [label for label in _labels(result) if label in COSTLY] == []


def test_bo_4500d_6_iv_install_with_both_scripts_goes_past_guards(tmp_path):
    # covers: BO-4500d-6-iv
    # angle: boundary
    """Both names present: one listing of the install's scripts folder, then the run goes on."""
    result = _run_with_listing(tmp_path, _listing(STEP, READER))
    listing = [c for c in result.agent_calls if _is_listing(c)]
    assert len(listing) == 1, f"no single folder listing in Guards; dispatched: {_labels(result)}"
    command = command_of(listing[0].prompt)
    assert SCRIPTS in command, command
    assert STEP not in command and READER not in command, command
    assert _labels(result).count("ac-creation") == 1, _labels(result)
    assert result.result.get("phase") != "Guards", result.result


def test_bo_4500d_6_iv_unusable_listing_reply_does_not_stop_the_run_in_guards(tmp_path):
    # covers: BO-4500d-6-iv
    # angle: failure
    """A declined, prose, missing or empty-listing reply is not evidence of a missing script."""
    replies = {
        "declined": {"declined": True, "agent": "shell-runner", "reason": "no"},
        "prose": "I am sorry, I cannot run that command as given.",
        "no-result": None,
        "empty-listing": shell_step_reply("", 0),
    }
    for name, reply in replies.items():
        case_dir = tmp_path / name
        case_dir.mkdir()
        result = _run_with_listing(case_dir, reply)
        assert len([c for c in result.agent_calls if _is_listing(c)]) == 1, (
            f"{name}: no single folder listing in Guards; dispatched: {_labels(result)}")
        assert _labels(result).count("ac-creation") == 1, (name, _labels(result), result.result)
        assert result.result.get("phase") != "Guards", (name, result.result)
