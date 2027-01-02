"""Workspaces and the one CLI run of the review-role tests (DK-700a-5).

Every workspace is a real git repository. Records are written by yaml.safe_dump, real ones are
copied from this checkout, and the real diff is a verbatim ``git diff`` of commit 5c45474f1.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

ROOT = st.ROOT
HERE = Path(__file__).resolve().parent
REVIEWER = "pr-reviewer"
BREAKER = "test-breaker"
ROLES = (REVIEWER, BREAKER)
DECISION = "decision.json"
AC_ID = "PLT-100a-1"
TARGET = "src/shop/availability.py"
NEW_FILE = "src/shop/badge.py"
DELETED = "src/shop/legacy.py"
REFRESH = "src/shop/refresh.py"
CRLF = "src/shop/crlf.py"
OTHER = "src/shop/other.py"
UNCHANGED = "src/shop/unrelated.py"
TEST_FILE = "unit_tests/shop/test_refresh.py"
WORK_KEY = "PLT-100a-1"
DROP = "drop the retry_due condition"
ALLOWS = "the gate always allows"
TIMEOUT = "retry on a timeout"
ELSEWHERE = "report an empty list as full"
LATER = "keep the CRLF guard open"
NOTHING = "break the file no entry declares"
CONDITION = "    if refresh_due and retry_due:"

_FILLER = "".join(f"LIMIT_{i:02d} = {i}\n" for i in range(30))
_TAIL = "".join(f"TAIL_{i:02d} = {i}\n" for i in range(25))
_HEAD = '"""Availability."""\n# FAR_UNCHANGED_TOKEN\n'
_DEF = "\n\ndef availability(stock):\n"
BEFORE = f'{_HEAD}{_FILLER}{_DEF}    return "in-stock"  # REMOVED_ONLY_TOKEN\n\n\n{_TAIL}'
AFTER = BEFORE.replace('"in-stock"  # REMOVED_ONLY_TOKEN',
                       '"in-stock" if stock else "notify-me"  # ADDED_TOKEN')


def line_of(text: str, needle: str) -> int:
    """The 1-based number of the one line of ``text`` holding ``needle``."""
    found = [n for n, line in enumerate(text.splitlines(), 1) if needle in line]
    assert len(found) == 1, f"setup: {needle!r} is on lines {found}"
    return found[0]


CHANGED_LINE = line_of(AFTER, "ADDED_TOKEN")


def git(workspace: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                          encoding="utf-8", check=False, timeout=120)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def put_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def commit(workspace: Path, message: str) -> None:
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", message)


def init(workspace: Path) -> None:
    """Commit what the folder holds as the base, level with origin/main."""
    st.put(workspace / ".gitignore", "assignment.json\nresults*/\n__pycache__/\n")
    git(workspace, "init", "-q", "-b", "work")
    for key, value in (("user.email", "review@example.invalid"), ("user.name", "Review"),
                       ("core.autocrlf", "false"), ("core.hooksPath", "no-hooks")):
        git(workspace, "config", key, value)
    commit(workspace, "base")
    git(workspace, "update-ref", "refs/remotes/origin/main", "HEAD")


def _record() -> dict:
    spec = [{"name": "test_refresh_needs_both_flags", "target_dir": "unit_tests/shop/",
             "framework": "pytest", "angle": "discrimination",
             "must_catch": [DROP, ALLOWS, TIMEOUT]}]
    criteria = "Given a plant with no stock,\nThen CRITERION_TOKEN is answered."
    return st.record(AC_ID, "L2", "PLT-100a", st.BA, criteria=criteria, test_spec=spec)


def make_workspace(base: Path, *, changed: bool = True, extra_base: dict | None = None) -> Path:
    """The requirement and its code committed; with ``changed`` an uncommitted change on top:
    one edited, one new untracked, one deleted and one binary file.
    """
    ws = base / "review consumer"
    st.write_record(ws, _record())
    st.put(ws / TARGET, BEFORE)
    st.put(ws / DELETED, "def legacy():\n    return None\n")
    st.put(ws / UNCHANGED, "VALUE = 1\n")
    st.put(ws / OTHER, "def full(items):\n    return len(items) > 9\n")
    st.put(ws / REFRESH, "def refresh_config(refresh_due, retry_due):\n"
                         f"{CONDITION}\n        return _refresh()\n    return None\n\n\n"
                         "def _refresh():\n    return None\n")
    put_bytes(ws / CRLF, b"def guard(x):\r\n    if x:\r\n        return 1\r\n    return 0\r\n")
    st.put(ws / TEST_FILE, "def test_refresh():\n    assert 'TEST_ONLY_TOKEN'\n")
    put_bytes(ws / "src/shop/logo.png", b"\x89PNG\r\n\x00\x01\xff")
    for name, text in (extra_base or {}).items():
        st.put(ws / name, text)
    init(ws)
    if changed:
        st.put(ws / TARGET, AFTER)
        st.put(ws / NEW_FILE, 'def badge():\n    return "UNTRACKED_TOKEN"\n')
        (ws / DELETED).unlink()
        put_bytes(ws / "src/shop/logo.png", b"\x89PNG\r\n\x00\x02\xfe")
    return ws


def owed() -> list[dict]:
    """The shape of the writer's ``list`` step: its ``to_prepare`` items."""
    def item(name: str, files: list[str], scope: str = "declared", **more) -> dict:
        return {"name": name, "files": files, "scope": scope, **more}

    return [item(DROP, [REFRESH]), item(ALLOWS, [REFRESH]), item(TIMEOUT, [REFRESH]),
            item(ELSEWHERE, [OTHER]), item(NOTHING, []),
            item(LATER, [CRLF], "derived", blocking=False, origin="to_run_later")]


