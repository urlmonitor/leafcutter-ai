"""BO-4600f-3: what the read-the-files check changes, and what it must leave alone."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from unit_tests.build_orchestration import _bo_4600f_3_head_cases as cases
from unit_tests.build_orchestration._workspace_maker_fixtures import (
    REPO_ROOT,
    deployed_maker_path,
    run_maker,
)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return cases.World(tmp_path_factory.mktemp("without-git").resolve())


def _traced_list(world: cases.World, name: str, slugs: list[str], damaged: str | None = None):
    """`list` of a landing place of its own: (listed entries, the git commands it started)."""
    landing = world.landing.parent / name
    for slug in slugs:
        ws = world.copy(landing, slug)
        if slug == damaged:
            cases.commit_object_gone(ws)
    trace = landing / "git-trace.log"
    listed = world.listed(landing, env={"GIT_TRACE": str(trace)})
    commands = [line for line in trace.read_text(encoding="utf-8").splitlines()
                if "trace: built-in:" in line]
    assert commands, "control: the trace records git"
    return listed, commands


def test_list_starts_no_git_for_a_readable_workspace(world):
    # covers: BO-4600f-3
    # angle: discrimination
    _, one = _traced_list(world, "one", ["a"])
    listed, five = _traced_list(world, "five", ["a", "b", "c", "d", "e"])

    assert [(e["slug"], e["state"]) for e in listed] == [(s, "ready") for s in "abcde"]
    assert len(five) == len(one), "git is started per workspace:\n" + "\n".join(five)
    assert not [line for line in five if "HEAD^{commit}" in line]


def test_list_asks_git_about_the_doubtful_one_only_and_keeps_the_order(world):
    # covers: BO-4600f-3
    # angle: discrimination
    # The first folder is the slow one, so an answer in order of completion would move it.
    listed, commands = _traced_list(
        world, "mixed", ["a-damaged", "b", "c", "d", "e"], damaged="a-damaged")

    assert [e["slug"] for e in listed] == ["a-damaged", "b", "c", "d", "e"]
    assert [e["state"] for e in listed] == [cases.HALF, *["ready"] * 4]
    assert len([line for line in commands if "HEAD^{commit}" in line]) == 1


def test_clearing_decides_with_git_when_the_files_would_say_readable(world, tmp_path):
    # covers: BO-4600f-3
    # angle: failure
    """The check is made to lie in a copy of the maker; `remove` must not listen to it."""
    scripts = tmp_path / "lying-maker"
    shutil.copytree(deployed_maker_path().parent, scripts,
                    ignore=shutil.ignore_patterns("__pycache__"))
    with (scripts / "worktree_head_files.py").open("a", encoding="utf-8") as handle:
        handle.write("\n\ndef certainly_readable(workspace):\n    return True\n")
    lying = scripts / "worktree.py"
    ws = world.copy(world.landing, "damaged")
    cases.commit_object_gone(ws)
    (ws / "notes.txt").write_text("somebody's work\n", encoding="utf-8")

    listed = {e["slug"]: e["state"] for e in world.listed(world.landing, maker=lying)}
    assert listed["damaged"] == "ready", "control: the copy's check does lie"
    res = run_maker(["remove", "--path", str(ws), "--repo-root", str(world.project)],
                    cwd=world.project, maker_path=lying, timeout=600)

    assert res["answer"].get("code") == "UNSENT_WORK", res["answer"]
    assert res["answer"].get("discard_token"), res["answer"]
    assert "no longer be read" in res["answer"]["message"], res["answer"]
    assert (ws / "notes.txt").read_text(encoding="utf-8") == "somebody's work\n"
    located = run_maker(["locate", "--path", str(ws), "--repo-root", str(world.project)],
                        cwd=world.project, maker_path=lying, timeout=600)
    assert located["answer"].get("code") == "HALF_CLEARED", located["answer"]


def test_list_answers_for_the_others_when_two_records_cannot_be_used(world):
    # covers: BO-4600f-3
    # angle: failure
    landing = world.landing.parent / "bad-records"
    built = {slug: world.copy(landing, slug) for slug in ("a", "b-not-utf8", "c", "d-array", "e")}
    cases.put(built["b-not-utf8"] / ".leafcutter" / "workspace.json", b'{"slug": "\xff\xfe"}')
    cases.put(built["d-array"] / ".leafcutter" / "workspace.json", b"[]")

    listed = world.listed(landing)

    assert [(e["slug"], e["state"]) for e in listed] == [(s, "ready") for s in "ace"]


def test_git_errors_that_are_not_utf8_mean_unreadable(world):
    # covers: BO-4600f-3
    # angle: failure
    landing = world.landing.parent / "not-utf8-error"
    world.copy(landing, "healthy")
    ws = world.copy(landing, "damaged")
    config = ws / ".git" / "config"
    # 0x81 is neither UTF-8 nor cp1252, so no default decoding takes it.
    data = config.read_bytes()
    assert b"[core]" in data
    cases.put(config, data.replace(b"[core]", b"[core]\n\tcompression = \x81", 1))
    said = subprocess.run(["git", "--git-dir", str(ws / ".git"), "rev-parse", "HEAD"], cwd=ws,
                          capture_output=True, check=False)
    assert said.returncode != 0 and b"\x81" in said.stderr, "control: git quotes the byte"

    states = {e["slug"]: e["state"] for e in world.listed(landing)}

    assert states == {"healthy": "ready", "damaged": cases.HALF}


def test_a_built_install_carries_the_check():
    # covers: BO-4600f-3
    # angle: deployed
    deployed = deployed_maker_path().parent / "worktree_head_files.py"
    source = REPO_ROOT / "templates" / "scripts" / "worktree_head_files.py"

    assert deployed.is_file(), "the maker's list imports it: the install would not start"
    assert deployed.read_bytes().replace(b"\r\n", b"\n") == source.read_bytes().replace(b"\r\n", b"\n")
