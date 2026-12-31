"""Red-first reachability tests of BO-4600f-2, -i and -ii through the installed launcher.

Each test uses its own copy of the deployed install, so the folder around it can be a git
repository holding criteria without touching the shared install.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator


@pytest.fixture
def private(deployed, tmp_path) -> Path:
    return Path(shutil.copytree(deployed, tmp_path / "project" / ".leafcutter"))


def _listing(install: Path, tmp_path: Path, main: dict, write) -> dict:
    ranks.make_repo(install.parent, main)
    with declared_log_root(install, tmp_path / "durable" / "logs") as log_root:
        write(log_root)
        done = launch(install, ["list"], tmp_path)
    assert done.returncode == 0, (done.stdout, done.stderr)
    return json.loads(done.stdout)


def test_launcher_list_orders_runs_by_priority(private, tmp_path):
    # covers: BO-4600f-2
    # angle: reachability
    def write(log_root):
        ranks.write_ranked(log_root, "isolated-ba-evaluation-20261220",
                           "2026-12-20T22:58:00Z", ["UXP-500a-2"])
        ranks.write_ranked(log_root, "pf-20261222-4d1a", "2026-12-22T07:20:00Z",
                           ["UXP-500a-1", "UXP-500a-2"])
        ranks.write_ranked(log_root, "wf_9e362833-4f2", "2026-12-21T17:59:00Z", ["UXP-500a-1"])

    listing = _listing(private, tmp_path, {"UXP-500a-1": "high", "UXP-500a-2": "medium"}, write)

    view.readable(listing, "wf_9e362833-4f2")
    assert ranks.places(listing) == [
        ("wf_9e362833-4f2", 1), ("pf-20261222-4d1a", 2),
        ("isolated-ba-evaluation-20261220", 3)]


def test_launcher_list_shows_none_priority_last(private, tmp_path):
    # covers: BO-4600f-2-i
    # angle: reachability
    def write(log_root):
        ranks.write_ranked(log_root, view.HUB, "2026-12-22T08:25:00Z", [])
        ranks.write_ranked(log_root, "run-3e91d07a5c2b48f1", "2026-12-22T08:14:00Z", [],
                           run_kind="decision")
        ranks.write_ranked(log_root, "pf-20261222-7e20", "2026-12-22T09:00:00Z",
                           ["UXP-500a-2"])

    listing = _listing(private, tmp_path, {"UXP-500a-2": "medium"}, write)

    view.readable(listing, view.HUB)
    assert [(e["run_id"], e["priority_status"]) for e in listing["runs"]] == [
        ("pf-20261222-7e20", "set"), ("run-3e91d07a5c2b48f1", "none"), (view.HUB, "none")]


def test_launcher_list_reports_unknown_priority(private, tmp_path):
    # covers: BO-4600f-2-ii
    # angle: reachability
    def write(log_root):
        ranks.write_ranked(log_root, "isolated-ba-evaluation-20261220",
                           "2026-12-20T22:58:00Z", ["BA-500a-1"], branch=ranks.GONE_BRANCH)
        ranks.write_ranked(log_root, "pf-20261222-4d1a", "2026-12-22T07:20:00Z",
                           ["UXP-500a-1"])

    listing = _listing(private, tmp_path, {"UXP-500a-1": "high"}, write)

    lost = view.readable(listing, "isolated-ba-evaluation-20261220")
    assert (lost["priority"], lost["priority_status"]) == (None, "unknown")
    assert lost["priority_reason"]
    assert view.readable(listing, "pf-20261222-4d1a")["priority"] == "high"
