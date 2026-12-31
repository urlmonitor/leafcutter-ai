"""BO-4600f-5: a signed-off run is closed for every caller (watching, answer, wait, result,
resume), and only a run that is at rest is signed off."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.cli import main
from kernel.graphs.pr_watch import wake, watcher
from kernel.persistence.fsutil import file_lock
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import (
    QUESTION_ID,
    call,
    make_install,
    ok,
    write_question,
    write_run,
)

_RUN, _OTHER = "gr-build-00000001", "gr-build-00000002"
_DECISION = "run-00000000000000aa"
_ROUTE = {"route": "build-feature", "run_kind": "build"}
_FAILURE = {"node": "commit", "kind": "error", "code": "hook_failed", "attempt": 1,
            "input_fingerprint": "f", "handling": "halt", "restartable": True, "remedy": "Retry."}


def _sign(log_root, run_id):
    content = {"run_id": run_id, "marked_at": "2026-12-30T09:00:00Z", "reason": "By hand."}
    path = log_root / "runs" / run_id / "manual_done.json"
    path.write_text(json.dumps(content), encoding="utf-8")


def _signed(log_root, status, run_id=_RUN, **extra):
    store = write_run(log_root, run_id, status, **{**_ROUTE, **extra})
    _sign(log_root, run_id)
    return store


def _entry(install, capsys, run_id=_RUN):
    return view.entries(ok(["list"], install, capsys))[run_id]


def _refused(argv, install, capsys):
    code, answer, _ = call(argv, install, capsys)
    assert code == 2, answer
    assert answer["reason"]["code"] == "run_signed_off", answer
    assert "manual_done.json" in answer["reason"]["text"]


def test_waiting_for_checks_is_neither_watched_nor_woken(tmp_path, capsys, monkeypatch):
    # covers: BO-4600f-5
    # angle: criterion
    install, log_root = make_install(tmp_path)
    store = _signed(log_root, RunStatus.WAITING_HOST)
    started, looked, woken = [], [], []
    monkeypatch.setattr(watcher, "start_watching", lambda *a, **k: started.append(a))
    monkeypatch.setattr(watcher, "_look", lambda *a, **k: looked.append(a))
    from kernel.graphs import build_run
    monkeypatch.setattr(build_run, "resume_build_run", lambda *a, **k: woken.append(a))
    before = (store.run_dir(_RUN) / "run.json").read_bytes()

    entry = _entry(install, capsys)
    status = ok(["status", _RUN], install, capsys)
    watcher.watch(_RUN, install_root=install, interval_seconds=0, sleep=_stop)
    watcher.start_for_waiting_run(_RUN, install_root=install)
    taken = wake.wake(store, _RUN, {"event": "checks"}, install)

    assert (entry["watch"], status["watch"]) == (None, None)
    assert (started, looked, woken, taken) == ([], [], [], (False, None))
    assert (store.run_dir(_RUN) / "run.json").read_bytes() == before


def _stop(_seconds):
    raise AssertionError("the watching went on")


def test_answer_lists_no_signed_off_question_and_refuses_it_by_id(tmp_path, capsys, monkeypatch):
    # covers: BO-4600f-5
    # angle: criterion
    install, log_root = make_install(tmp_path)
    for marker in ("CLAUDECODE", "CODEX_THREAD_ID"):
        monkeypatch.delenv(marker, raising=False)
    write_question(_signed(log_root, RunStatus.WAITING_HUMAN), _RUN)
    write_question(write_run(log_root, _OTHER, RunStatus.WAITING_HUMAN, **_ROUTE), _OTHER)

    class Person:
        def interactive(self):
            return True

        def read(self, prompt):
            return None

        def write(self, text):
            pass

    capsys.readouterr()
    code = main(["answer"], install_root=install, console=Person(),
                config_dir=tmp_path / "config")
    listed = json.loads(capsys.readouterr().out)

    assert code == 0, listed
    assert [q["run_id"] for q in listed["questions"]] == [_OTHER]
    _refused(["submit", _RUN, QUESTION_ID, "0"], install, capsys)
    assert not (log_root / "runs" / _RUN / "ledger.json").exists()


@pytest.mark.parametrize(("status", "extra"), [
    (RunStatus.WAITING_HUMAN, {}), (RunStatus.WAITING_HOST, {}),
    (RunStatus.FAILED, {"failure": _FAILURE}),
], ids=["question", "checks", "failed"])
def test_resume_refuses_and_wait_and_result_say_signed_off(tmp_path, capsys, status, extra):
    # covers: BO-4600f-5
    # angle: criterion
    install, log_root = make_install(tmp_path)
    store = _signed(log_root, status, **extra)
    if status is RunStatus.WAITING_HUMAN:
        write_question(store, _RUN)

    _refused(["resume", _RUN], install, capsys)
    waited = ok(["wait", _RUN], install, capsys)
    result = ok(["result", _RUN], install, capsys)

    for answer in (waited, result):
        assert answer["signed_off"]["reason"] == "By hand.", answer
        assert answer["failure"] is None
        assert "leafcutter resume" not in json.dumps(answer)
    assert (waited["pending_interactions"], waited["where_to_answer"]) == ([], None)
    assert waited["status"] == result["outcome"] == status.value


@pytest.mark.parametrize("lock", ["process.lock", "start.lock"])
def test_a_run_being_woken_or_started_is_not_moved(tmp_path, capsys, monkeypatch, lock):
    # covers: BO-4600f-5
    # angle: boundary
    install, log_root = make_install(tmp_path)
    monkeypatch.setattr(watcher, "start_watching", lambda *a, **k: None)
    store = _signed(log_root, RunStatus.WAITING_HUMAN)

    with file_lock(store.run_dir(_RUN) / lock, timeout=5):
        held = _entry(install, capsys)
    free = _entry(install, capsys)

    assert held.get("signed_off") is None and held["list_section"] == "queue", held
    assert free["list_section"] == "finished", free


def test_a_running_run_whose_process_is_gone_is_signed_off(tmp_path, capsys):
    # covers: BO-4600f-5
    # angle: boundary
    install, log_root = make_install(tmp_path)
    store = _signed(log_root, RunStatus.RUNNING)
    (store.run_dir(_RUN) / "process.lock").write_bytes(b"")

    entry = _entry(install, capsys)

    assert entry["process_alive"] is False
    assert entry["signed_off"] and entry["list_section"] == "finished", entry


@pytest.mark.parametrize("status", [RunStatus.COMPLETED, RunStatus.CANCELLED])
def test_an_ended_run_stays_completed_or_cancelled(tmp_path, capsys, status):
    # covers: BO-4600f-5
    # angle: boundary
    install, log_root = make_install(tmp_path)
    _signed(log_root, status)

    entry = _entry(install, capsys)

    assert entry.get("signed_off") is None and entry["status"] == status.value, entry
    assert "signed_off" not in ok(["result", _RUN], install, capsys)


def test_signed_off_decision_run_waits_on_nothing(tmp_path, capsys):
    # covers: BO-4600f-5
    # angle: boundary
    install, log_root = make_install(tmp_path)
    write_question(write_run(log_root, _DECISION, RunStatus.WAITING_HUMAN, run_kind="decision"),
                   _DECISION)
    before = _entry(install, capsys, _DECISION)
    _sign(log_root, _DECISION)

    entry = _entry(install, capsys, _DECISION)

    assert before["run_kind"] == "decision" and before["waiting_on"] and before["waiting_for"]
    assert (entry["waiting_on"], entry["waiting_for"]) == (None, None), entry
    assert entry["list_section"] == "finished"
