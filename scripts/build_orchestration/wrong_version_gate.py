"""
MODULE: scripts/build_orchestration/wrong_version_gate.py
GOAL: The one command a build route runs before it commits to make the wrong-version runs:
    ``finish`` runs the writer's ``write`` step on the test-breaker reply (stdin or a file), then, only
    when the writer did not stop, the runner's ``run`` step with the manifest the writer made, then the
    writer's ``pin`` step on the runner's JSON.
BUSINESS CONTEXT: TQ-500g-1-v. One executor dispatch and one fail-closed parse in each route,
    and the decision "the writer stopped, so the runner must not run without a manifest" stays
    here, in Python. The wrapper holds no rule of its own: every verdict is the shared
    runner's JSON, every writer outcome is the writer's JSON, both printed verbatim.
ARCHITECTURE: Public module with its own CLI. Calls ``wrong_version_writer.py write`` and
    ``wrong_version_runner.py run`` through their CLIs (subprocess, one JSON object each on
    stdout, their stderr passed through) and prints exactly one object
    ``{gate_passed, stopped_at: null|"sweep"|"write"|"pin", sweep, writer, verdict, pins}``
    TQ-500g-1-xxviii: the first stderr line and the answer's ``statement`` say that the step runs
    deliberately weakened copies of the code (``--statement`` accepts that text only and changes nothing);
    ``prepared_versions`` names them and ``kept`` ``{reply, versions, error}`` says where the reply and they can be read,
    or why they could not be kept (the gate then does not pass).
    (``pins`` is the writer's pin-step JSON, null when the pin step did not run; TQ-500g-1-xi: a failed pin
    write fails the gate). Exit 0 if and only if
    ``gate_passed``. One overall time limit (``--limit-seconds``, TQ-500g-1-xxiv) covers all steps: each
    gets the same deadline (``_wvg_limits``) and runs through the guard (``_wvg_tree``); a watchdog thread
    answers when a step is still silent 20 seconds after it. The answer adds ``outcome`` ('passed',
    'timed_out' or 'refused'), ``limit_seconds`` and ``timed_out``. Same ids, AC root, test root and base ref go to both steps. Logging goes
    to stderr only. Never uses git stash.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

STATEMENT = "runs deliberately weakened copies of the code, to test the tests"
if __name__ == "__main__":  # before the sibling imports, whose compile warnings would else be the first line
    print(f"wrong-version gate: {STATEMENT}", file=sys.stderr, flush=True)

import _wvg_guard as guard  # noqa: E402
import _wvg_limits as limits  # noqa: E402
import _wvg_progress as progress  # noqa: E402
import _wvg_rounds as rounds  # noqa: E402
import _wvg_tree as tree  # noqa: E402
import gate_verdict_records as gvr  # noqa: E402

_LOG = logging.getLogger("wrong_version_gate")
_HERE = Path(__file__).resolve().parent
_STOP_AFTER_SECONDS = 20  # after the deadline, the time a step has to stop by itself and report
_ANSWER = threading.Lock()  # held by whoever prints the one answer
_DATABASE_NOTE = "the test database may still hold the wrong version"
_PIN_STEP = "recording of the proven replacements"
_STOPPED_AT = {"sweep": "sweep", "preparation": "write", _PIN_STEP: "pin"}  # any other step: null


@dataclass
class _Overall:
    """The one overall limit of this finish step and what has been learnt so far."""

    seconds: int
    deadline: float
    state: Path
    step: str = "sweep"
    sweep: dict | None = None
    writer: dict | None = None
    verdict: dict | None = None
    record: tuple[Path, str] | None = None  # (test root, ticket key) whose verdict record the run writes
    kept: dict = field(default_factory=lambda: {"reply": None, "versions": None, "error": None})
    prepared: list = field(default_factory=list)  # the prepared wrong versions, without their text


_OVERALL: list[_Overall] = []


def _overall(seconds: int) -> _Overall:
    """Start the clock of one finish step."""
    fd, path = tempfile.mkstemp(prefix="leafcutter_wvg_state_", suffix=".json")
    os.close(fd)
    _OVERALL[:] = [_Overall(seconds, time.time() + seconds, Path(path))]
    return _OVERALL[0]


def _discard_state(path: Path) -> None:
    """Remove the state file, with any half-written copy a stopped process left beside it."""
    try:
        for left in [path, *path.parent.glob(f"{path.name}.*.part")]:
            left.unlink(missing_ok=True)
    except OSError as exc:
        _LOG.warning("the gate's state file could not be removed: %s", exc)


def _end_clock() -> None:
    """Forget the finished step's clock and results."""
    if _OVERALL:
        _discard_state(_OVERALL[0].state)
        _OVERALL.clear()


