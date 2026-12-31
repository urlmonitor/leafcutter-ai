"""DK-700f-5-i: a disposable full-store snapshot that protects ids and scope and the original."""

from __future__ import annotations

import importlib

import pytest
import yaml

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader


def _setup(shared_reference_layout, tmp_path):
    root = install_root(shared_reference_layout)
    snapshot = s.require_api(root, tmp_path, "ac_snapshot")
    drafts = s.real_drafts(root, tmp_path)
    workspace, base = s.make_repo(tmp_path)
    return root, snapshot, drafts, workspace, base


def _open(snapshot, root, workspace, base):
    return snapshot.open_snapshot(workspace, base=base, install_root=root, scope=dict(s.SCOPE))


def _with_id(text: str, new_id: str, **changes) -> dict[str, str]:
    data = {**yaml.safe_load(text), "id": new_id, **changes}
    return {f"{new_id}.yaml": yaml.safe_dump(data, sort_keys=False)}


def test_snapshot_protects_ids_scope_and_applies_only_parent_repair(shared_reference_layout, tmp_path):
    # covers: DK-700f-5-i
    # angle: criterion
    root, snapshot, drafts, workspace, base = _setup(shared_reference_layout, tmp_path)
    (workspace / s.STORE / "UXP-920b.yaml").write_text("id: UXP-920b\n", encoding="utf-8")

    with _open(snapshot, root, workspace, base) as snap:
        assert set(snap.occupied_ids) == {"UXP-920", "UXP-920a"}, "pinned base, not the worktree"
        assert not (snap.root / s.STORE / "UXP-920b.yaml").exists()
        assert (snap.root / "docs/acceptance-criteria/index.yaml").is_file()
        before = yaml.safe_load((snap.root / s.STORE / "UXP-920a.yaml").read_text(encoding="utf-8"))
        staged = snap.stage(drafts)
        after = yaml.safe_load((snap.root / s.STORE / "UXP-920a.yaml").read_text(encoding="utf-8"))
        assert sorted(staged.files) == s.STAGED
        assert after == {**before, "covered_by": ["UXP-920a-1"]}

    one = drafts["UXP-920a-1.yaml"]
    refused = {
        "UXP-920a": _with_id(one, "UXP-920a"),
        "UXP-930-1": _with_id(one, "UXP-930-1", depends_on=["UXP-930"]),
        "UXP-920a-2": _with_id(one, "UXP-920a-2", component="billing"),
    }
    for offending_id, bad in refused.items():
        with _open(snapshot, root, workspace, base) as snap:
            with pytest.raises(snapshot.ScopeBreach) as caught:
                snap.stage(bad)
        assert [o["id"] for o in caught.value.offending] == [offending_id]
        assert caught.value.offending[0]["rule"]


def test_original_store_index_and_publish_path_are_byte_identical(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-i
    # angle: discrimination
    root, snapshot, drafts, workspace, base = _setup(shared_reference_layout, tmp_path)
    (workspace / "results").mkdir()
    (workspace / "results" / "keep.txt").write_text("keep", encoding="utf-8")
    original = s.tree_hashes(workspace)

    with _open(snapshot, root, workspace, base) as snap:
        assert snap.root.resolve() != workspace.resolve()
        assert workspace.resolve() not in snap.root.resolve().parents
        snap.stage(drafts)
        assert (snap.root / s.STORE / "UXP-920a-1.yaml").is_file(), "the stage did happen"
        assert s.tree_hashes(workspace) == original
    assert s.tree_hashes(workspace) == original

    with pytest.raises(RuntimeError, match="boom"):
        with _open(snapshot, root, workspace, base) as snap:
            snap.stage(drafts)
            failed_root = snap.root
            raise RuntimeError("boom")
    assert not failed_root.exists()
    assert s.tree_hashes(workspace) == original

    # Through the loop: a batch the gate refuses leaves the store, index and publish path alone.
    # A missing or half-wired loop must fail by assertion, not as a bare import/lookup error.
    s.script_specialist(monkeypatch, s.stale)
    missing = ""
    try:
        ba_lint_loop = importlib.import_module("kernel.standalone_agent.ba_lint.ba_lint_loop")
        run = s.run_loop(ba_lint_loop, root, workspace, base)
    except (ImportError, AttributeError, NameError) as exc:
        missing = repr(exc)
    assert not missing, f"DK-700f-5 lint loop is not implemented through its entry: {missing}"
    assert s.tree_hashes(workspace, skip=("evidence/",)) == original
    assert run.disposition == "rejected-with-evidence"


def test_bundled_assets_resolved_without_overwriting_consumer_files(shared_reference_layout, tmp_path):
    # covers: DK-700f-5-i
    # angle: criterion
    root, snapshot, _drafts, workspace, _ = _setup(shared_reference_layout, tmp_path)
    mine = (root / "config" / "agent_registry.json").read_bytes() + b"\n\n"
    (workspace / "config").mkdir()
    (workspace / "config" / "agent_registry.json").write_bytes(mine)
    base = s.commit_all(workspace, "consumer registry")

    with _open(snapshot, root, workspace, base) as snap:
        assert (snap.root / "config/agent_registry.json").read_bytes() == mine
        assert (snap.root / "config/ac_store_schema.json").read_bytes() == (
            root / "config/ac_store_schema.json").read_bytes()
    assert not (workspace / "config" / "ac_store_schema.json").exists()


def test_snapshot_is_built_through_loop_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-i
    # angle: reachability
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    s.script_specialist(monkeypatch)
    original = s.tree_hashes(workspace)
    run = s.run_loop(loop, root, workspace, base)

    assert run.disposition == "accepted"
    assert sorted(run.rounds[0]["staged_files"]) == s.STAGED
    assert s.tree_hashes(workspace, skip=("results/", "evidence/")) == original


def test_snapshot_is_removed_after_run_and_leaves_no_artifact(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-i
    # angle: real_artifact
    import tempfile

    root, snapshot, drafts, workspace, base = _setup(shared_reference_layout, tmp_path)
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    original = s.tree_hashes(workspace)

    with _open(snapshot, root, workspace, base) as snap:
        snap.stage(drafts)
        location = snap.root
        assert (location / s.STORE / "UXP-920a-1.yaml").is_file()
        assert temp.resolve() in location.resolve().parents
    assert not location.exists()
    assert list(temp.iterdir()) == []
    assert s.tree_hashes(workspace) == original
