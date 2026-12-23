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
    [--ac-ids ID ...] [--paths PATH ...] [--budget-seconds N] [--refresh-layout]
    [--compare-base REF | --base-answer FILE]`` (TQ-700b-1/-2: compare current with a base run
    made in a checkout of REF under the workspace's interpreter, or with a recorded one); also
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

import dataclasses
import json
import logging
import os
import platform
import shutil
import signal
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
from _rt_baseline import checkout_base  # noqa: E402
from _rt_compare import compare_runs  # noqa: E402
from _rt_outcomes import (  # noqa: E402
    EXIT_STATUS,
    attach_work_status,
    build_results,
    compute_run_outcome,
    count_outcomes,
    replay_events,
    replay_exc_types,
    rebase_nodeid,
    replay_known,
    replay_tails,
)
import _rt_environment as env  # noqa: E402
from _rt_layout import LayoutVerdict, check_layout  # noqa: E402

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
        "counts": count_outcomes([]),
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


def _not_run_entry(nodeid: str, tests: list[dict] | None = None) -> dict:
    """The per-test entry for a requested test that was never collected (TQ-700a-3, -i).

    When the requested test's file failed to collect, the entry is an error with reason
    collection_error carrying the file's verbatim error message; otherwise it is not-run with
    reason not_collected.
    """
    file = nodeid.split("::")[0]
    entry = {"nodeid": nodeid, "file": file, "function": None, "case_id": None,
             "outcome": "not-run", "kind": "not-run", "reason": "not_collected", "covers": [],
             "message": "the requested test was not collected",
             "traceback_tail": None, "rerun_command": None}
    for test in tests or []:
        if test.get("reason") == "collection_error" and (test["nodeid"] == file or test.get("file") == file):
            entry.update(outcome="error", reason="collection_error", message=test.get("message"))
            break
    return entry


def _split_node_ids(args: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    """Hand pytest whole files and keep the named node ids for the plugin to narrow to.

    A file named by node id only becomes a ``{file: [ids]}`` entry; a file also named whole, or
    lying inside a directory named whole, is left whole and is not handed to pytest a second time.
    pytest never sees a node id it could fail to find (TQ-700a-3).
    """
    whole = [a.rstrip("/") for a in args if "::" not in a]

    def covered(file: str) -> bool:
        return any(w in ("", ".") or file == w or file.startswith(w + "/") for w in whole)

    only: dict[str, list[str]] = {}
    for arg in args:
        if "::" in arg and not covered(arg.split("::")[0]):
            only.setdefault(arg.split("::")[0], []).append(arg)
    out = [*dict.fromkeys(a for a in args if "::" not in a), *only]
    return out, only


def _read_stream(path: Path) -> dict | None:
    """Rebuild the results of a cut-short run from the plugin's event stream (TQ-700e-2).

    Every collected test that never reported is listed as not-run. None when nothing was streamed.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        logger.warning("cannot read the result stream %s: %s", path, exc)
        return None
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except ValueError as exc:  # the last line may be half-written when the process was killed
            logger.warning("ignoring an unreadable stream line: %s", exc)
    if not events:
        return None
    results = build_results(*replay_events(events), include_unreported=True,
                            exc_types=replay_exc_types(events), known=replay_known(events),
                            tails=replay_tails(events))
    results["strict_values"] = [e.get("value") for e in events if e.get("k") == "strict"]
    return results


def _kill_tree(proc: subprocess.Popen) -> None:
    """Stop pytest and every process it started (workers included), then reap it."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        logger.warning("the test process group had already ended")
    except OSError as exc:
        logger.warning("cannot stop the test process tree: %s", exc)
        proc.kill()
    try:
        proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        logger.warning("the stopped test process did not end within 10s")


def _launch(cmd: list[str], env: dict, cwd: Path, budget: float) -> tuple[int | None, bool, str]:
    """Run pytest; return ``(exit_code, completed, output)``. Its streams are captured, never shown.

    pytest leads its own process group so a timeout can stop it and all its workers.
    """
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                env=env, cwd=str(cwd), start_new_session=True)
    except OSError as exc:
        logger.warning("cannot start pytest: %s", exc)
        raise
    try:
        out, err = proc.communicate(timeout=budget)
    except subprocess.TimeoutExpired:
        logger.warning("pytest did not finish within %.1fs; the run is incomplete", budget)
        _kill_tree(proc)
        return None, False, ""
    return proc.returncode, True, f"{out or ''}\n{err or ''}"


def _prepare_plugin(workdir: Path) -> None:
    """Copy the plugin and its vocabulary into the private directory."""
    for name in _PLUGIN_FILES:
        shutil.copy2(_HERE / name, workdir / name)


def _rebase_prefix(root: Path, cwd: Path) -> str:
    """Posix path from the checkout *root* to the directory pytest ran in ("" when not inside it)."""
    rel = Path(os.path.relpath(cwd, root)).as_posix()
    return "" if rel == "." or rel.startswith("..") else rel


def _rebase_results(results: dict, prefix: str) -> dict:
    """Spell every node id and file of *results* relative to the checkout, not to pytest's cwd."""
    if not prefix:
        return results
    tests = [{**t, "nodeid": rebase_nodeid(t["nodeid"], prefix),
              **({"file": rebase_nodeid(t["file"], prefix)} if t.get("file") else {})}
             for t in results["tests"]]
    return {**results, "tests": tests,
            "nodeids": [rebase_nodeid(n, prefix) for n in results.get("nodeids", [])]}


def _session(request: rq.Request, selected: list[str], answer: dict) -> tuple[int | None, bool, dict | None]:
    """Start the pytest session for *request*; fill command, interpreter and rootdir facts."""
    if request.code_root is not None:  # a named altered copy is never judged stale (TQ-700d-4)
        verdict = LayoutVerdict("fresh")
    else:
        verdict = check_layout(request.test_root, request.refresh_layout)  # before any session (TQ-700d-3)
    answer["layout"], answer["prepared_copy"] = verdict.layout, verdict.prepared_copy
    if verdict.reason is not None:
        answer["stale_sources"] = verdict.stale_sources
        answer["refusal"] = (verdict.reason, verdict.cause)
        return None, True, None
    judge, warnings = env.resolve_interpreter(request.interpreter_root or request.test_root)
    answer["interpreter"] = {"path": judge.display, "version": env.version_of(judge.argv)}
    answer["interpreter_source"] = judge.source
    answer["warnings"].extend(warnings)
    refusal = env.unusable_refusal(judge)
    if refusal is not None:  # decided before any test runs (TQ-700d-2)
        answer["refusal"] = refusal
        return None, True, None
    cwd, args = env.anchor(request.test_root, selected)
    answer["rootdir"] = str(cwd)
    answer["selected_rel"] = args
    answer["rebase_prefix"] = _rebase_prefix(request.test_root.resolve(), cwd)
    args, only_ids = _split_node_ids(args)
    cmd = [*judge.argv, "-m", "pytest", "-p", "_rt_plugin", "-p", "no:cacheprovider",
           "--tb=short", "-q", *rq.opt_in_args(request, selected), *args]
    answer["command"] = cmd
    with tempfile.TemporaryDirectory(prefix="rt_step_") as tmp:
        workdir = Path(tmp)
        _prepare_plugin(workdir)
        results_file = workdir / "results.json"
        old = os.environ.get("PYTHONPATH")
        env_vars = {**os.environ, "AC_ENFORCE_STRICT": "1", "RT_RESULTS_FILE": str(results_file),
               "RT_ONLY_IDS": json.dumps(only_ids),
               "PYTHONPATH": str(workdir) + (os.pathsep + old if old else "")}
        if request.code_root is not None:
            env_vars["RT_CODE_ROOT"] = str(request.code_root.resolve())
        exit_code, completed, output = _launch(cmd, env_vars, cwd, answer["budget_seconds"])
        answer["refusal"] = env.import_refusal(request.test_root, judge, output)
        results = _read_results(results_file)
        if results is None and (not completed or exit_code not in (0, 1)):
            results = _read_stream(Path(str(results_file) + ".stream"))
        return exit_code, completed, results


def ac_statuses(request: rq.Request) -> dict[str, str]:
    """AC id -> work_status read from the named store once for this run (TQ-700c-3).

    Empty when no store was named. An unreadable store raises ``ac_store_unreadable``.
    """
    if request.ac_root is None:
        return {}
    rq.check_ac_store(request.ac_root)
    from test_enforcement import build_ac_work_status_cache  # the store's one reader

    return build_ac_work_status_cache(request.ac_root)


def attach_rerun_commands(tests: list[dict], request: rq.Request) -> None:
    """Give each failed or errored entry the argument list that re-runs exactly that test (TQ-700g-2).

    The list invokes this step (never a shell string) with the test root, the store when one was
    named, and the entry's own node id as the only requested path.
    """
    for test in tests:
        if test.get("outcome") not in ("failed", "error") or test.get("reason") == "not_collected":
            continue
        command = [sys.executable, str(Path(__file__).resolve()), "--test-root", str(request.test_root)]
        if request.ac_root is not None:
            command += ["--ac-root", str(request.ac_root)]
        test["rerun_command"] = [*command, "--paths", test["nodeid"]]


def _finish(answer: dict, request: rq.Request, exit_code: int | None, completed: bool,
            results: dict | None) -> None:
    """Fill tests, collected, outcome and reason from the session's end state."""
    refusal = answer.pop("refusal", None)
    prefix = answer.pop("rebase_prefix", "")
    if refusal is not None:  # a refused run judged nothing: no test is reported (TQ-700d-2)
        answer["tests"], answer["exit_code"] = [], exit_code
        answer["outcome"], answer["reason"], answer["cause"] = "error", *refusal
        return
    if results:
        results = _rebase_results(results, prefix)
    tests = list(results["tests"]) if results else []
    # requested paths as seen from the anchored rootdir, then from the checkout
    rebased = [rebase_nodeid(p, prefix) for p in answer.pop("selected_rel", [])]
    wanted = rebased if request.paths else []
    missing = _missing_requested(wanted, tests)
    tests.extend([_not_run_entry(n, tests) for n in missing])
    attach_work_status(tests, ac_statuses(request))
    attach_rerun_commands(tests, request)
    outcomes = [t["outcome"] for t in tests]
    answer["tests"], answer["exit_code"] = tests, exit_code
    answer["counts"] = count_outcomes(outcomes)
    answer["collected"] = results["collected"] if results else 0
    if results:
        answer["scope"] = rq.scope_of(request, results.get("nodeids", []))
    strict, strict_warning = env.strict_verdict(results)
    answer["strict"] = strict
    if not strict:  # the tests saw something other than "1": never report a strict verdict (TQ-700c-1-i)
        answer["warnings"].append(strict_warning)
        answer["outcome"], answer["reason"] = "error", "strict_not_observed"
        return
    if completed and results is None and exit_code in (0, 1):
        answer["outcome"], answer["reason"] = "error", "results_unavailable"
        return
    answer["outcome"], answer["reason"] = compute_run_outcome(
        outcomes, completed=completed, exit_code=exit_code, collected=answer["collected"],
        missing_requested=bool(missing),
        collection_error=any(t["outcome"] == "error" and t.get("reason") == "collection_error" for t in tests))


def execute(request: rq.Request, answer: dict) -> dict:
    """Carry out *request* and return the filled answer."""
    started = time.monotonic()
    selected = rq.selection(request)
    root = request.test_root.resolve()
    named = request.code_root.resolve() if request.code_root is not None else root
    answer.update(scope=rq.scope_of(request, []), code_root=str(named), rootdir=str(root),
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


def _relative_paths(request: rq.Request) -> list[str]:
    """``request.paths`` with each absolute entry re-spelled relative to the test root.

    DECISION HISTORY: TQ-700b-1-iii. The base run executes in a git-archive checkout
    under a temp dir; an absolute ``--paths`` entry would still point into the CURRENT
    tree there, so a regression read as passed / absent_at_base. Both sides are
    resolved (symlinks followed) so symlinked roots such as /tmp match. A ``::node``
    suffix is kept intact; relative entries pass through unchanged; an absolute entry
    outside the test root raises ``request_invalid`` naming the path.
    """
    root = request.test_root.resolve()
    spelled = []
    for entry in request.paths:
        file_part, sep, node = entry.partition("::")
        if not Path(file_part).is_absolute():
            spelled.append(entry)
            continue
        try:
            rel = Path(file_part).resolve().relative_to(root)
        except ValueError:
            raise rq.RequestError(
                "request_invalid",
                f"invalid request: path {file_part} is outside the test root {root}, "
                "so it cannot be compared with the base") from None
        spelled.append(rel.as_posix() + sep + node)
    return spelled


def run_request(request: rq.Request) -> dict:
    """The answer for *request*: one run, or a before-and-after comparison (TQ-700b-1)."""
    if request.compare_base is None and request.base_answer is None:
        return execute(request, base_answer(uuid.uuid4().hex))
    request = dataclasses.replace(request, paths=_relative_paths(request))
    plain = dataclasses.replace(request, compare_base=None, base_answer=None)
    if request.base_answer is not None:  # a recorded base run (TQ-700b-2)
        base_run = rq.load_recorded(request.base_answer)
    else:
        with tempfile.TemporaryDirectory(prefix="rt_base_") as tmp:
            dest = Path(tmp) / "base"
            checkout_base(request.test_root, request.compare_base, dest)
            # the base checkout has no .venv of its own: use the workspace's interpreter
            base_run = execute(dataclasses.replace(plain, test_root=dest, interpreter_root=request.test_root),
                               base_answer(uuid.uuid4().hex))
            # the exported tree has no .git: name the commit of the ref it was exported from (TQ-700b-4)
            base_run["commit"] = _git(request.test_root, "rev-parse", "--verify", request.compare_base + "^{commit}")
            base_run["commit_dirty"] = False
    current_run = execute(plain, base_answer(uuid.uuid4().hex))
    return compare_runs(base_run, current_run)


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
        answer = run_request(rq.parse_request(sys.argv[1:] if argv is None else argv))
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
