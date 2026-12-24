"""DK-700f-5-v: a repair manifest the run did not write is never accepted as its own."""

from __future__ import annotations

import json

import pytest

from kernel.standalone_agent.errors import OutputRejectedError
from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader

MANIFEST = "repair-manifest.json"


def _setup(shared_reference_layout, tmp_path, monkeypatch):
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    workspace, base = s.make_repo(tmp_path)
    calls = s.script_specialist(monkeypatch)

    def run():
        return s.run_loop(loop, root, workspace, base)

    return run, calls, workspace


def _accepted(run, workspace):
    """One real accepted run; returns the manifest it published."""
    assert run().disposition == "accepted"
    manifest = workspace / "results" / MANIFEST
    repairs = json.loads(manifest.read_text(encoding="utf-8"))["repairs"]
    assert repairs and repairs == s.evidence(workspace)[-1]["repairs"]
    return manifest


def test_foreign_manifest_refused_before_publish_and_accept(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-v
    # angle: criterion
    run, calls, workspace = _setup(shared_reference_layout, tmp_path, monkeypatch)
    manifest = workspace / "results" / MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"repairs": [{"owner": "another-run"}]}, indent=2),
                        encoding="utf-8")
    before = manifest.read_bytes()

    with pytest.raises(OutputRejectedError):
        run()

    assert s.published(workspace) == [MANIFEST], "no batch file may be published"
    assert manifest.read_bytes() == before
    assert [r for r in s.evidence(workspace) if r["disposition"] == "accepted"] == []
    assert len(calls) == 0, "refused before the graph runs"


def test_resume_with_mismatched_manifest_is_refused_not_accepted(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-v
    # angle: discrimination
    run, calls, workspace = _setup(shared_reference_layout, tmp_path, monkeypatch)
    manifest = _accepted(run, workspace)
    # Same number of entries as the accepted round, different content.
    repairs = json.loads(manifest.read_text(encoding="utf-8"))["repairs"]
    repairs[0] = {"owner": "another-run"}
    manifest.write_text(json.dumps({"repairs": repairs}, indent=2, sort_keys=True),
                        encoding="utf-8")
    results = s.tree_hashes(workspace / "results")
    rounds = s.tree_hashes(workspace / "evidence")

    with pytest.raises(OutputRejectedError):
        run()

    assert len(calls) == 1
    assert s.tree_hashes(workspace / "results") == results
    assert s.tree_hashes(workspace / "evidence") == rounds, "the round is not marked rejected"


def test_resume_with_identical_manifest_still_accepted(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-v
    # angle: criterion
    run, calls, workspace = _setup(shared_reference_layout, tmp_path, monkeypatch)
    manifest = _accepted(run, workspace)
    # Equal JSON repairs in other bytes: the comparison is on the field, not the file text.
    content = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.write_text(json.dumps(content), encoding="utf-8")
    results = s.tree_hashes(workspace / "results")

    resumed = run()

    assert resumed.disposition == "accepted"
    assert len(resumed.rounds) == 1
    assert len(calls) == 1
    assert s.tree_hashes(workspace / "results") == results