def _record_of(args: argparse.Namespace) -> tuple[Path, str] | None:
    """Where the verdict record of this run is written, or ``None`` when none is."""
    if args.record is None or not gvr.valid_key(args.record):
        return None
    return Path(args.test_root), args.record


def _parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(description="Wrong-version gate wrapper (TQ-500g-1-v)")
    step = parser.add_subparsers(dest="command", required=True).add_parser("finish", help="write, then run")
    step.add_argument("--work-key", required=True)
    step.add_argument("--reply", required=True, help="path of the raw reply, or - for stdin")
    step.add_argument("--ac-ids", default="")
    step.add_argument("--ac-root", required=True)
    step.add_argument("--test-root", required=True)
    step.add_argument("--base-ref", default="HEAD")
    step.add_argument("--record", default=None, help="Ticket key; passed to the runner, which writes the record.")
    step.add_argument("--limit-seconds", type=int, default=limits.DEFAULT_LIMIT_SECONDS,
                      help="overall time limit of this command; a caller that waits must wait longer")
    step.add_argument("--statement", choices=[STATEMENT], default=None,
                      help="says in the command line what this step does; only this text, and it changes nothing")
    return parser


def _call(script: str, args: list[str], stdin: bytes | None) -> tuple[dict | None, int]:
    """Run one sibling CLI; return ``(its JSON object or None, exit code)``."""
    overall = _OVERALL[0]
    env = dict(os.environ, **{limits.DEADLINE_ENV: str(overall.deadline), limits.STATE_ENV: str(overall.state)})
    if script == "consumer_sweep.py":
        env["PYTHONUTF8"] = "1"  # only the sweep needs it
    limits.write_state(overall.state, {"step": overall.step})
    wait = max(overall.deadline - time.time(), 0) + _STOP_AFTER_SECONDS + 10  # the watchdog acts first
    try:
        proc = tree.run([sys.executable, str(_HERE / script), *args], input=stdin, stdout=subprocess.PIPE,
                        env=env, timeout=wait)
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.warning("%s could not run: %s", script, exc)
        return None, 1
    try:
        parsed = json.loads(proc.stdout.decode("utf-8").strip())
    except ValueError:
        _LOG.warning("%s printed no parseable JSON (exit %s)", script, proc.returncode)
        return None, proc.returncode
    return (parsed if isinstance(parsed, dict) else None), proc.returncode


def _shape(gate_passed: bool, stopped_at: str | None, writer: dict | None, verdict: dict | None,
           sweep: dict | None = None, pins: dict | None = None, timed_out: dict | None = None) -> dict:
    """Return the one JSON object this command prints (fixed key order)."""
    overall = _OVERALL[0] if _OVERALL else None
    return {"gate_passed": gate_passed, "stopped_at": stopped_at, "sweep": sweep, "writer": writer, "verdict": verdict,
            "pins": pins, "outcome": "timed_out" if timed_out else "passed" if gate_passed else "refused",
            "limit_seconds": overall.seconds if overall else limits.DEFAULT_LIMIT_SECONDS, "timed_out": timed_out,
            "statement": STATEMENT, "prepared_versions": overall.prepared if overall else [],
            "kept": overall.kept if overall else {"reply": None, "versions": None, "error": None}}


def _facts_now(overall: _Overall) -> dict:
    """The ``timed_out`` object for the step now running, from the facts it last recorded."""
    state = limits.read_state(overall.state)
    facts = limits.timed_out_facts({"step": overall.step, **state})
    if overall.verdict:  # the runner has reported: its rows are the decided ones, whatever step is cut
        facts["rows"] = list(overall.verdict.get("results") or [])
    return {**facts, "note": _DATABASE_NOTE} if state.get("database") else facts


def _timed_out(result: dict | None) -> dict | None:
    """The ``timed_out`` object when the step just run reached the overall limit, else ``None``."""
    overall = _OVERALL[0]
    if result and result.get("timed_out"):
        return result["timed_out"]
    return _facts_now(overall) if time.time() >= overall.deadline - 0.5 else None


def _stop_answer(stopped_at: str | None, timed_out: dict, pins: dict | None = None) -> dict:
    """The answer of a finish step the overall limit ended."""
    overall = _OVERALL[0]
    if overall.record and gvr.remove_record(*overall.record, "wrong_version"):  # never readable as passed
        _LOG.warning("the verdict record of %s could not be removed", overall.record[1])
    _LOG.warning("the gate timed out after %s s in the step '%s'", overall.seconds, timed_out["step"])
    return _shape(False, stopped_at, overall.writer, overall.verdict, overall.sweep, pins, timed_out)


