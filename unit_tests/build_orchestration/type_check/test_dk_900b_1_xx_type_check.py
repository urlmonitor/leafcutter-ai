"""The command scripts/build_orchestration/type_check.py (criterion DK-900b-1-xx).

Every test runs the real script in a process of its own, in a real git project that holds this
repository's ci.yml and the scripts of its type check. Nothing of the change is committed.
"""
# criterion: DK-900b-1-xx
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "build_orchestration" / "type_check.py"
CI, READER, RATCHET = (".github/workflows/ci.yml", "scripts/run_ci_local.py",
                       "scripts/ci/mypy_ratchet.py")
WRONG = 'LIMIT: int = "three"\n'
FINDING = "new error [assignment] Incompatible types in assignment"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=root,
        capture_output=True, text=True, check=True).stdout


def _put(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "my project"
    _put(root, {name: (ROOT / name).read_text(encoding="utf-8") for name in (CI, READER, RATCHET)})
    _put(root, {"scripts/old.py": WRONG, "scripts/clean.py": "LIMIT: int = 3\n"})
    _commit(root)
    return root


def _commit(root: Path) -> None:
    _git(root, "init", "-q", "-b", "work")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "before")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


def _check(root: Path, *files: str, code: int = 0, options: tuple[str, ...] = (),
           **variables: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *options, "--files", *files],
        cwd=root, capture_output=True, encoding="utf-8", env={**os.environ, **variables},
        timeout=600, check=False)
    assert done.returncode == code, done.stdout + done.stderr
    answer: dict[str, Any] = json.loads(done.stdout)
    return answer


def test_new_and_changed_files_are_judged_as_they_lie_there(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: criterion
    _put(project, {"scripts/new.py": WRONG, "scripts/clean.py": "\n\n" + WRONG})

    answer = _check(project, "scripts/new.py", "scripts/clean.py", code=1)

    assert answer["outcome"] == "refused"
    first, second = sorted(answer["findings"])
    assert first.startswith(f"scripts/clean.py:3: {FINDING}")
    assert second.startswith(f"scripts/new.py:1: {FINDING}")
    assert all("do not add '# type: ignore'" in text for text in answer["findings"])
    assert "scripts/new.py" not in _git(project, "ls-files"), "the check stages nothing"
    assert sorted(line[3:] for line in _git(project, "status", "--porcelain").splitlines()) == [
        "scripts/clean.py", "scripts/new.py"], "and leaves no file of its own"


def test_an_error_the_file_already_had_is_not_reported(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: discrimination
    _put(project, {"scripts/old.py": "\n\nOTHER = 1\n" + WRONG})

    assert _check(project, "scripts/old.py")["outcome"] == "ok"

    _put(project, {"scripts/old.py": WRONG + WRONG.replace("LIMIT", "OTHER")})

    [found] = _check(project, "scripts/old.py", code=1)["findings"]
    assert found.startswith(f"scripts/old.py:1,2: {FINDING}")


def test_an_added_ignore_is_reported(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: discrimination
    _put(project, {"scripts/clean.py": "A = 1\nB: int = 'x'  # type: " + "ignore\n"})

    [found] = _check(project, "scripts/clean.py", code=1)["findings"]
    assert found.startswith("scripts/clean.py:2: type-ignore comments rose from 0 to 1")


def test_a_file_outside_the_scope_of_the_pull_request_check_is_left_out(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: boundary
    _put(project, {"elsewhere/new.py": WRONG})

    assert _check(project, "elsewhere/new.py", "scripts/gone.py")["outcome"] == \
        "nothing_to_inspect"


def test_types_are_those_of_the_platform_github_checks(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: boundary
    """os.killpg is missing on Windows, where a run may well take place."""
    _put(project, {"scripts/new.py": "import os\n\n\ndef stop(group: int) -> None:\n"
                                     "    os.killpg(group, 9)\n"})

    assert _check(project, "scripts/new.py")["outcome"] == "ok"
    ratchet = (project / RATCHET).read_text(encoding="utf-8")
    assert '"--platform=linux"' in ratchet


def test_a_file_that_cannot_be_parsed_is_a_finding(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: failure
    _put(project, {"scripts/new.py": "A = 1\ndef broken(:\n"})

    [found] = _check(project, "scripts/new.py", code=1)["findings"]
    assert found.startswith("scripts/new.py:2: new error [syntax] ")


@pytest.mark.parametrize("files, said", [
    ({RATCHET: None}, f"this project has no {RATCHET}"),
    ({READER: None}, f"this project has no {RATCHET}"),
    ({CI: "jobs: {}\n"}, f"{CI} of this project does not run {RATCHET}"),
    ({RATCHET: "compare_changes"}, "is older than the build run"),
])
def test_a_project_without_a_usable_check_is_not_available(
    project: Path, files: dict[str, str | None], said: str,
) -> None:
    # covers: DK-900b-1-xx
    # angle: failure
    for name, text in files.items():
        path = project / name
        if text is None:
            path.unlink()
        elif name == RATCHET:
            path.write_text(path.read_text(encoding="utf-8").replace(text, "another_name"),
                            encoding="utf-8")
        else:
            path.write_text(text, encoding="utf-8")
    _put(project, {"scripts/new.py": WRONG})

    answer = _check(project, "scripts/new.py")

    assert answer["outcome"] == "not_available" and said in answer["detail"]


def test_a_python_without_mypy_is_not_available(project: Path, tmp_path: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: failure
    _put(tmp_path, {"none/sitecustomize.py": "import sys\nsys.modules['mypy'] = None\n"})

    answer = _check(project, "scripts/new.py", PYTHONPATH=str(tmp_path / "none"))

    assert answer["outcome"] == "not_available"
    assert "mypy is not installed in" in answer["detail"]


@pytest.mark.parametrize("files, options, said", [
    ({"mypy.ini": "[mypy]\nplugins = no_such_plugin\n"}, (), "no_such_plugin"),
    ({}, ("--limit-seconds", "0"), "timed out"),
    ({CI: "jobs: [\n# scripts/ci/mypy_ratchet.py\n"}, (), "ci.yml"),
])
def test_a_check_that_gives_no_verdict_says_so(
    project: Path, files: dict[str, str], options: tuple[str, ...], said: str,
) -> None:
    # covers: DK-900b-1-xx
    # angle: failure
    _put(project, {**files, "scripts/new.py": WRONG})

    answer = _check(project, "scripts/new.py", code=1, options=options)

    assert answer["outcome"] == "could_not_check" and said in answer["detail"]
    assert answer["findings"] == []


def test_the_same_files_are_refused_once_they_are_committed(project: Path) -> None:
    # covers: DK-900b-1-xx
    # angle: seam
    """The run and GitHub say the same about the same files."""
    _put(project, {"scripts/new.py": WRONG, "scripts/old.py": "\n" + WRONG})
    before = _check(project, "scripts/new.py", "scripts/old.py", code=1)["findings"]
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", "the change")

    done = subprocess.run(
        [sys.executable, RATCHET, "--base", "origin/main", "--", "scripts/*.py"], cwd=project,
        capture_output=True, encoding="utf-8", check=False)

    assert done.returncode == 1
    said = "\n".join(line for line in done.stdout.splitlines() if "new error" in line
                     and not line.startswith("mypy ratchet"))
    assert sorted(text.splitlines()[0] for text in before) == sorted(said.splitlines())
