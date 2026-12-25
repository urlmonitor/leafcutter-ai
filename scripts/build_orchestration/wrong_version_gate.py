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
    (``pins`` is the writer's pin-step JSON, null when the pin step did not run; TQ-500g-1-xi: a failed pin
    write fails the gate). Exit 0 if and only if
    ``gate_passed``. Same ids, AC root, test root and base ref go to both steps. Logging goes
    to stderr only. Never uses git stash.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import _wvg_progress as progress
import gate_verdict_records as gvr

_LOG = logging.getLogger("wrong_version_gate")
_HERE = Path(__file__).resolve().parent
_TIMEOUT_SECONDS = 3600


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
    return parser


def _call(script: str, args: list[str], stdin: bytes | None) -> tuple[dict | None, int]:
    """Run one sibling CLI; return ``(its JSON object or None, exit code)``."""
    env = dict(os.environ, PYTHONUTF8="1") if script == "consumer_sweep.py" else None  # only the sweep needs it
    try:
        proc = subprocess.run([sys.executable, str(_HERE / script), *args], input=stdin, stdout=subprocess.PIPE,
                              stderr=None, env=env, timeout=_TIMEOUT_SECONDS, check=False)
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
           sweep: dict | None = None, pins: dict | None = None) -> dict:
    """Return the one JSON object this command prints (fixed key order)."""
    return {"gate_passed": gate_passed, "stopped_at": stopped_at, "sweep": sweep, "writer": writer, "verdict": verdict,
            "pins": pins}


def _ok(result: dict | None, code: int, key: str) -> bool:
    """True when a sibling CLI exited 0 and its JSON object holds ``key: true``."""
    return result is not None and code == 0 and result.get(key) is True


def _record_proven(args: argparse.Namespace, manifest: str, verdict: dict) -> tuple[dict | None, int]:
    """Run the writer's pin step on *verdict* as the announced recording step; return its result and exit code."""
    pin_args = ["pin", "--work-key", args.work_key, "--manifest", manifest, "--test-root", args.test_root]
    with progress.step("recording of the proven replacements", limit=_TIMEOUT_SECONDS):
        return _call("wrong_version_writer.py", pin_args, json.dumps(verdict).encode("utf-8"))


def _read_reply(path: Path) -> bytes:
    """Return the reply file's bytes (read only); a path that cannot be read is refused by name."""
    try:
        return path.read_bytes()
    except OSError as exc:
        msg = f"the reply file {path.as_posix()} cannot be read: {exc.strerror}"
        raise ValueError(msg) from exc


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
    if args.record is not None and (
        not gvr.valid_key(args.record) or gvr.remove_record(Path(args.test_root), args.record, "wrong_version")
    ):
        return _shape(False, None, None, None)
    if isinstance(reply, Path):  # after the record removal: a refused path leaves no earlier record behind
        reply = _read_reply(reply)
    base_ref = args.base_ref or "HEAD"
    sweep, sweep_code = _call("consumer_sweep.py", ["check", "--test-root", args.test_root, "--base-ref", base_ref], None)
    if not _ok(sweep, sweep_code, "passed"):
        return _shape(False, "sweep", None, None, sweep)
    common = ["--ac-root", args.ac_root, "--test-root", args.test_root, "--base-ref", base_ref]
    if args.ac_ids:
        common = ["--ac-ids", args.ac_ids, *common]
    with progress.step("preparation", limit=_TIMEOUT_SECONDS):
        writer, code = _call("wrong_version_writer.py", ["write", "--work-key", args.work_key, "--reply", "-", *common], reply)
    manifest = writer.get("manifest_path") if writer else None
    if not _ok(writer, code, "written") or not isinstance(manifest, str) or not manifest:
        return _shape(False, "write", writer, None, sweep)
    extra = ["--record", args.record] if args.record is not None else []
    verdict, run_code = _call("wrong_version_runner.py", ["run", *common, "--alterations", manifest, *extra], None)
    passed = _ok(verdict, run_code, "gate_passed")
    if verdict is None:
        return _shape(passed, None, writer, verdict, sweep)
    pins, pin_code = _record_proven(args, manifest, verdict)
    if pin_code != 0 or pins is None:  # bookkeeping the next run relies on is fail-closed, never only a warning
        return _shape(False, "pin", writer, verdict, sweep, pins)
    return _shape(passed, None, writer, verdict, sweep, pins)


def main(argv: list[str] | None = None) -> int:
    """CLI entry: print exactly one JSON object on stdout; exit 0 only when ``gate_passed``."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(message)s")
    args = _parser().parse_args(argv)
    try:
        payload = finish(args, sys.stdin.buffer.read() if args.reply == "-" else Path(args.reply))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        _LOG.warning("the finish step failed: %s", exc)
        payload = _shape(False, None, None, None)
    print(json.dumps(payload))
    return 0 if payload["gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())


# DECISION HISTORY
# ================================================================================
# - 2026-10-25 15:50 [python-coder]: Pins keep applied replacements per work key and are replayed on the current code; a pin-write failure fails the gate. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/02) (ADR-081)
# - 2026-12-24 07:00 [python-coder]: finish announces the preparation and recording steps on stderr. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 14:25 [python-coder]: --reply takes a file path as well as -; an unreadable path is refused by name. (#fast-lane/TQ-500g-1-xxii)
