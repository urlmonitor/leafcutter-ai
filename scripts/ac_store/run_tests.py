#!/usr/bin/env python3
"""
MODULE: scripts/ac_store/run_tests.py
GOAL: The shared test-run step: run pytest strictly for a request and print
    exactly one JSON answer on standard output, exiting by the run's outcome
    (TQ-700e-1, TQ-700g-1, TQ-700g-1-i, TQ-700g-1-ii).
BUSINESS CONTEXT: Every route, gate and helper that runs tests must read one
    answer with one meaning. A run that checked nothing is an error, a run cut
    short is incomplete, and a step that cannot do its job still answers with a
    named reason instead of a traceback or silence.
ARCHITECTURE: Command line ``run_tests.py --test-root DIR [--ac-root DIR]
    [--ac-ids ID ...] [--paths PATH ...] [--budget-seconds N]``; also
    importable (``main``). pytest starts as a subprocess with an argument list
    and no shell, under the project interpreter (project_python), with
    AC_ENFORCE_STRICT=1 and its working directory at the test root. Results come
    from the structured channel written by ``_rt_plugin`` (a private temporary
    copy), never from pytest's printed text; pytest's own streams are captured
    and never forwarded. The run outcome is decided only by
    ``_rt_outcomes.compute_run_outcome``. Diagnostics go to standard error.
    Exit status: 0 passed, 1 failed, 2 error, 3 incomplete.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import _rt_request as rq  # noqa: E402
from _rt_outcomes import EXIT_STATUS, compute_run_outcome  # noqa: E402
from project_python import resolve_for_files  # noqa: E402

logger = logging.getLogger("run_tests")
_PLUGIN_FILES = ("_rt_plugin.py", "_rt_outcomes.py")


def base_answer(run_id: str) -> dict:
    """An answer with every field present, null where not applicable (no subprocess used)."""
    return {
        "run_id": run_id, "scope": None, "collected": 0, "whole_suite": False, "strict": True,
        "interpreter": {"path": sys.executable, "version": platform.python_version()},
        "interpreter_source": "current", "layout": None, "prepared_copy": None,
        "code_root": None, "rootdir": None, "commit": None, "commit_dirty": None,
        "command": None, "budget_seconds": None, "duration_seconds": None, "exit_code": None,
        "outcome": None, "reason": None, "cause": None, "warnings": [], "tests": [],
    }


def _git(root: Path, *args: str) -> str | None:
    """Output of ``git -C root args``, or None when root is not a repository."""
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                              timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("git probe failed in %s: %s", root, exc)
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def _version_of(argv: tuple[str, ...]) -> str | None:
    """Python version of the interpreter command *argv* (None when it cannot be asked)."""
    if argv == (sys.executable,):
        return platform.python_version()
    try:
        proc = subprocess.run([*argv, "-c", "import platform;print(platform.python_version())"],
                              capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("cannot read the version of %s: %s", argv, exc)
        return None
    return proc.stdout.strip() or None


def _read_results(path: Path) -> dict | None:
    """The plugin's result file, or None when it is absent or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("cannot read the structured results %s: %s", path, exc)
        return None


def _missing_requested(paths: list[str], tests: list[dict]) -> list[str]:
    """Requested node ids (those naming ``::``) that no collected test matches."""
    ids = [t["nodeid"] for t in tests]
    missing = []
    for raw in paths:
        req = raw[2:] if raw.startswith("./") else raw
        if "::" in req and not any(i == req or i.startswith((req + "[", req + "::")) for i in ids):
            missing.append(req)
    return missing


def _not_run_entry(nodeid: str) -> dict:
    """The per-test entry for a requested test that was never collected."""
    return {"nodeid": nodeid, "file": nodeid.split("::")[0], "function": None, "case_id": None,
            "outcome": "not-run", "kind": "not-run", "covers": [],
            "message": "the requested test was not collected"}