def _watchdog(overall: _Overall, done: threading.Event) -> None:
    """Answer for a step that is still silent after the deadline, having stopped its process tree."""
    if done.wait(max(overall.deadline + _STOP_AFTER_SECONDS - time.time(), 0)) or not _ANSWER.acquire(blocking=False):
        return
    if done.is_set():  # the answer was printed between the wait and the lock
        _ANSWER.release()
        return
    try:
        print(json.dumps(_watchdog_answer(overall)), flush=True)
    finally:  # also after a failure here: the main thread waits for the lock
        _discard_state(overall.state)
        os._exit(1)  # the main thread may be stuck; it must not print a second answer


def _watchdog_answer(overall: _Overall) -> dict:
    """Stop the silent step and build its answer; a failure on the way still gives a timed-out answer."""
    stopped_at = _STOPPED_AT.get(overall.step)
    facts = limits.timed_out_facts({"step": overall.step})
    try:
        facts = _facts_now(overall)  # read before the stop, while the step's facts are the current ones
        tree.stop_all()  # before the record is removed: a running step could write it again
    except Exception as exc:  # noqa: BLE001 -- an answer is owed whatever failed
        _LOG.warning("the silent step could not be read or stopped: %s", exc)
    try:
        return _stop_answer(stopped_at, facts)
    except Exception as exc:  # noqa: BLE001 -- an answer is owed whatever failed
        _LOG.warning("the timed-out answer could not be completed: %s", exc)
        return _shape(False, stopped_at, None, None, timed_out=facts)


def _ok(result: dict | None, code: int, key: str) -> bool:
    """True when a sibling CLI exited 0 and its JSON object holds ``key: true``."""
    return result is not None and code == 0 and result.get(key) is True


def _record_proven(args: argparse.Namespace, manifest: str, verdict: dict) -> tuple[dict | None, int]:
    """Run the writer's pin step on *verdict* as the announced recording step; return its result and exit code."""
    pin_args = ["pin", "--work-key", args.work_key, "--manifest", manifest, "--test-root", args.test_root]
    _OVERALL[0].step = _PIN_STEP
    with progress.step(_OVERALL[0].step, limit=_OVERALL[0].seconds):
        return _call("wrong_version_writer.py", pin_args, json.dumps(verdict).encode("utf-8"))


def _read_reply(path: Path) -> bytes:
    """Return the reply file's bytes (read only); a path that cannot be read is refused by name."""
    try:
        return path.read_bytes()
    except OSError as exc:
        msg = f"the reply file {path.as_posix()} cannot be read: {exc.strerror}"
        raise ValueError(msg) from exc


def _cannot_keep(what: str, exc: Exception) -> None:
    """Say on stderr and in the answer (``kept.error``) why *what* could not be kept."""
    reason = f"{what} could not be kept: {exc}"
    _LOG.warning("%s", reason)
    _OVERALL[0].kept["error"] = reason


def _keep_reply(args: argparse.Namespace, reply: bytes) -> None:
    """Keep the reply as received, before anything judges it; an unwritable place refuses the work."""
    try:
        _OVERALL[0].kept["reply"] = str(rounds.keep_reply(Path(args.test_root), args.work_key, reply))
    except ValueError as exc:  # no place for it: the steps still judge the work, which cannot pass
        _cannot_keep("the reply", exc)
    except OSError as exc:
        _cannot_keep("the reply", exc)
        raise


def _keep_versions(manifest: str) -> None:
    """Name the prepared versions in the answer, then keep them beside the kept reply."""
    overall = _OVERALL[0]
    try:
        overall.prepared = rounds.prepared_versions(manifest)  # named even when the copy fails
        if overall.prepared and overall.kept["reply"]:
            overall.kept["versions"] = str(rounds.keep_versions(Path(overall.kept["reply"]).parent, manifest))
    except (OSError, ValueError, KeyError) as exc:
        _cannot_keep("the prepared versions", exc)


def finish(args: argparse.Namespace, reply: bytes | Path) -> dict:
    """Run the sweep check (TQ-500g-3-i), then the writer's write step on *reply*, then the runner's run step on its manifest.

    Args:
        args: The parsed ``finish`` flags.
        reply: The raw test-breaker reply, byte for byte (empty when nothing was owed), or the
            file holding it.

    Returns:
        The object to print; ``gate_passed`` is true only when the runner ran and passed.

    Raises:
        ValueError: When the reply file cannot be read.
    """
    owned = not _OVERALL  # main() starts and ends the clock itself; a direct call gets its own
    try:
        return _steps(args, reply)
    finally:
        if owned:
            _end_clock()


