"""
MODULE: unit_tests/portability/ge_120e_1/test_ge_120e_1_vi_file_names.py
AC: GE-120e-1-vi — "The commit checks also judge a file whose name holds letters
    outside ASCII, such as über.md"
GOAL: Prove, through the real run_hook.py in a real git repository, that a check
    finds a staged file under its real name whatever letters the name holds, and
    that the runner stages or undoes a check's change to such a file.

HOW: every test copies the shipped checks from templates/ into a repository of
    its own and runs them there as separate processes, with git's own defaults:
    PYTHONUTF8 and every GIT_ name of the caller are taken out of the environment.

FOREIGN ENCODING: _FOREIGN makes the computer's encoding something other than
    UTF-8 on every system. Windows has cp1252 as long as PYTHONUTF8 is off; on
    Linux LC_ALL=C gives ASCII once Python's own switch to UTF-8 is off as well.

DECISION HISTORY:
- 2026-12-30 [python-coder/GE-120e-1-vi]: Created.
"""
# @ac-tag: GE-120e-1-vi

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_TEMPLATES = Path(__file__).resolve().parents[3] / "templates"
_GUARDIAN = ".leafcutter/scripts/commit_guardian"
_RUN_HOOK = f"{_GUARDIAN}/run_hook.py"
_TIMEOUT_SECONDS = 120
_FOREIGN = {"PYTHONUTF8": "0"}
if os.name != "nt":
    _FOREIGN |= {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
_STEMS = ["plain", "\u00fcber"]
_CHANGING_CHECK = """
import pathlib
for path in pathlib.Path("docs").glob("*.md"):
    with path.open("a", encoding="utf-8", newline="\\n") as handle:
        handle.write("fixed\\n")
"""
_SHOWING_CHECK = """
import os, subprocess
for key in ("leafcutter.kept", "core.quotepath"):
    subprocess.run(["git", "config", "--get", key], check=False)
print("utf8", os.environ["PYTHONUTF8"], "count", os.environ["GIT_CONFIG_COUNT"])
"""


def _run(repo: Path, *command: str, **extra: str) -> subprocess.CompletedProcess[str]:
    """Run a command in the repository with git's and Python's own defaults plus ``extra``."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8" and not k.startswith("GIT_")}
    return subprocess.run(
        command, cwd=repo, env=env | extra, capture_output=True, encoding="utf-8", errors="replace",
        timeout=_TIMEOUT_SECONDS, check=False,
    )


def _git(repo: Path, *args: str) -> str:
    """Run git, which must succeed, and return its output."""
    done = _run(repo, "git", *args)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _check(repo: Path, script: str, **extra: str) -> tuple[int, str]:
    """Run one check the way a commit does, through run_hook.py."""
    done = _run(repo, sys.executable, _RUN_HOOK, f"{_GUARDIAN}/{script}", **extra)
    return done.returncode, done.stdout + done.stderr


def _stage(repo: Path, name: str, content: bytes) -> Path:
    """Write a file and stage it."""
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    _git(repo, "add", "--", name)
    return path


def _stage_bad_name(repo: Path) -> None:
    """Stage ``docs/<0xFC>ber.md``, a name Linux allows and that is not UTF-8.

    Only the index gets it, as Windows cannot write such a file; git is told
    not to look for the file, so an unchanged entry is not in ``git status``.
    """
    blob = _git(repo, "hash-object", "-w", ".gitignore").strip()
    for option, entry in (
        ("--index-info", f"100644 {blob}\t".encode() + b"docs/\xfcber.md\0"),
        ("--stdin", b"docs/\xfcber.md\0"),
    ):
        command = ["git", "update-index", *(["--skip-worktree"] if option == "--stdin" else []), "-z", option]
        subprocess.run(command, cwd=repo, input=entry, check=True)


def _drop_bad_name(repo: Path) -> str:
    """Commit the bad name, then a commit without it; return the first commit."""
    _stage_bad_name(repo)
    _git(repo, "commit", "-q", "-m", "with the name")
    _git(repo, "branch", "-M", "main")
    _git(repo, "checkout", "-q", "-b", "later")
    _git(repo, "rm", "-q", "-r", "--sparse", "--cached", "docs")
    _git(repo, "commit", "-q", "-m", "without the name")
    return _git(repo, "rev-parse", "main").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repository without a commit that holds the shipped checks, untracked and ignored."""
    skip = shutil.ignore_patterns("__pycache__")
    for part in ("scripts/commit_guardian", "skills/security-scanner"):
        shutil.copytree(_TEMPLATES / part, tmp_path / ".leafcutter" / part, ignore=skip)
    _git(tmp_path, "init", "-q")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
        _git(tmp_path, "config", key, value)
    _stage(tmp_path, ".gitignore", b".leafcutter/\n")
    return tmp_path


@pytest.mark.parametrize("stem", _STEMS)
def test_a_key_in_a_file_with_a_name_outside_ascii_refuses_the_commit(repo: Path, stem: str) -> None:
    # covers: GE-120e-1-vi
    # angle: reachability
    """A real ``git commit`` with the installed hook refuses the key and names the file."""
    config = (
        "repos:\n  - repo: local\n    hooks:\n      - id: check-secrets\n        name: Secrets\n"
        f"        entry: python {_RUN_HOOK} {_GUARDIAN}/check_secrets.py\n"
        "        language: system\n        pass_filenames: false\n        always_run: true\n"
    )
    _stage(repo, ".pre-commit-config.yaml", config.encode())
    installed = _run(repo, "pre-commit", "install")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    _stage(repo, f"{stem}.md", ("key = AKIA" + "QWERTYUIOPASDFGH\n").encode())

    commit = _run(repo, "git", "commit", "-m", "add a note")

    output = commit.stdout + commit.stderr
    assert commit.returncode != 0, output
    assert _run(repo, "git", "rev-parse", "--verify", "HEAD").returncode != 0, "the key was committed"
    assert f"{stem}.md" in output


@pytest.mark.parametrize("stem", _STEMS)
def test_the_doc_length_check_finds_a_file_with_a_name_outside_ascii(repo: Path, stem: str) -> None:
    # covers: GE-120e-1-vi
    # angle: criterion
    """Another check finds the file too, also where the computer's encoding is not UTF-8."""
    _stage(repo, f"docs/{stem}.md", b"# T\n" + b"line of text\n\n" * 900)

    code, output = _check(repo, "check_doc_length.py", **_FOREIGN)

    assert code == 1, output
    assert "Traceback" not in output
    assert f"docs/{stem}.md" in output


@pytest.mark.parametrize("extra", [{}, _FOREIGN], ids=["defaults", "foreign"])
@pytest.mark.parametrize("stem", [*_STEMS, "with space"])
@pytest.mark.parametrize(
    ("script", "expected"), [("transform_fixture.py", b"text\nfixed\n"), ("check_fixture.py", b"text\n")]
)
def test_a_checks_change_to_such_a_file_is_staged_or_undone(
    repo: Path, script: str, expected: bytes, stem: str, extra: dict[str, str]
) -> None:
    # covers: GE-120e-1-vi
    # angle: discrimination
    """A fixing check's change is staged and a judging check's change is undone."""
    (repo / _GUARDIAN / script).write_text(_CHANGING_CHECK, encoding="utf-8")
    path = _stage(repo, f"docs/{stem}.md", b"text\n")

    code, output = _check(repo, script, **extra)

    assert code == 0, output
    assert path.read_bytes() == expected
    assert _git(repo, "show", f":docs/{stem}.md").encode() == expected


def test_a_change_to_a_renamed_file_is_undone(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """git lists a rename as two names; the new one is restored, and so is the file listed after it."""
    (repo / _GUARDIAN / "check_fixture.py").write_text(_CHANGING_CHECK, encoding="utf-8")
    _stage(repo, "docs/old.md", b"text\n")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "mv", "docs/old.md", "docs/\u00fcber.md")
    _stage(repo, "docs/\u00fczweite.md", b"more\n")

    code, output = _check(repo, "check_fixture.py")

    assert code == 0, output
    assert (repo / "docs/\u00fcber.md").read_bytes() == b"text\n"
    assert (repo / "docs/\u00fczweite.md").read_bytes() == b"more\n"


def test_git_settings_of_the_caller_still_reach_the_checks(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """The new git setting is added after the caller's; the caller's Python setting gives way."""
    (repo / _GUARDIAN / "check_shows.py").write_text(_SHOWING_CHECK, encoding="utf-8")
    caller = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "leafcutter.kept", "GIT_CONFIG_VALUE_0": "yes"}

    code, output = _check(repo, "check_shows.py", PYTHONUTF8="0", **caller)

    assert code == 0, output
    assert output.split() == ["yes", "false", "utf8", "1", "count", "2"]


def test_a_count_of_the_caller_that_is_no_number_is_left_alone(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """The runner neither repairs nor trips over a count git itself refuses."""
    (repo / _GUARDIAN / "check_shows.py").write_text(_SHOWING_CHECK, encoding="utf-8")

    code, output = _check(repo, "check_shows.py", GIT_CONFIG_COUNT="many")

    assert code == 0, output
    assert "utf8 1 count many" in output


def test_a_deleted_record_that_is_not_utf8_is_still_judged(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """The deleted record is read from git; a strict read let its deletion through."""
    store = "docs/acceptance-criteria/x"
    _stage(repo, f"{store}/XX-100.yaml", b"id: XX-100\ntitle: caf\xe9\nac_kind: pattern\n")
    _stage(repo, f"{store}/XX-200.yaml", b"id: XX-200\nstatus: active\nimplements_pattern: XX-100\n")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "rm", "-q", f"{store}/XX-100.yaml")

    code, output = _check(repo, "check_ac_pattern_refs.py")

    assert code == 1, output
    assert "Cannot delete 'XX-100'" in output


def test_a_compose_file_that_is_not_utf8_is_still_judged(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """The check names the undocumented setting instead of ending in a traceback."""
    _stage(repo, "docker-compose.yml", b"# caf\xe9\nservices:\n  a:\n    mem_limit: 5g\n")

    code, output = _check(repo, "check_infra_docs.py")

    assert code == 1, output
    assert "docker-compose.yml:4" in output


@pytest.mark.parametrize("state", ["staged", "tracked", "deleted"])
def test_a_name_that_is_not_utf8_does_not_blind_a_check(repo: Path, state: str) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """Such a name stays quoted; read bare, it ended a check with a pass or a crash. The runner says so."""
    _stage_bad_name(repo)
    if state != "staged":
        _git(repo, "commit", "-q", "-m", "base")
        assert not _git(repo, "status", "--porcelain")
    if state == "deleted":
        _git(repo, "rm", "-q", "-r", "--sparse", "--cached", "docs")
    _stage(repo, "docs/acceptance-criteria/x/XX-100.yaml", b"id: XX-100\ntitle: t\n")

    code, output = _check(repo, "check_ac_schema.py")
    density_code, density = _check(repo, "check_folder_density.py")

    assert code == 1, output
    assert "XX-100.yaml" in output
    assert density_code == 0, density
    notes = [line for line in output.splitlines() if "names outside ASCII are not checked" in line]
    assert len(notes) == 1, output
    assert "'docs/\\xfcber.md'" in notes[0]


def test_no_note_is_printed_while_every_name_is_utf8(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """The note is for the exception only."""
    _stage(repo, "docs/\u00fcber.md", b"text\n")

    assert "not checked" not in _check(repo, "check_ac_schema.py")[1]


def test_a_merge_with_a_side_that_still_has_such_a_name_is_judged(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """The name stands in the other parent only, where the runner does not look."""
    other = _drop_bad_name(repo)
    _stage(repo, "docs/new.md", b"text\n")
    (repo / ".git" / "MERGE_HEAD").write_text(f"{other}\n", encoding="utf-8")

    code, output = _check(repo, "check_folder_density.py")

    assert code == 0, output
    assert "Traceback" not in output


def test_a_branch_whose_base_still_has_such_a_name_is_judged(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """The name stands in the base branch only; the check compares the branch with it."""
    _drop_bad_name(repo)
    ticket = (
        b"---\ntitle: t\nstatus: done\nagents:\n  commit: signed_off\nfiles_touched:\n  - src/a.py\n---\nx\n"
    )
    _stage(repo, "tickets/00_inbox/T1.md", ticket)
    switch = b'{"files_touched_reconciliation": {"enabled": true, "strict": true}}'
    _stage(repo, "scripts/commit_guardian/commit_guardian.json", switch)
    _stage(repo, "src/undeclared.py", b"x = 1\n")

    code, output = _check(repo, "hooks/check_files_touched_reconciliation.py")

    assert code == 1, output
    assert "src/undeclared.py" in output


@pytest.mark.parametrize("script", ["transform_fixture.py", "check_fixture.py"])
def test_a_name_with_brackets_is_no_pattern_for_other_files(repo: Path, script: str) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """``docs/my [ab].md`` is one file; private work in ``docs/my b.md`` is neither staged nor undone."""
    source = 'open("docs/my [ab].md", "a", newline="\\n").write("fixed\\n")\n'
    (repo / _GUARDIAN / script).write_text(source, encoding="utf-8")
    changed = _stage(repo, "docs/my [ab].md", b"text\n")
    neighbour = _stage(repo, "docs/my b.md", b"old\n")
    neighbour.write_bytes(b"private\n")

    code, output = _check(repo, script)

    assert code == 0, output
    assert changed.read_bytes() == (b"text\nfixed\n" if script.startswith("transform") else b"text\n")
    assert neighbour.read_bytes() == b"private\n"
    assert _git(repo, "show", ":docs/my b.md") == "old\n"


def test_the_old_name_of_a_rename_is_no_entry_of_its_own(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: boundary
    """``README.md`` read as an entry would be another rename and give a file ``DME.md``."""
    code = (
        f"import sys; sys.path.insert(0, {_GUARDIAN!r}); import run_hook; "
        "print(run_hook._status_snapshot(b'R  docs/new.md\\0README.md\\0 M a.md\\0'))"
    )

    done = _run(repo, sys.executable, "-c", code)

    assert done.stdout.strip() == str({"docs/new.md": "R ", "a.md": " M"}), done.stderr


def test_a_file_that_is_not_utf8_does_not_stop_the_presence_only_check(repo: Path) -> None:
    # covers: GE-120e-1-vi
    # angle: failure
    """The planted presence-only test is still refused beside a staged file in another encoding."""
    source = "templates/scripts/commit_guardian/a.py"
    planted = [
        "from pathlib import Path",
        "def test_word():",
        f'    content = Path("{source}").read_text()',
        # presence-only: text the test plants in its own repository
        '    assert "word(" in content',
    ]
    _stage(repo, "docs/old.md", b"caf\xe9 \x9d\n")
    _stage(repo, source, b"def word():\n    return 1\n")
    _stage(repo, "unit_tests/test_a.py", "\n".join([*planted, ""]).encode())

    code, output = _check(repo, "check_presence_only_assertions.py")

    assert code == 1, output
    assert "unit_tests/test_a.py" in output
