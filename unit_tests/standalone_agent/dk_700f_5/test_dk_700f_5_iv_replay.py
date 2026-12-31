"""DK-700f-5-iv: replaying an interrupted artifact write is idempotent and is not a correction."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader


def _interrupted(shared_reference_layout, tmp_path, monkeypatch, *mutations):
    """Run until the publication is interrupted after one artifact landed."""
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    calls = s.script_specialist(monkeypatch, *mutations)
    with monkeypatch.context() as patch:
        linked = s.interrupt_second_publication(patch, workspace / "results")
        with pytest.raises(s.Interrupted):
            s.run_loop(loop, root, workspace, base)
    assert len(linked) == 1 and linked[0].is_file()

    def replay():
        return s.run_loop(loop, root, workspace, base)

    return replay, calls, workspace, linked[0]


def test_replay_reuses_identity_and_fingerprint_without_reapplying_write(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-iv
    # angle: criterion
    from kernel.standalone_agent import output

    replay, calls, workspace, first = _interrupted(shared_reference_layout, tmp_path, monkeypatch)
    original = calls[0]["invocation"]
    stamp = (first.stat().st_ino, first.stat().st_mtime_ns)
    real_link = output.os.link
    linked: list[str] = []

    def recording_link(src, dst, *args, **kwargs):
        linked.append(str(dst))
        return real_link(src, dst, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(output.os, "link", recording_link)
        run = replay()

    assert run.disposition == "accepted"
    last = run.rounds[-1]
    assert last["invocation_id"] == original.id
    assert last["input_fingerprint"] == original.input_fingerprint
    assert sorted(last["staged_files"]) == s.STAGED
    assert str(first) not in linked
    assert (first.stat().st_ino, first.stat().st_mtime_ns) == stamp
    assert s.published(workspace) == sorted([*s.BATCH, "repair-manifest.json"])


def test_replay_is_recorded_with_replay_kind_distinct_from_correction(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-iv
    # angle: criterion
    replay, _calls, _workspace, _first = _interrupted(
        shared_reference_layout, tmp_path, monkeypatch, s.stale, None)
    rounds = replay().rounds

    assert [r["kind"] for r in rounds] == ["draft", "correction", "replay"]
    draft, correction, replayed = (r["invocation_id"] for r in rounds)
    assert correction != draft
    assert replayed == correction


def test_replay_does_not_consume_correction_budget(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-iv
    # angle: criterion
    replay, calls, _workspace, _first = _interrupted(
        shared_reference_layout, tmp_path, monkeypatch, s.stale, None)
    before = {c["invocation"].id for c in calls}
    assert len(before) == 2
    run = replay()

    assert {c["invocation"].id for c in calls} <= before, "no new invocation on replay"
    assert [r["kind"] for r in run.rounds].count("correction") == 1
    assert len({r["invocation_id"] for r in run.rounds}) == 2
    assert run.disposition == "accepted"


def test_replay_is_reachable_through_loop_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-iv
    # angle: reachability
    replay, calls, workspace, _first = _interrupted(shared_reference_layout, tmp_path, monkeypatch)
    run = replay()

    assert run.disposition == "accepted"
    assert s.published(workspace) == sorted([*s.BATCH, "repair-manifest.json"])
    last = s.evidence(workspace)[-1]
    assert (last["kind"], last["invocation_id"]) == ("replay", calls[0]["invocation"].id)


def test_replayed_staged_output_is_written_and_read_back(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-iv
    # angle: real_artifact
    replay, _calls, workspace, _first = _interrupted(shared_reference_layout, tmp_path, monkeypatch)
    replay()
    first_output = s.tree_hashes(workspace / "results")
    first_evidence = s.tree_hashes(workspace / "evidence")
    assert sorted(first_output) == sorted([*s.BATCH, "repair-manifest.json"])
    replay()

    assert s.tree_hashes(workspace / "results") == first_output
    assert s.tree_hashes(workspace / "evidence") == first_evidence