def _steps(args: argparse.Namespace, reply: bytes | Path) -> dict:
    """The steps of :func:`finish`, under the clock already running or one started here."""
    refused = args.record is not None and (
        not gvr.valid_key(args.record) or gvr.remove_record(Path(args.test_root), args.record, "wrong_version")
    )
    if isinstance(reply, Path):  # after the record removal: a refused path leaves no earlier record behind
        reply = _read_reply(reply)
    overall = _OVERALL[0] if _OVERALL else _overall(getattr(args, "limit_seconds", limits.DEFAULT_LIMIT_SECONDS))
    overall.record = _record_of(args)
    _keep_reply(args, reply)
    if refused:
        return _shape(False, None, None, None)
    base_ref = args.base_ref or "HEAD"
    sweep, sweep_code = _call("consumer_sweep.py", ["check", "--test-root", args.test_root, "--base-ref", base_ref], None)
    overall.sweep = sweep
    cut = _timed_out(sweep)
    if cut:
        return _stop_answer("sweep", cut)
    if not _ok(sweep, sweep_code, "passed"):
        return _shape(False, "sweep", None, None, sweep)
    common = ["--ac-root", args.ac_root, "--test-root", args.test_root, "--base-ref", base_ref]
    if args.ac_ids:
        common = ["--ac-ids", args.ac_ids, *common]
    overall.step = "preparation"
    with progress.step(overall.step, limit=overall.seconds):
        writer, code = _call("wrong_version_writer.py", ["write", "--work-key", args.work_key, "--reply", "-", *common], reply)
    overall.writer = writer
    named = writer.get("manifest_path") if writer else None
    manifest = named if isinstance(named, str) else ""
    written = _ok(writer, code, "written") and bool(manifest)
    if written:
        _keep_versions(manifest)  # before the time check: a step cut later still leaves them to read
    cut = _timed_out(None)
    if cut:
        return _stop_answer("write", cut)
    if not written or overall.kept["error"]:  # versions nobody can read are not run
        return _shape(False, "write", writer, None, sweep)
    return _run_and_pin(args, common, manifest)


def _run_and_pin(args: argparse.Namespace, common: list[str], manifest: str) -> dict:
    """Run the runner on *manifest*, then the writer's pin step on its verdict."""
    overall = _OVERALL[0]
    overall.step = "wrong-version runs"
    extra = ["--record", args.record] if args.record is not None else []
    verdict, run_code = _call("wrong_version_runner.py", ["run", *common, "--alterations", manifest, *extra], None)
    overall.verdict = verdict
    cut = _timed_out(verdict)
    if cut:
        return _stop_answer(None, cut)
    passed = _ok(verdict, run_code, "gate_passed")
    if verdict is None:
        return _shape(passed, None, overall.writer, verdict, overall.sweep)
    pins, pin_code = _record_proven(args, manifest, verdict)
    cut = _timed_out(None)
    if cut:
        return _stop_answer("pin", cut, pins)
    if pin_code != 0 or pins is None:  # bookkeeping the next run relies on is fail-closed, never only a warning
        return _shape(False, "pin", overall.writer, verdict, overall.sweep, pins)
    return _shape(passed, None, overall.writer, verdict, overall.sweep, pins)


def main(argv: list[str] | None = None) -> int:
    """CLI entry: print exactly one JSON object on stdout; exit 0 only when ``gate_passed``."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(message)s")
    args = _parser().parse_args(argv)
    overall, done = _overall(args.limit_seconds), threading.Event()
    overall.record = _record_of(args)
    threading.Thread(target=_watchdog, args=(overall, done), daemon=True).start()
    try:
        try:
            payload = finish(args, sys.stdin.buffer.read() if args.reply == "-" else Path(args.reply))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            _LOG.warning("the finish step failed: %s", exc)
            payload = _shape(False, None, None, None)
        with _ANSWER:  # never released while the watchdog is answering: it ends the process
            try:
                print(json.dumps(payload), flush=True)
            finally:
                done.set()
    finally:
        done.set()
        _end_clock()
    return 0 if payload["gate_passed"] else 1


if __name__ == "__main__":
    guard.enclose()  # if this command is killed, nothing it started goes on
    sys.exit(main())


# DECISION HISTORY
# ================================================================================
# - 2026-10-25 15:50 [python-coder]: Pins keep applied replacements per work key and are replayed on the current code; a pin-write failure fails the gate. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/02) (ADR-081)
# - 2026-12-24 07:00 [python-coder]: finish announces the preparation and recording steps on stderr. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 14:25 [python-coder]: --reply takes a file path as well as -; an unreadable path is refused by name. (#fast-lane/TQ-500g-1-xxii)
# - 2026-12-25 23:44 [python-coder]: One overall time limit for the finish step, with a timed-out answer and a watchdog. (#fast-lane/TQ-500g-1-xxiv)
# - 2026-12-26 [python-coder]: A timed-out answer leaves no verdict record, lists all decided rows and is given once. (#fast-lane/TQ-500g-1-xxiv)
# - 2026-12-26 [python-coder]: The step states that it runs weakened copies, and keeps the reply and the prepared versions for review. (#fast-lane/TQ-500g-1-xxviii)
# - 2026-12-26 [python-coder]: A run whose reply or versions are not kept does not pass, and kept.error says why. (#fast-lane/TQ-500g-1-xxviii)
