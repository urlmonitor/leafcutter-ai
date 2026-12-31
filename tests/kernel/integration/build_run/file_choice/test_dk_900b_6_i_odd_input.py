"""DK-900b-6-i: odd records, odd files and wrong arguments neither crash nor hang the search.

Everything here is run in this process, except the one check that would hang on slow patterns.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from kernel.graphs.build_run.file_choice import measure, search

# covers: DK-900b-6-i

ROOT = Path(__file__).resolve().parents[5]
RECORDS = "docs/acceptance-criteria/c"
TARGET, SIBLING = "AB-100b", "AB-100b-1"
BASE = {"pkg/widget.py": "def render_widget():\n    pass\n",
        **{f"rest/fill{i}.py": "x = 1\n" for i in range(10)}}

_BOMB = "a0: &a0 [w, w, w, w, w, w, w, w, w, w]\n" + "".join(
    f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 10)}]\n" for i in range(1, 5))
UNREADABLE = {
    "alias to itself": "x: &a [*a]\n",
    "alias bomb": _BOMB,
    "very deep nesting": "x: " + "[" * 3000 + "]" * 3000 + "\n",
    "nesting the yaml library accepts": "x: " + "[" * 200 + "]" * 200 + "\n",
    "broken yaml": "x: [\n",
    "two documents": "---\nx: 1\n",
}
READABLE = {
    "impossible date": "created: 2026-13-45\n",
    "no number": "x: !!int abc\n",
    "path that is a list": "declared_files: [{path: [a]}, 3, null, {x: 1}]\nimplemented_by: 5\n",
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _record(extra: str = "", ac_id: str = TARGET, status: str = "open") -> str:
    return (f"id: {ac_id}\nlevel: L2\nwork_status: {status}\n"
            f"criteria: render_widget\n{extra}")


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path, files: dict[str, str], name: str = "r") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    return repo


def _target(extra: str = "") -> dict[str, str]:
    return {**BASE, f"{RECORDS}/{TARGET}.yaml": _record(extra)}


def _merge(repo: Path, branch: str, files: dict[str, str]) -> None:
    _git(repo, "checkout", "-b", branch)
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", branch)
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", branch, "-m", f"merge {branch}")


def _paths(repo: Path) -> list[str]:
    return [entry["path"] for entry in search.propose(repo, TARGET)]


def test_the_knowledge_package_can_be_proposed(tmp_path):
    # covers: DK-900b-6-i
    # angle: boundary
    repo = _repo(tmp_path, {**_target(), "knowledge/ask/question.py": "# render_widget\n",
                            "knowledge/tests/test_ask.py": "# render_widget\n"})

    assert sorted(_paths(repo)) == ["knowledge/ask/question.py", "pkg/widget.py"]


@pytest.mark.parametrize("extra", UNREADABLE.values(), ids=UNREADABLE)
def test_an_unreadable_record_is_named_and_an_unreadable_sibling_is_skipped(
        tmp_path, capsys, extra):
    # covers: DK-900b-6-i
    # angle: failure
    own = _repo(tmp_path, _target(extra), "own")
    assert search.main(["--workspace", str(own), "--ac-id", TARGET]) == 2
    said = capsys.readouterr()
    assert said.out == ""
    assert TARGET in said.err and "cannot be read" in said.err

    beside = _repo(tmp_path, {
        **_target(), "pkg/other.py": "y = 1\n",
        f"{RECORDS}/{SIBLING}.yaml": _record(extra, SIBLING),
        f"{RECORDS}/{SIBLING}-i.yaml": _record("implemented_by: [pkg/other.py]\n", SIBLING),
    }, "beside")
    assert {"pkg/widget.py", "pkg/other.py"} <= set(_paths(beside))


@pytest.mark.parametrize("extra", READABLE.values(), ids=READABLE)
def test_a_field_with_an_odd_value_is_read_as_text(tmp_path, extra):
    # covers: DK-900b-6-i
    # angle: failure
    repo = _repo(tmp_path, {**_target(extra), f"{RECORDS}/{SIBLING}.yaml": _record(extra, SIBLING)})

    assert "pkg/widget.py" in _paths(repo)


def test_an_empty_field_adds_no_word(tmp_path):
    # covers: DK-900b-6-i
    # angle: boundary
    repo = _repo(tmp_path, {**_target("a: null\nb: ~\nc:\n"), "pkg/none.py": "x = 'null'\n"})

    assert _paths(repo) == ["pkg/widget.py"]


def test_the_measurement_skips_and_counts_a_case_with_an_unreadable_record(tmp_path, capsys):
    # covers: DK-900b-6-i
    # angle: failure
    record, sibling = f"{RECORDS}/{TARGET}.yaml", f"{RECORDS}/AB-200a.yaml"
    repo = _repo(tmp_path, {**BASE, record: "id: [\n", sibling: _record(ac_id="AB-200a")})
    _merge(repo, "repaired", {record: _record(status="done"), "rest/fill1.py": "x = 2\n"})
    command = ["--repo", str(repo), "--end", "main", "--since", "2000-01-01"]

    assert measure.main(command) == 2, "a measurement without a case is no result"
    said = capsys.readouterr()
    assert json.loads(said.out) == {
        "cases": 0, "files": 0, "found": 0, "share": None, "skipped": 1}
    assert "no case" in said.err

    _merge(repo, "plain", {sibling: _record(ac_id="AB-200a", status="done"),
                           "pkg/widget.py": "def render_widget():\n    return 1\n"})
    assert measure.main(command) == 0
    assert json.loads(capsys.readouterr().out) == {
        "cases": 1, "files": 1, "found": 1, "share": 1.0, "skipped": 1}


def test_hostile_import_lines_do_not_slow_the_search(tmp_path):
    # covers: DK-900b-6-i
    # angle: failure
    files = {
        "w/dots.py": "from " + "." * 80_000 + "\n",
        "w/spaces.py": "from" + " " * 80_000 + "x\n",
        "w/before.py": " " * 80_000 + "x\n",
        "w/bracket.py": "from a import (\n" * 20_000,
        "w/names.py": "import a" + ".a" * 40_000 + "\n",
        "w/spaces.js": "from" + " " * 80_000 + "x\n",
    }
    repo = _repo(tmp_path, {**_target(), **files})

    done = subprocess.run(
        [sys.executable, "-m", "kernel.graphs.build_run.file_choice.search",
         "--workspace", str(repo), "--ac-id", TARGET],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True,
        timeout=60)

    assert done.returncode == 0
    assert [entry["path"] for entry in json.loads(done.stdout)] == ["pkg/widget.py"]


def test_a_subfolder_or_a_foreign_git_dir_gives_the_same_answer(tmp_path, monkeypatch):
    # covers: DK-900b-6-i
    # angle: boundary
    repo = _repo(tmp_path, {**_target(), "sub/pkg/more.py": "# render_widget\n"})
    other = _repo(tmp_path, {"z.py": "x = 1\n"}, "other")
    expected = search.propose(repo, TARGET)
    assert len(expected) == 2

    assert search.propose(repo / "sub", TARGET) == expected
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert search.propose(repo, TARGET) == expected


@pytest.mark.parametrize("rev", ["--all", "-h", "--output=x", "no-such-branch", ""])
def test_a_wrong_revision_ends_with_a_message(tmp_path, capsys, rev):
    # covers: DK-900b-6-i
    # angle: failure
    repo = _repo(tmp_path, _target())

    for command, args in (
            (search.main, ["--workspace", str(repo), "--ac-id", TARGET, f"--rev={rev}"]),
            (measure.main, ["--repo", str(repo), f"--end={rev}", "--since=2000-01-01"])):
        assert command(args) == 2
        said = capsys.readouterr()
        assert said.out == ""
        assert f"no commit '{rev}'" in said.err


@pytest.mark.parametrize("since", ["garbage", "", "2026-13-01"])
def test_a_wrong_start_date_ends_with_a_message(tmp_path, capsys, since):
    # covers: DK-900b-6-i
    # angle: failure
    repo = _repo(tmp_path, _target())

    assert measure.main(["--repo", str(repo), "--end=main", f"--since={since}"]) == 2
    said = capsys.readouterr()
    assert said.out == ""
    assert f"no date '{since}'" in said.err


def test_a_folder_that_is_no_repository_ends_with_a_message(tmp_path, capsys, monkeypatch):
    # covers: DK-900b-6-i
    # angle: failure
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    empty = tmp_path / "empty"
    empty.mkdir()

    assert search.main(["--workspace", str(empty), "--ac-id", TARGET]) == 2
    assert "not a git repository" in capsys.readouterr().err