def _launch(cmd: list[str], env: dict, cwd: Path, budget: float) -> tuple[int | None, bool]:
    """Run pytest; return ``(exit_code, completed)``. Its streams are captured, never shown."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=budget, env=env,
                              cwd=str(cwd), check=False)
    except subprocess.TimeoutExpired:
        logger.warning("pytest did not finish within %.1fs; the run is incomplete", budget)
        return None, False
    except OSError as exc:
        logger.warning("cannot start pytest: %s", exc)
        raise
    return proc.returncode, True


def _prepare_plugin(workdir: Path) -> None:
    """Copy the plugin and its vocabulary into the private directory."""
    for name in _PLUGIN_FILES:
        shutil.copy2(_HERE / name, workdir / name)


def _session(request: rq.Request, selected: list[str], answer: dict) -> tuple[int | None, bool, dict | None]:
    """Start the pytest session for *request*; fill command and interpreter facts."""
    judge = resolve_for_files([request.test_root])
    answer["interpreter"] = {"path": judge.display, "version": _version_of(judge.argv)}
    answer["interpreter_source"] = judge.source
    cmd = [*judge.argv, "-m", "pytest", "-p", "_rt_plugin", "-p", "no:cacheprovider",
           "--tb=short", "-q", *rq.opt_in_args(request, selected), *selected]
    answer["command"] = cmd
    with tempfile.TemporaryDirectory(prefix="rt_step_") as tmp:
        workdir = Path(tmp)
        _prepare_plugin(workdir)
        results_file = workdir / "results.json"
        old = os.environ.get("PYTHONPATH")
        env = {**os.environ, "AC_ENFORCE_STRICT": "1", "RT_RESULTS_FILE": str(results_file),
               "PYTHONPATH": str(workdir) + (os.pathsep + old if old else "")}
        exit_code, completed = _launch(cmd, env, request.test_root, answer["budget_seconds"])
        return exit_code, completed, _read_results(results_file)


def _finish(answer: dict, request: rq.Request, exit_code: int | None, completed: bool,
            results: dict | None) -> None:
    """Fill tests, collected, outcome and reason from the session's end state."""
    tests = list(results["tests"]) if results else []
    missing = _missing_requested(request.paths, tests)
    tests.extend(_not_run_entry(n) for n in missing)
    outcomes = [t["outcome"] for t in tests]
    answer["tests"], answer["exit_code"] = tests, exit_code
    answer["collected"] = results["collected"] if results else 0
    if results:
        answer["scope"] = rq.scope_of(request, results.get("nodeids", []))
    if completed and results is None and exit_code in (0, 1):
        answer["outcome"], answer["reason"] = "error", "results_unavailable"
        return
    answer["outcome"], answer["reason"] = compute_run_outcome(
        outcomes, completed=completed, exit_code=exit_code, collected=answer["collected"],
        missing_requested=bool(missing),
        collection_error=any(t["outcome"] == "error" and t.get("kind") == "not-run" for t in tests))


def execute(request: rq.Request, answer: dict) -> dict:
    """Carry out *request* and return the filled answer."""
    started = time.monotonic()
    selected = rq.selection(request)
    root = request.test_root.resolve()
    answer.update(scope=rq.scope_of(request, []), code_root=str(root), rootdir=str(root),
                  whole_suite=rq.scope_kind(request) == "full",
                  budget_seconds=rq.budget_for(request, rq.sc.file_count(selected)))
    if request.ac_ids and not selected:
        answer["outcome"], answer["reason"] = "error", "empty_selection"
    else:
        commit = _git(root, "rev-parse", "HEAD")
        answer["commit"] = commit
        answer["commit_dirty"] = None if commit is None else bool(_git(root, "status", "--porcelain"))
        _finish(answer, request, *_session(request, selected, answer))
    answer["duration_seconds"] = round(time.monotonic() - started, 3)
    return answer


def failure(base: dict, reason: str, cause: str) -> dict:
    """The answer for a step that could not carry the request out (no session started)."""
    answer = dict(base)
    answer.update(outcome="error", reason=reason, cause=cause, exit_code=None)
    return answer


def emit(answer: dict) -> int:
    """Print the one JSON object and return the exit status for its outcome."""
    try:
        text = json.dumps(answer, default=str)
    except (TypeError, ValueError) as exc:
        logger.warning("answer could not be serialised: %s", exc)
        answer = failure(base_answer(str(answer.get("run_id"))), "step_internal_error",
                         f"the answer could not be serialised: {exc}")
        text = json.dumps(answer)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()
    return EXIT_STATUS[answer["outcome"]]


def main(argv: list[str] | None = None) -> int:
    """Run the step for *argv*; always print one answer and return its exit status."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[run_tests] %(message)s")
    base = base_answer(uuid.uuid4().hex)
    try:
        answer = execute(rq.parse_request(sys.argv[1:] if argv is None else argv), dict(base))
    except rq.RequestError as exc:
        logger.warning("%s: %s", exc.reason, exc.cause)
        answer = failure(base, exc.reason, exc.cause)
    except Exception as exc:  # noqa: BLE001 - last-resort boundary: the step must still answer
        logger.warning("unexpected internal error: %s", exc)
        answer = failure(base, "step_internal_error",
                         f"the step hit an unexpected internal error: {exc}")
    return emit(answer)


if __name__ == "__main__":
    sys.exit(main())
