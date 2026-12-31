"""Real repositories, damaged one way each, for the maker's `list` and its read-the-files check.

One workspace is made with the deployed maker; every case is a copy of it in a landing
place of the same depth, so that its record still names the project.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zlib
from collections.abc import Callable
from pathlib import Path

# The fixtures module first: it and the builders import each other.
from unit_tests.build_orchestration._workspace_maker_fixtures import (
    deployed_maker_path,
    make_project,
    run_maker,
)
from unit_tests.build_orchestration._workspace_maker_builders import _isolated_git_env, _run_git

KIND = "feature"

_ASK = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import worktree_git, worktree_head_files, worktree_remove_half
print(json.dumps({p: [worktree_head_files.certainly_readable(Path(p)),
                      worktree_remove_half.is_half_cleared(Path(p), worktree_git.read_marker(Path(p)))]
                  for p in json.loads(sys.argv[2])}))
"""


def git(ws: Path, *args: str) -> str:
    return _run_git(list(args), ws).stdout.strip()


def rmtree(path: Path) -> None:
    def writable(remove, target, _exc):
        os.chmod(target, 0o700)
        remove(target)

    shutil.rmtree(path, onerror=writable)


def drop(path: Path) -> None:
    os.chmod(path, 0o600)
    path.unlink()


def put(path: Path, data: bytes) -> None:
    if path.exists():
        os.chmod(path, 0o600)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def head_object(ws: Path) -> Path:
    sha = git(ws, "rev-parse", "HEAD")
    return ws / ".git" / "objects" / sha[:2] / sha[2:]


def pack_file(ws: Path, suffix: str) -> Path:
    (found,) = (ws / ".git" / "objects" / "pack").glob(f"*{suffix}")
    return found


class World:
    """A project, one workspace of it, and the means to copy that workspace into cases."""

    def __init__(self, tmp: Path) -> None:
        made = make_project(tmp / "world")
        self.project, self.landing = made["project"], made["landing_place"]
        res = run_maker(["ensure", "--kind", KIND, "--slug", "seed", "--repo-root", str(self.project)],
                        cwd=self.project, timeout=600)
        assert res["answer"].get("status") == "ok", res
        self.seed = Path(res["answer"]["workspace_path"])
        # A commit of its own, so that HEAD is certainly a loose object in every copy.
        git(self.seed, "commit", "-q", "--allow-empty", "-m", "loose head")
        assert head_object(self.seed).is_file()

    def copy(self, landing: Path, slug: str, state: str = "ready") -> Path:
        ws = landing / KIND / slug
        shutil.copytree(self.seed, ws, symlinks=True)
        record = ws / ".leafcutter" / "workspace.json"
        data = {**json.loads(record.read_text(encoding="utf-8")), "slug": slug, "state": state}
        record.write_text(json.dumps(data), encoding="utf-8")
        return ws

    def listed(self, landing: Path, maker: Path | None = None, env: dict | None = None) -> list:
        res = run_maker(["list", "--repo-root", str(self.project), "--landing-root", str(landing)],
                        cwd=self.project, maker_path=maker, env=env, timeout=600)
        assert res["answer"].get("status") == "ok", res
        return res["answer"]["workspaces"]

    def ask(self, paths: list[Path]) -> dict[str, list[bool]]:
        """`[certainly_readable, is_half_cleared]` of the deployed modules, per path."""
        proc = subprocess.run(
            [sys.executable, "-B", "-c", _ASK, str(deployed_maker_path().parent),
             json.dumps([str(p) for p in paths])],
            capture_output=True, text=True, env=_isolated_git_env(), check=False, timeout=600)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)


# ------------------------------------------------------------------ healthy
def branch(ws: Path) -> None:
    """As the maker leaves it."""


def detached(ws: Path) -> None:
    git(ws, "checkout", "-q", "--detach")


def packed_refs(ws: Path) -> None:
    name = git(ws, "symbolic-ref", "HEAD")
    git(ws, "pack-refs", "--all")
    assert not (ws / ".git" / name).exists()


def packed_objects(ws: Path) -> None:
    loose = head_object(ws)
    git(ws, "repack", "-a", "-d", "-q")
    git(ws, "prune-packed", "-q")
    assert not loose.exists() and pack_file(ws, ".pack")


# ------------------------------------------------------------------ damaged or not understood
def head_missing(ws: Path) -> None:
    drop(ws / ".git" / "HEAD")


def head_empty(ws: Path) -> None:
    put(ws / ".git" / "HEAD", b"")


def objects_gone(ws: Path) -> None:
    rmtree(ws / ".git" / "objects")


def refs_gone(ws: Path) -> None:
    rmtree(ws / ".git" / "refs")


def pack_gone(ws: Path) -> None:
    packed_objects(ws)
    drop(pack_file(ws, ".pack"))


def index_gone(ws: Path) -> None:
    packed_objects(ws)
    drop(pack_file(ws, ".idx"))


def commit_object_gone(ws: Path) -> None:
    drop(head_object(ws))


def commit_corrupt(ws: Path) -> None:
    put(head_object(ws), b"not a zlib stream")


def commit_cut_short(ws: Path) -> None:
    stored = head_object(ws)
    put(stored, stored.read_bytes()[:20])


def commit_other_bytes(ws: Path) -> None:
    body = b"tree 0000000000000000000000000000000000000000\n\nnot this one\n"
    put(head_object(ws), zlib.compress(b"commit %d\x00" % len(body) + body))


def head_is_a_tree(ws: Path) -> None:
    put(ws / ".git" / "HEAD", git(ws, "rev-parse", "HEAD^{tree}").encode() + b"\n")


