"""BO-4600f-5: a run with a manual_done.json stands with the finished runs; an unusable or
foreign file flags nothing."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.fsutil import file_lock
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import (
    make_install,
    ok,
    snapshot,
    write_question,
    write_run,
)

_PROOF = {"marked_at": "2026-12-30T09:00:00Z", "reason": "Finished by hand and merged.",
          "requirement": "DK-900d-1-ii", "pull_request": "#1700", "commit": "abc1234"}
_WAITING, _FAILED = "gr-build-00000001", "gr-build-00000002"
_FAILURE = {"node": "commit", "kind": "error", "code": "hook_failed", "attempt": 1,
            "input_fingerprint": "f", "handling": "halt", "restartable": True, "remedy": "Retry."}


def _sign(log_root, run_id, content=None):
    """Write manual_done.json as a person would; a str is written as it is."""
    if content is None:
        content = {"run_id": run_id, **_PROOF}
    text = content if isinstance(content, str) else json.dumps(content)
    (log_root / "runs" / run_id / "manual_done.json").write_text(text, encoding="utf-8")


def _waiting(log_root, run_id):
    store = write_run(log_root, run_id, RunStatus.WAITING_HUMAN, route="build-feature",
                      run_kind="build")
    write_question(store, run_id)


def test_signed_off_run_is_finished_and_waits_for_nobody(tmp_path, capsys):
    # covers: BO-4600f-5
    # angle: criterion
    install, log_root = make_install(tmp_path)
    _waiting(log_root, _WAITING)
    write_run(log_root, _FAILED, RunStatus.FAILED, route="build-feature", run_kind="build",
              failure=_FAILURE)
    _sign(log_root, _WAITING)
    _sign(log_root, _FAILED)
    before = snapshot(log_root)

    listed = view.entries(ok(["list"], install, capsys))
    detail = ok(["status", _WAITING], install, capsys)
    failed = ok(["status", _FAILED], install, capsys)

    for run_id, status in ((_WAITING, "waiting_human"), (_FAILED, "failed")):
        entry = listed[run_id]
        assert (entry["list_section"], entry["queue_position"]) == ("finished", None), entry
        assert entry["status"] == status
        assert (entry["waiting_for"], entry["waiting_on"], entry["failure"]) == (None, None, None)
        assert entry["signed_off"] == _PROOF
    assert detail["signed_off"] == _PROOF and detail["status"] == "waiting_human"
    assert detail["pending_interactions"] == []
    assert (detail["where_to_answer"], detail["resume_command"]) == (None, None)
    assert (failed["failure"], failed["resume_command"], failed["can_continue"]) == (
        None, None, False)
    assert snapshot(log_root) == before


@pytest.mark.parametrize("content", [
    "{not json", "[1]", {"run_id": "gr-build-09999999", **_PROOF}, {**_PROOF},
    {"run_id": _WAITING, "marked_at": _PROOF["marked_at"], "reason": " "},
    {"run_id": _WAITING, "reason": _PROOF["reason"]}, "[" * 100_000,
], ids=["broken", "a-list", "another-run", "no-run-id", "no-reason", "no-marked-at", "nested"])
def test_unusable_or_foreign_file_flags_nothing(tmp_path, capsys, content):
    # covers: BO-4600f-5
    # angle: failure
    install, log_root = make_install(tmp_path)
    _waiting(log_root, _WAITING)
    _waiting(log_root, _FAILED)
    _sign(log_root, _WAITING, content)

    listed = view.entries(ok(["list"], install, capsys))

    assert sorted(listed) == [_WAITING, _FAILED]
    entry = listed[_WAITING]
    assert entry["list_section"] == "queue" and entry["waiting_for"], entry
    assert entry.get("signed_off") is None and "unreadable" not in entry["markers"]


def test_running_run_is_not_signed_off(tmp_path, capsys):
    # covers: BO-4600f-5
    # angle: boundary
    install, log_root = make_install(tmp_path)
    store = write_run(log_root, _WAITING, RunStatus.RUNNING, route="build-feature",
                      run_kind="build")
    _sign(log_root, _WAITING)

    with file_lock(store.run_dir(_WAITING) / "process.lock", timeout=5):
        entry = view.entries(ok(["list"], install, capsys))[_WAITING]

    assert entry["process_alive"] is True
    assert (entry["list_section"], entry["queue_position"]) == ("queue", 1), entry
    assert entry.get("signed_off") is None
