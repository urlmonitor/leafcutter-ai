"""DK-900e-2 (with BO-4600f-2): 100 runs on 100 branches. A shared runner's clock proves
nothing, so what drives the cost is pinned: the number of git processes one list call starts
must not grow with the number of branches. The measured time is reported, not asserted."""

from __future__ import annotations

from pathlib import Path
import subprocess
import time
from typing import Any

from tests.kernel import run_priority_support as ranks
from tests.kernel.run_list_support import make_install, ok

_LEVELS = ("critical", "high", "medium", "low")
_RUNS = 100
_MOST_GIT_PROCESSES = 10
_AC = "UXP-1-1"
_FILE = f"{ranks.AC_STORE}/ui_experience/{_AC}.yaml"


def _make_branches(project: Path, count: int) -> None:
    """Make `count` branches, each with its own commit of the criterion, in one git process."""
    stream = []
    for number in range(count):
        body = f"id: {_AC}\npriority: {_LEVELS[number % 4]}\ntitle: branch {number}\n"
        stream.append(
            f"commit refs/heads/ac/b{number}\ncommitter L <l@example.invalid> 1700000000 +0000\n"
            f"data 1\nb\nfrom refs/heads/main^0\nM 100644 inline {_FILE}\n"
            f"data {len(body)}\n{body}\n")
    subprocess.run(["git", "-C", str(project), "fast-import", "--quiet"],
                   input="".join(stream).encode("ascii"), check=True, capture_output=True)


def _count_git(monkeypatch: Any) -> list[list[str]]:
    """Record every git process started from here on."""
    started: list[list[str]] = []
    real = subprocess.Popen.__init__

    def counting(self: Any, args: Any, *rest: Any, **kwargs: Any) -> None:
        if not isinstance(args, str) and Path(str(args[0])).stem == "git":
            started.append([str(item) for item in args])
        real(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", counting)
    return started


def _measure(base: Path, branches: int, monkeypatch: Any, capsys: Any) -> tuple[int, float]:
    """List 100 runs spread over `branches` branches; return (git processes, seconds)."""
    install, log_root = make_install(base)
    project = ranks.make_repo(install.parent, {_AC: "low"})
    _make_branches(project, branches)
    for number in range(_RUNS):
        ranks.write_ranked(log_root, f"gr-plan-{number:08d}", "2026-12-22T07:00:00Z", [_AC],
                           branch=f"ac/b{number % branches}")
    with monkeypatch.context() as patch:
        started = _count_git(patch)
        begun = time.perf_counter()
        listing = ok(["list"], install, capsys)
        seconds = time.perf_counter() - begun
    read = {e["run_id"]: (e["priority"], e["priority_basis"]["read_from"])
            for e in listing["runs"]}
    assert read == {
        f"gr-plan-{n:08d}": (_LEVELS[n % branches % 4], f"ac/b{n % branches}")
        for n in range(_RUNS)}
    return len(started), seconds


def test_git_processes_of_the_list_do_not_grow_with_the_number_of_branches(
    tmp_path, monkeypatch, capsys, record_property,
):
    # covers: DK-900e-2
    # angle: boundary
    few, few_seconds = _measure(tmp_path / "ten", 10, monkeypatch, capsys)
    many, many_seconds = _measure(tmp_path / "hundred", 100, monkeypatch, capsys)
    report = (f"100 runs: 10 branches {few} git processes in {few_seconds:.2f}s; "
              f"100 branches {many} git processes in {many_seconds:.2f}s")
    record_property("run_list_scale", report)
    with capsys.disabled():
        print(f"\n{report}")

    assert many <= few and many <= _MOST_GIT_PROCESSES, report