def linked_git_file(ws: Path) -> None:
    elsewhere = ws.parent.parent.parent / f"gitdir-of-{ws.parent.parent.name}-{ws.name}"
    (ws / ".git").rename(elsewhere)
    (ws / ".git").write_text(f"gitdir: {elsewhere.as_posix()}\n", encoding="utf-8")


def _other_repository(ws: Path, *init: str) -> bool:
    """Put a repository made with `init` in place of the workspace's; False when this git cannot."""
    made = ws / "made-elsewhere"
    made.mkdir()
    proc = subprocess.run(["git", "init", "-q", *init], cwd=made, env=_isolated_git_env(),
                          capture_output=True, check=False)
    if proc.returncode == 0:
        git(made, "commit", "-q", "--allow-empty", "-m", "other format")
        rmtree(ws / ".git")
        (made / ".git").rename(ws / ".git")
    rmtree(made)
    return proc.returncode == 0


def _config(ws: Path, old: str, new: str, more: str = "") -> None:
    path = ws / ".git" / "config"
    text = path.read_text(encoding="utf-8")
    assert old in text, text
    path.write_text(text.replace(old, new, 1) + more, encoding="utf-8", newline="\n")


def reftable(ws: Path) -> None:
    if not _other_repository(ws, "--ref-format=reftable"):  # git before 2.45: its marks by hand
        (ws / ".git" / "reftable").mkdir()
        _config(ws, "repositoryformatversion = 0", "repositoryformatversion = 1",
                "[extensions]\n\trefstorage = reftable\n")


def sha256(ws: Path) -> None:
    assert _other_repository(ws, "--object-format=sha256")


def unknown_version(ws: Path) -> None:
    _config(ws, "repositoryformatversion = 0", "repositoryformatversion = 99")


def unknown_extension(ws: Path) -> None:
    _config(ws, "repositoryformatversion = 0", "repositoryformatversion = 1",
            "[extensions]\n\tnotathing = true\n")


def extension_git_ignores(ws: Path) -> None:
    _config(ws, "[core]", "[extensions]\n\tnotathing = true\n[core]")


def config_unreadable(ws: Path) -> None:
    drop(ws / ".git" / "config")
    (ws / ".git" / "config").mkdir()


def config_control_character(ws: Path) -> None:
    # A form feed is no blank to git: the value is then one it refuses.
    _config(ws, "[core]", "[core]\n\tautocrlf = false\x0c")


def config_syntax_git_reads(ws: Path) -> None:
    _config(ws, "[core]", "[core] autocrlf = false\n[core]")


def config_syntax_git_refuses(ws: Path) -> None:
    _config(ws, "[core]", '[user]\n\tname = "unterminated\n[core]')


def config_compression_word(ws: Path) -> None:
    _config(ws, "[core]", "[core]\n\tcompression = banana")


def config_bare_editor(ws: Path) -> None:
    _config(ws, "[core]", "[core]\n\teditor")


def config_bare_user_name(ws: Path) -> None:
    _config(ws, "[core]", "[user]\n\tname\n[core]")


def config_push_default_word(ws: Path) -> None:
    _config(ws, "[core]", "[push]\n\tdefault = banana\n[core]")


def _packed_lines(ws: Path) -> tuple[Path, list[bytes], bytes]:
    for number in range(6):
        git(ws, "branch", f"z{number}")
    name = git(ws, "symbolic-ref", "HEAD").encode()
    packed_refs(ws)
    path = ws / ".git" / "packed-refs"
    lines = path.read_bytes().split(b"\n")[:-1]
    (own,) = [line for line in lines if line.endswith(b" " + name)]
    return path, lines, own


def packed_refs_unsorted(ws: Path) -> None:
    path, lines, own = _packed_lines(ws)
    lines.remove(own)
    put(path, b"\n".join([*lines, own]) + b"\n")


def packed_refs_garbage_line(ws: Path) -> None:
    path, lines, _ = _packed_lines(ws)
    put(path, b"\n".join([*lines, b"garbage"]) + b"\n")


def packed_refs_cut_short(ws: Path) -> None:
    path, lines, _ = _packed_lines(ws)
    put(path, b"\n".join(lines))


def index_fanout_not_monotonic(ws: Path) -> None:
    packed_objects(ws)
    index = pack_file(ws, ".idx")
    data = bytearray(index.read_bytes())
    data[8:12] = (0x7FFFFFFF).to_bytes(4, "big")  # entry 0 above every later one
    put(index, bytes(data))


READY, HALF = "ready", "half-cleared"
#: case -> what `list` must say; None where the git version decides.
READABLE: dict[Callable[[Path], None], str] = {
    branch: READY, detached: READY, packed_refs: READY, packed_objects: READY}
HANDED_OVER: dict[Callable[[Path], None], str | None] = {
    head_missing: HALF, head_empty: HALF, objects_gone: HALF, refs_gone: HALF, pack_gone: HALF,
    index_gone: HALF, commit_object_gone: HALF, commit_corrupt: HALF, commit_cut_short: HALF,
    head_is_a_tree: HALF, unknown_version: HALF, unknown_extension: HALF, config_unreadable: HALF,
    config_syntax_git_refuses: HALF, linked_git_file: READY, sha256: READY,
    extension_git_ignores: READY, config_syntax_git_reads: READY, commit_other_bytes: None,
    reftable: None, config_control_character: HALF, packed_refs_unsorted: None,
    packed_refs_garbage_line: None, packed_refs_cut_short: None, index_fanout_not_monotonic: None,
    config_compression_word: HALF, config_bare_editor: HALF, config_bare_user_name: HALF,
    config_push_default_word: HALF,
}


def slug_of(case: Callable) -> str:
    return case.__name__.replace("_", "-")
