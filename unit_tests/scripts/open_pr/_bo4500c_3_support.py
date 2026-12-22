"""
MODULE: unit_tests/scripts/open_pr/_bo4500c_3_support.py
GOAL: Fixtures for the BO-4500c-3 family (-3, -3-i, -3-ii, -3-iii, -3-iv) and BO-4500c-4 tests of the
    shared review step templates/scripts/open_pr.py. Builds on _bo4500c_support (real workspace repo,
    real bare origin, stateful fake gh, recording git wrapper) and adds repository shapes: a
    remote whose default branch is trunk (the bare origin's own HEAD), a stale local origin/HEAD
    record, a diverged remote branch and a fake gh whose creation reply disagrees with its look-up.
    Nothing here is production code.
"""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402

TRUNK = "trunk"
BODY_TEXT = "Body written by the caller.\n"


def git(world: S.World, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """Real git in the workspace (not recorded in the call log)."""
    return subprocess.run([world.real_git, *args], cwd=cwd or world.workspace, env=world.git_env,
                          capture_output=True, text=True, check=check)


def bare_git(world: S.World, *args: str) -> subprocess.CompletedProcess:
    """Real git against the bare origin."""
    return subprocess.run([world.real_git, "--git-dir", str(world.bare), *args], env=world.git_env,
                          capture_output=True, text=True, check=True)


def head_sha(world: S.World) -> str:
    return git(world, "rev-parse", "HEAD").stdout.strip()


def commit(world: S.World, name: str, text: str = "x\n") -> str:
    """One more commit on the checked out branch; returns its sha."""
    (world.workspace / name).write_text(text)
    git(world, "add", name)
    git(world, "commit", "-q", "-m", f"add {name}")
    return head_sha(world)


def push_branch(world: S.World, name: str) -> None:
    git(world, "push", "-q", "origin", name)


def make_default(world: S.World, name: str) -> None:
    """The bare origin's own HEAD names *name* (pushed from main's commit); workspace back on the feature branch."""
    git(world, "checkout", "-q", "main")
    git(world, "checkout", "-q", "-b", name)
    push_branch(world, name)
    git(world, "checkout", "-q", S.BRANCH)
    bare_git(world, "symbolic-ref", "HEAD", f"refs/heads/{name}")


def make_world(tmp_path: Path, name: str = "w", *, default: str = "main") -> S.World:
    """Workspace on feature/bo-9999-demo holding two commits the remote lacks; remote default per *default*.

    The fake gh deliberately keeps answering main as its default branch, so only a step that asks the
    remote through git (never gh, never a local record) gets the default right on a trunk repository.
    """
    root = tmp_path / name
    root.mkdir()
    world = S.World(root)
    commit(world, "second.txt")
    if default != "main":
        make_default(world, default)
    world.set_state(default_branch="main")
    return world


def branch_ahead_of(world: S.World, name: str, base: str, files: int = 1) -> None:
    """Create *name* from *base* with *files* commits and leave it checked out."""
    git(world, "checkout", "-q", "-B", name, base)
    for i in range(files):
        commit(world, f"{name.replace('/', '_')}_{i}.txt")


def stale_local_record(world: S.World, name: str = "main") -> str:
    """The local refs/remotes/origin/HEAD says *name* whatever the remote now says."""
    git(world, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{name}")
    return git(world, "symbolic-ref", "refs/remotes/origin/HEAD").stdout.strip()


def local_record(world: S.World) -> str:
    return git(world, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", check=False).stdout.strip()


def diverge_remote_branch(world: S.World) -> str:
    """The bare origin's feature branch gets a commit the workspace lacks; returns its sha."""
    other = world.root / "other"
    git(world, "clone", "-q", str(world.bare), str(other), cwd=world.root)
    git(world, "checkout", "-q", "-b", S.BRANCH, "origin/main", cwd=other)
    (other / "theirs.txt").write_text("theirs\n")
    git(world, "add", "theirs.txt", cwd=other)
    git(world, "commit", "-q", "-m", "remote only", cwd=other)
    git(world, "push", "-q", "origin", S.BRANCH, cwd=other)
    return bare_git(world, "rev-parse", f"refs/heads/{S.BRANCH}").stdout.strip()


def remote_ref(world: S.World, branch: str = S.BRANCH) -> str:
    return bare_git(world, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}").stdout.strip()


def git_calls(world: S.World) -> list[list[str]]:
    return [c["argv"] for c in world.calls() if c["tool"] == "git"]


def gh_calls(world: S.World, *prefix: str) -> list[list[str]]:
    return [c["argv"] for c in world.calls() if c["tool"] == "gh" and c["argv"][: len(prefix)] == list(prefix)]


def creations(world: S.World) -> list[list[str]]:
    """Every gh call that creates a review, CLI or REST."""
    cli = gh_calls(world, "pr", "create")
    rest = [a for a in gh_calls(world, "api") if "POST" in a]
    return cli + rest


def assert_nothing_sent_no_review(world: S.World, refs_before: str) -> None:
    """No push, no review look-up or creation, refs of the bare origin unchanged."""
    kinds = world.kinds()
    assert "push" not in kinds, kinds
    for kind in ("list", "create", "api"):
        assert kind not in kinds, (kind, kinds)
    assert world.origin_refs() == refs_before


def option_value(argv: list[str], *names: str) -> str | None:
    for i, a in enumerate(argv):
        if a in names and i + 1 < len(argv):
            return argv[i + 1]
    return None


def review(number: int = 42, *, head: str = S.BRANCH, base: str = "main") -> dict:
    return {"number": number, "url": f"https://github.com/octo/demo/pull/{number}", "headRefName": head,
            "baseRefName": base, "state": "OPEN", "title": "Existing title", "body": "Existing body"}


_GH_WRAPPER = '''#!{python}
import json, os, subprocess, sys
real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gh_real")
argv = sys.argv[1:]
mode = os.environ.get("GH_FAKE_MODE", "")
done = subprocess.run([real] + argv, capture_output=True, text=True)
if argv[:2] == ["pr", "create"] and done.returncode == 0 and mode:
    path = os.environ["GH_FAKE_STATE"]
    state = json.load(open(path))
    if mode == "reply99_lists61":
        state["existing_prs"][-1]["number"] = 61
        state["existing_prs"][-1]["url"] = "https://github.com/octo/demo/pull/61"
        json.dump(state, open(path, "w"))
        sys.stdout.write("https://github.com/octo/demo/pull/99\\n")
        sys.stderr.write(done.stderr)
        sys.exit(0)
    if mode == "never_listed":
        state["existing_prs"].pop()
        json.dump(state, open(path, "w"))
sys.stdout.write(done.stdout)
sys.stderr.write(done.stderr)
sys.exit(done.returncode)
'''


def install_disagreeing_gh(world: S.World) -> None:
    """Wrap the fake gh: with GH_FAKE_MODE set, a creation reply disagrees with the later look-up."""
    original = world.bin / "gh"
    (world.bin / "gh_real").write_text(original.read_text())
    (world.bin / "gh_real").chmod(original.stat().st_mode | stat.S_IEXEC)
    original.write_text(_GH_WRAPPER.format(python=sys.executable))
    original.chmod(original.stat().st_mode | stat.S_IEXEC)


def answer_json(text: str) -> dict:
    return json.loads(text)