def assignment(role: str, **overrides) -> dict:
    """The one assignment contract of a review role; an override of None drops the field."""
    data: dict = {
        "role": role, "goal": "Judge the finished work.",
        "role_policy": {"read_roots": ["docs", "src", "unit_tests", "scripts"],
                        "write_mode": "proposal-only"},
        "limits": {"reads": 60, "tokens": 200000, "seconds": 600},
    }
    if role == REVIEWER:
        data.update(ac=AC_ID, base="HEAD")
    else:
        data.update(work_key=WORK_KEY, requirement_ids=[AC_ID], wrong_versions=owed())
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}


def verdict(**values) -> dict:
    """A conforming review reply: the fast lane's REVIEW_SCHEMA and the list of ``_record()``."""
    data = {"verdict_obtained": True, "high_findings": [], "medium_findings": [],
            "low_suppressed_count": 0, "message": "Read the diff; the change matches.",
            "anomalies": []}
    data.update(values)
    judged = data["verdict_obtained"] is not False
    data.setdefault("checklist", [ticked()] if judged else [])
    return data


def ticked(name: str = "C1", **values) -> dict:
    """One line of the list, met."""
    return {"id": name, "met": True, "where": f"{TARGET}:{CHANGED_LINE}",
            "test": f"{TEST_FILE}::test_refresh", "why": "", **values}


def finding(path: str = TARGET, line: int = CHANGED_LINE) -> str:
    return f"{path}:{line} a stock of None is answered as sold out"


def prepared(name: str, path: str, old: str, new: str) -> dict:
    return {"name": name, "status": "prepared", "reason": None,
            "replacements": [{"path": path, "old": old, "new": new}]}


def unprepared(name: str, reason: str = "the code has no such behaviour") -> dict:
    return {"name": name, "status": "could_not_prepare", "reason": reason, "replacements": []}


def alterations(**values) -> dict:
    """A conforming test-breaker reply answering exactly the names of ``owed()``."""
    data = {"work_key": WORK_KEY, "anomalies": [], "entries": [
        prepared(DROP, REFRESH, CONDITION, "    if refresh_due:"),
        prepared(ALLOWS, REFRESH, CONDITION, "    if True:"),
        unprepared(TIMEOUT),
        prepared(ELSEWHERE, OTHER, "> 9", ">= 0"),
        unprepared(NOTHING, "no file is in scope for this name"),
        prepared(LATER, CRLF, "    if x:\n        return 1", "    if True:\n        return 1"),
    ]}
    data.update(values)
    return data


