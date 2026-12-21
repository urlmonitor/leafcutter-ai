"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_1_iii_check_sources.py
GOAL: BO-4500d-1-iii - a merge that brings in changed check sources lists them in
    check_sources_changed (so the caller knows the deployed checks are stale) and rebuilds nothing.
BUSINESS CONTEXT: KI-BP-004. The locations come from config/sync_step.json (check_source_locations),
    never from the step's code. Real repositories; the step run as a subprocess; stub build commands
    on PATH prove nothing was started.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

CHECK = "templates/scripts/commit_guardian/check_x.py"
PRECOMMIT = ".pre-commit-config.yaml"
FILES = {**S.DEFAULT_FILES, CHECK: "v0\n", PRECOMMIT: "repos: []\n", "docs/readme.md": "r0\n",
         "tools/checks/c.py": "c0\n", ".leafcutter/scripts/deployed_check.py": "deployed\n"}


def _world(tmp_path) -> S.World:
    return S.World(tmp_path, files=FILES)


def test_directory_prefix_and_exact_path_both_listed_on_clean_merge(tmp_path):
    # covers: BO-4500d-1-iii
    # angle: reachability
    """Wrong versions caught: match directory locations only; match exact paths only; list every changed path."""
    locations = S.load_config()["check_source_locations"]
    assert "templates/scripts/commit_guardian/" in locations and PRECOMMIT in locations, locations
    w = _world(tmp_path)
    w.seed({CHECK: "v1\n", PRECOMMIT: "repos: [x]\n"}, "M1 changes check sources")
    w.commit({"src/own.py": "own\n"}, "F1")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["check_sources_changed"] == sorted([CHECK, PRECOMMIT])


def test_step_rebuilds_nothing_and_deployed_checks_are_byte_identical(tmp_path):
    # covers: BO-4500d-1-iii
    # angle: discrimination
    """Wrong version caught: rebuild the deployed checks after the merge (no build or install is started)."""
    w = _world(tmp_path)
    w.seed({CHECK: "v1\n", PRECOMMIT: "repos: [x]\n"}, "M1")
    w.commit({"src/own.py": "own\n"}, "F1")
    wrapper = S.Wrapper(tmp_path)
    installed = S.tree_digest(w.ws / ".leafcutter", skip=())
    hooks = S.tree_digest(w.hooks, skip=())
    answer = w.run(wrapper=wrapper)
    assert answer["status"] == "merged", answer.ans
    assert S.tree_digest(w.ws / ".leafcutter", skip=()) == installed
    assert S.tree_digest(w.hooks, skip=()) == hooks
    assert wrapper.stub_calls() == [], wrapper.stub_calls()
    assert answer["check_sources_changed"], "the caller must be told the checks changed"


def test_docs_only_change_gives_empty_check_sources_changed(tmp_path):
    # covers: BO-4500d-1-iii
    # angle: criterion
    """Wrong version caught: list every changed path (null or the docs path instead of an empty list)."""
    w = _world(tmp_path)
    w.seed({"docs/readme.md": "r1\n"}, "M1 docs only")
    w.commit({"src/own.py": "own\n"}, "F1")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["check_sources_changed"] == []


def test_location_added_to_the_config_appears_without_a_code_change(tmp_path):
    # covers: BO-4500d-1-iii
    # angle: discrimination
    """Wrong versions caught: hard-code the location list; drop the configuration file condition."""

    def mutate(cfg):
        assert "tools/checks/" not in cfg["check_source_locations"]
        cfg["check_source_locations"].append("tools/checks/")

    script = S.make_layout(tmp_path / "lay", mutate)
    assert script.read_bytes() == S.STEP.read_bytes()
    w = _world(tmp_path / "w")
    w.seed({"tools/checks/c.py": "c1\n"}, "M1 changes the added location")
    w.commit({"src/own.py": "own\n"}, "F1")
    answer = w.run(script=script)
    assert answer["status"] == "merged", answer.ans
    assert answer["check_sources_changed"] == ["tools/checks/c.py"]
