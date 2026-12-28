"""BO-4600f-3 with the installed scripts/worktree.py as the maker, unreplaced.

The project is a real git repository, the workspace lies where the maker puts workspaces, and its
marker is written by the maker's own `build_marker` and `write_marker`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader

SLUG = "real-maker-work"
MADE_FOR = f"ac/{SLUG}"
_MARK = """
import sys
from pathlib import Path
scripts, workspace, repo, slug, branch, state = sys.argv[1:]
sys.path.insert(0, scripts)
import worktree_ensure_steps as steps
import worktree_git as wg
wg.write_marker(Path(workspace), steps.build_marker(
    "ac", slug, branch, repo, Path(repo), None, state, workspace=Path(workspace)))
"""


@pytest.mark.parametrize("marked, shown_as", [
    pytest.param("ready", "ready", id="ready"),
    pytest.param("creating", "creating", id="partly-made"),
])
def test_the_real_maker_gives_the_run_its_workspace_and_later_calls_it_cleared(
        shared_reference_layout, tmp_path, monkeypatch, capsys, marked, shown_as):
    # covers: BO-4600f-3
    # angle: reachability
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    repo = tmp_path / "consumer"
    install = repo / ".leafcutter"
    shutil.copytree(shared_reference_layout / ".leafcutter", install)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    project = sup.make_project(install, tmp_path)
    workspace = tmp_path / "consumer-worktrees" / "ac" / SLUG
    workspace.parent.mkdir(parents=True)
    project.workspace = project.workspace.rename(workspace)
    subprocess.run([sys.executable, "-B", "-c", _MARK, str(install / "scripts"),
                    str(workspace), str(repo), SLUG, MADE_FOR, marked], check=True)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project, flow=None, nodes=())

    assert outcome.status == "failed", "the cheapest real start: no author is run"
    named = {"kind": "ac", "slug": SLUG, "branch": MADE_FOR, "path": str(workspace.resolve())}
    (entry,) = ok(["list"], install, capsys)["runs"]
    for answer in (entry, ok(["status", sup.RUN_ID], install, capsys)):
        assert answer["workspaces"] == [{**named, "state": shown_as, "state_reason": None}]
        assert answer["branch"] == sup.BRANCH

    workspace.rename(tmp_path / "cleared")

    shown = ok(["status", sup.RUN_ID], install, capsys)
    assert shown["workspaces"] == [{**named, "state": "cleared", "state_reason": None}]
