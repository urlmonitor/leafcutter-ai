"""
MODULE: unit_tests/build_orchestration/_tq700f1_support.py
GOAL: Shared fixtures for the TQ-700f-1 family tests (red gate judging the
      test-run step's answer).
BUSINESS CONTEXT: The gate must take every Python covering-test result from the
      shared step's one JSON answer. These helpers build real git clones with
      real covering tests, run the real step and the real gate, and spy (with
      pass-through) on the gate's call of the step so a test can compare the
      verdict with the very answer the gate judged.
ARCHITECTURE: Test-support only (no tests collected). Fixture test files are
      real .py files written through the same textwrap path the existing
      fast-lane tests use; nothing about subprocess outcomes is mocked.
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import patch

from unit_tests.build_orchestration._fast_lane_test_support import _make_git_worktree, _write

AC = "FX-100a-1"
_REPO = Path(__file__).resolve().parent.parent.parent
_SOURCE_SCRIPTS = _REPO / "scripts"
_BO_DIR = _SOURCE_SCRIPTS / "build_orchestration"


def deployed_scripts(layout) -> Path:
    """The scripts directory of the shared deployed reference layout."""
    return Path(layout) / ".leafcutter" / "scripts"


def covering_test(name: str, body: str, *, header: str = "", decorator: str = "") -> str:
    """Source of one covering test file for AC ``FX-100a-1`` (tag via f-string)."""
    inner = textwrap.indent(textwrap.dedent(body).strip("\n"), "    ")
    return (
        f"{textwrap.dedent(header)}\n"
        f"{decorator}\n"
        f"def {name}():\n"
        f"    # covers: {AC}\n"
        f"{inner}\n"
    )


def red_file(name: str = "test_t_red") -> str:
    """A test that fails on an assertion."""
    return covering_test(name, 'assert 1 == 2, "fails before the work"')


def error_file(name: str) -> str:
    """A test whose file raises ModuleNotFoundError (non-project module) on import."""
    return covering_test(name, "assert mypkg.missing", header="import mypkg.missing")


def green_file(name: str = "test_t_green") -> str:
    """A test that passes."""
    return covering_test(name, "assert 1 == 1")


def make_clone(tmp_path: Path, files: dict[str, str]) -> Path:
    """Clone of a committed origin with *files* (repo-relative) left uncommitted (newly added)."""
    work = _make_git_worktree(tmp_path)
    for rel, content in files.items():
        _write(work / rel, content)
    return work


def _parse_json(raw) -> dict | None:
    """Parse one JSON object from subprocess output (str or bytes), else None."""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else (raw or "")
    try:
        value = json.loads(text.strip())
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def run_step(scripts: Path, work: Path, nodeids: list[str]) -> dict:
    """Run the real test-run step as a command for *nodeids*; return its one JSON answer."""
    result = subprocess.run(
        [sys.executable, str(scripts / "ac_store" / "run_tests.py"),
         "--test-root", str(work), "--paths", *nodeids],
        capture_output=True, text=True, timeout=120,
    )
    answer = _parse_json(result.stdout)
    assert answer is not None, f"step printed no single JSON object: {result.stdout!r} / {result.stderr!r}"
    return answer


def run_gate_cli(scripts: Path, work: Path, env: dict | None = None) -> tuple[int, dict, str]:
    """Run ``fast_lane.py verify_red_baseline`` as a subprocess; return (rc, verdict, stderr)."""
    import os

    result = subprocess.run(
        [sys.executable, str(scripts / "build_orchestration" / "fast_lane.py"),
         "verify_red_baseline", "--ac-ids", AC, "--test-root", str(work)],
        capture_output=True, text=True, timeout=180, env={**os.environ, **(env or {})},
    )
    verdict = _parse_json(result.stdout)
    assert verdict is not None, f"gate printed no JSON verdict: {result.stdout!r} / {result.stderr!r}"
    return result.returncode, verdict, result.stderr


def spy_gate(work: Path) -> tuple[dict, list[dict]]:
    """Run the source gate in-process; record each call of the step (pass-through).

    Returns ``(verdict, calls)``; each call is ``{"argv": [...], "answer": dict | None}``
    with the answer being the step's real stdout JSON for that call.
    """
    if str(_BO_DIR) not in sys.path:
        sys.path.insert(0, str(_BO_DIR))
    import fast_lane

    real_run = subprocess.run
    calls: list[dict] = []

    def spy(*args, **kwargs):
        argv = args[0] if args else kwargs.get("args")
        result = real_run(*args, **kwargs)
        if isinstance(argv, (list, tuple)) and any("run_tests.py" in str(a) for a in argv):
            calls.append({"argv": [str(a) for a in argv], "answer": _parse_json(result.stdout)})
        return result

    with patch("subprocess.run", new=spy):
        verdict = fast_lane.verify_red_baseline(ac_ids=[AC], test_root=work)
    return verdict, calls


def step_answer(test_root: Path, outcomes: dict, kinds: dict | None = None, run_id: str = "run-fixed-0001") -> dict:
    """A test-run step answer in the step's own shape, for tests that feed the gate one.

    *outcomes* is ``{nodeid: answer outcome}`` (``failed``, ``xfailed``, ``passed``, ``skipped``...)
    and *kinds* ``{nodeid: kind}``; a nodeid may be absolute (it is made relative to *test_root*,
    as the step names tests) or already relative. A test missing from *kinds* gets ``not-run``,
    the step's own kind for a red whose exception could not be read.
    """
    root = Path(test_root).resolve()

    def rel(nodeid: str) -> str:
        path, sep, rest = str(nodeid).partition("::")
        base = Path(path)
        return (base.resolve().relative_to(root).as_posix() if base.is_absolute() else path) + sep + rest

    kinds = {rel(k): v for k, v in (kinds or {}).items()}
    tests = [{"nodeid": rel(n), "outcome": o, "kind": kinds.get(rel(n), "not-run")} for n, o in outcomes.items()]
    return {"run_id": run_id, "outcome": "failed", "reason": None, "interpreter": None, "strict": None, "tests": tests}


def feed_step(test_root: Path, outcomes: dict, kinds: dict | None = None):
    """Patch the gate's one call of the step (``_fl_step._call_step``) to return a fixed answer.

    The adapter (node ids, outcome vocabulary, kinds, restore) stays real; only the subprocess
    that would run pytest is replaced. Use as a context manager; ``.call_count`` counts the asks.
    """
    return patch("_fl_step._call_step", return_value=step_answer(test_root, outcomes, kinds))


def names(entries) -> set[str]:
    """Trailing test function names of verdict/answer entries."""
    return {str(e["nodeid"]).rsplit("::", 1)[-1] for e in entries or []}


def judged_answer(calls: list[dict]) -> dict:
    """The one step answer the gate judged; fail when the gate never asked the step."""
    answers = [c["answer"] for c in calls if c["answer"] is not None]
    assert len(answers) == 1, (
        f"the gate must ask the shared step exactly once and read its JSON answer; "
        f"saw {len(calls)} step call(s), {len(answers)} parsable answer(s)"
    )
    return answers[0]
