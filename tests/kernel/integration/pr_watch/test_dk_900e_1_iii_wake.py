"""DK-900e-1-iii: the one wake-up: taken, failed, merged or closed, and never after the end."""

from __future__ import annotations

import contextlib
import io
import logging
from typing import Any

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import build_run, runtime
from kernel.graphs.build_run import api
from kernel.interaction import channel_proof
from kernel.persistence.fsutil import file_lock
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader

TOKEN = "ghp_" + "n0tArealT0ken" * 3


def _cancel(waiting: Any, base: Any) -> None:
    """The person cancels, through the command with a terminal proof."""
    from kernel.graphs import cli

    key = channel_proof.load_or_create_key(base / "keys")
    proof = channel_proof.compute_proof(key, sup.RUN_ID, "cancel", 0, "terminal", {})
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["cancel", sup.RUN_ID, "--channel", "terminal", "--proof", proof],
                        install_root=waiting.install, config_dir=base / "keys")
    assert code == 0, out.getvalue()


def test_a_commit_counts_as_reported_only_after_the_run_took_the_notification(waiting):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6)
    drive = waiting.run_dir / "drive.lock"

    def nothing_taken() -> None:
        assert waiting.steps() == [] and waiting.record().status.value == "waiting_host"

    with file_lock(drive):
        assert not waiting.watch(sup.Looks(nothing_taken)), "it ended while the run is held"
        nothing_taken()
    waiting.watch(sup.Looks())  # a fresh watcher: what was not taken is not noted as reported
    assert len(waiting.steps()) == 1

    waiting.restore()
    waiting.show(done=6)
    held = file_lock(drive)
    held.__enter__()

    def release() -> None:
        nothing_taken()
        held.__exit__(None, None, None)

    waiting.watch(sup.Looks(release, None))
    assert len(waiting.steps()) == 1, "the same watcher must try again at the next look"


@pytest.mark.parametrize("error", [
    "raised-by-the-drive", "raised-after-it-waits-again", "damaged-checkpoint"])
def test_an_error_while_the_woken_run_goes_on_is_recorded_as_its_failure(
        waiting, monkeypatch, caplog, error):
    # covers: DK-900e-1-iii
    # angle: failure
    waiting.show(done=6)
    caplog.set_level(logging.DEBUG)

    def broken(run_id: str, decision: Any, *, install_root: Any) -> None:
        runtime.set_run_status(waiting.project.store(), run_id, RunStatus.RUNNING, "checks")
        if error == "raised-after-it-waits-again":
            runtime.set_run_status(
                waiting.project.store(), run_id, RunStatus.WAITING_HOST, "waits again")
        message = f"the drive broke with {TOKEN}"
        raise RuntimeError(message)

    real = api.snapshot

    def damaged(env: Any) -> Any:
        found = real(env)
        for side in ("-wal", "-shm"):
            (env.run_dir / f"checkpoints.sqlite{side}").unlink(missing_ok=True)
        (env.run_dir / "checkpoints.sqlite").write_bytes(b"no database " * 400)
        return found

    if error != "damaged-checkpoint":
        monkeypatch.setattr(api, "resume_build_run", broken)
        monkeypatch.setattr(build_run, "resume_build_run", broken)
    else:
        monkeypatch.setattr(api, "snapshot", damaged)

    waiting.watch(sup.Looks(None, None))

    record = waiting.record()
    assert record.status.value == "failed", "the run reads running for ever"
    assert record.failure is not None
    said = caplog.text + waiting.watch_log()
    if error != "damaged-checkpoint":
        assert record.failure.code == "worker_failed"
        assert "RuntimeError" in said
        assert TOKEN not in said + waiting.run_bytes().decode("utf-8")


@pytest.mark.parametrize("when", ["while-checks-run", "after-they-were-reported"])
@pytest.mark.parametrize("how", ["merged", "closed"])
def test_a_merge_or_close_on_github_wakes_the_run_once_in_the_same_way(waiting, how, when):
    # covers: DK-900e-1-iii
    # angle: criterion
    done = 5 if when == "while-checks-run" else 6
    waiting.show(done=done)

    def settle() -> None:
        assert waiting.steps() == [] and waiting.record().status.value == "waiting_host"
        waiting.show(done=done, pr_state=how.upper())

    first: Any = settle
    if done == 6:  # reported and asked about, then the run waits for its pull request again
        assert waiting.watch(sup.Looks())
        assert len(waiting.steps()) == 1
        waiting.assert_asks()
        waiting.wait_again()
        waiting.show(done=done, pr_state=how.upper())
        first = None

    assert waiting.watch(sup.Looks(first, limit=4)), "the watcher did not end"

    assert len(waiting.steps()) == 1
    event = waiting.steps()[-1].output
    assert event["event"] == "checks" and event["pr_number"] == 301, event
    assert (event["merged"], event.get("closed", False)) == (how == "merged", how == "closed")
    record = waiting.record()
    if how == "merged":
        assert record.status.value == "completed", record.failure
    else:
        assert (record.status.value, record.failure.code) == ("failed", "pull_request_closed")


@pytest.mark.parametrize("now", [
    "cancelled", "waiting_human", "running", "completed", "failed"])
def test_a_cancelled_answered_or_ended_run_ends_the_watcher_without_a_change(
        waiting, tmp_path, now):
    # covers: DK-900e-1-iii
    # angle: discrimination
    saved: list[bytes] = []

    def change() -> None:
        if now == "cancelled":
            _cancel(waiting, tmp_path)
        else:
            runtime.set_run_status(waiting.project.store(), sup.RUN_ID, RunStatus(now), "test")
        waiting.show(done=6)
        saved.append(waiting.run_bytes())

    looks = sup.Looks(change, limit=4)

    assert waiting.watch(looks), "the watcher goes on although the run no longer waits"
    assert looks.seconds == [60], "it must end at its next look"
    assert waiting.run_bytes() == saved[0] and waiting.steps() == []
    assert not waiting.held()


@pytest.mark.parametrize("moment", ["after-the-run-was-read", "at-the-write"])
def test_a_cancel_recorded_at_the_moment_of_the_wake_up_wins(
        waiting, tmp_path, monkeypatch, moment):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6)
    cancelled: list[bool] = []

    def cancel_once() -> None:
        if not cancelled:
            cancelled.append(True)
            _cancel(waiting, tmp_path)

    if moment == "after-the-run-was-read":
        real_snapshot = api.snapshot

        def snapshot(env: Any) -> Any:
            found = real_snapshot(env)
            cancel_once()
            return found

        monkeypatch.setattr(api, "snapshot", snapshot)
    else:
        real_write = FileRunStore.compare_and_update

        def write(store: Any, record: Any, revision: Any) -> bool:
            if record.status is RunStatus.RUNNING:
                cancel_once()
            return real_write(store, record, revision)

        monkeypatch.setattr(FileRunStore, "compare_and_update", write)
    event = {"event": "checks", "checks_done": 6, "checks_total": 6, "merged": False}

    refused: list[str] = []
    try:
        build_run.resume_build_run(sup.RUN_ID, event, install_root=waiting.install)
    except ValueError as exc:
        refused.append(str(exc))

    assert cancelled, "the run was not written by compare-and-update"
    record = waiting.record()
    assert (record.status.value, record.cancel is not None) == ("cancelled", True)
    assert waiting.steps() == []
    assert refused and "cancelled" in refused[0], "the wake-up of a cancelled run was not refused"