def good(role: str) -> dict:
    return verdict(high_findings=[finding()]) if role == REVIEWER else alterations()


def cli_run(deployed: Path, ws: Path, data: dict, monkeypatch, capsys, *,
            provider: str = "claude", output: str = "results"):
    """Run cli.main in this process on ``data``; returns (exit code, receipt)."""
    from kernel.standalone_agent import cli

    st.put(ws / "assignment.json", json.dumps(data))
    with monkeypatch.context() as patch:
        patch.chdir(ws)
        capsys.readouterr()
        code = cli.main(["agent", "run", data["role"], "--provider", provider, "--input",
                         "assignment.json", "--output", output], install_root=deployed)
    return code, json.loads(capsys.readouterr().out)


def answer(deployed, ws, data, output, monkeypatch, capsys, *, during=None, out="results"):
    """One run in which the host answers ``output``; returns (code, receipt, host calls)."""
    calls = run.fake_claude(monkeypatch, run.reply(output), during=during)
    code, receipt = cli_run(deployed, ws, data, monkeypatch, capsys, output=out)
    return code, receipt, calls


def decision(ws: Path, out: str = "results") -> dict:
    assert run.published(ws / out) == [DECISION], run.published(ws / out)
    return st.read_json(ws / out / DECISION)


def ready(deployed, ws, role, monkeypatch, capsys) -> None:
    """``role`` completes once here, so an absent or always-refusing role cannot pass."""
    code, receipt, _ = answer(deployed, ws, assignment(role), good(role),
                              monkeypatch, capsys, out="results-ready")
    run.assert_completed(code, receipt)


def patched_versions() -> tuple[str, str]:
    """(before, after) of ``_wvw_reply.py``, read from the verbatim full-context diff."""
    lines = (HERE / "reply_notice.patch").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("@@"))
    body = [line or " " for line in lines[start + 1:]]
    assert not any(line.startswith("@@") for line in body), "setup: one hunk holds the file"
    before = "".join(f"{line[1:]}\n" for line in body if line[0] in " -")
    after = "".join(f"{line[1:]}\n" for line in body if line[0] in " +")
    return before, after


REAL_ID = "TQ-500g-1-xxi"
REAL_RECORD = f"docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/{REAL_ID}.yaml"
SCRIPTS = "scripts/build_orchestration"
REPLY_PY = f"{SCRIPTS}/_wvw_reply.py"
REAL_FILES = (REAL_RECORD, REPLY_PY, f"{SCRIPTS}/_wvw_write.py",
              f"{SCRIPTS}/wrong_version_writer.py",
              "unit_tests/build_orchestration/test_tq500g1xxi_reply_notice.py")


#: The first test of the real covering test file.
REAL_TEST = "test_finish_with_warning_line_prepares_and_judges_like_the_bare_reply"


def real_workspace(base: Path) -> Path:
    """Copies of a real record, its real code and its real covering test, committed."""
    ws = base / "real consumer"
    for relative in REAL_FILES:
        put_bytes(ws / relative, (ROOT / relative).read_bytes())
    init(ws)
    return ws


def writer(ws: Path, command: str, *extra: str, reply: str | None = None) -> dict:
    """The real wrong-version writer CLI over ``ws``."""
    done = subprocess.run(
        [sys.executable, str(ROOT / SCRIPTS / "wrong_version_writer.py"), command, *extra,
         "--ac-ids", REAL_ID, "--ac-root", str(ws / "docs/acceptance-criteria"),
         "--test-root", str(ws), "--base-ref", "HEAD"],
        cwd=ws, input=reply, capture_output=True, encoding="utf-8", timeout=600,
    )
    assert done.returncode == 0, (done.stdout, done.stderr[-3000:])
    return json.loads(done.stdout)
