"""
MODULE: _ac_record_done
GOAL: The done gate of the AC-record writer: obtain, for one record at write time, the
    done-proof verdict from the oracle check_done_proof uses, and refuse every request
    that would load work_status "done" without a passing verdict.
BUSINESS CONTEXT: Work is recorded finished only when it is proven finished, whoever asks
    (ACS-1800e). No input, option, environment variable or caller-supplied verdict can
    switch the check off or stand in for it.
ARCHITECTURE: ``needs_verdict`` keys the gate on the candidate's LOADED work_status, never on
    the request text. ``prepare`` runs before the record lock: it finds the test root by
    walking up from the store for a .git entry (no git process), snapshots the target and
    every covered_by child record (child ids from _done_proof_composite's own helper), and
    calls ``obtain_verdict``. ``obtain_verdict`` is the only caller of ``start_oracle_child``,
    the only place in the writer that starts a process: a child
    ``<interpreter> -E -s <this file> --oracle-child ...`` run in an ALLOWLIST environment
    (never the caller's PYTEST_*, PYTHONPATH, UV_*, LD_* ...) and a trusted PATH.
    ``oracle_child_main`` is the child entry: it calls done_proof.verify_done_eligible and
    prints one JSON object. ``recheck`` runs under the record lock and refuses when any
    snapshotted record changed. An unavailable verdict is never a pass.

DECISION HISTORY:
  - 2026-12-22 [python-coder/ACS-1800e]: Created with ACS-1800e-1..3.
    (#TICKETLESS reason=acs-1800e-ac-driven-no-ticket-file)
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from _ac_record_text import Refusal
from _done_proof_composite import _composite_child_ids

logger = logging.getLogger(__name__)

# done_proof's own pytest budget is a 30 s floor plus 300 s per linked test file; the writer
# allows ten files plus a fixed margin. No caller can set it (ACS-1800e-2).
ORACLE_TIMEOUT_S = 30.0 + 300.0 * 10 + 60.0
_PASSTHROUGH_ENV = ("LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TEMP", "TMP")
_WINDOWS_ENV = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT")
# Every environment variable this module's own code reads (ACS-1800d-4 / ACS-1800e-3).
ENV_VARS_READ = _PASSTHROUGH_ENV + (_WINDOWS_ENV if sys.platform == "win32" else ())
_HOME_BINS = (".local/bin", ".cargo/bin")
_FIXED_BINS = ("/opt/homebrew/bin", "/usr/local/bin")


class Gate(NamedTuple):
    """What the done gate holds between the verdict and the swap."""

    verdict: dict[str, Any]
    snapshot: dict[str, dict[str, str]]


def needs_verdict(current: dict[str, Any], candidate: dict[str, Any]) -> bool:
    """True when the candidate LOADS work_status done and the record does not already."""
    return candidate.get("work_status") == "done" and current.get("work_status") != "done"


def find_test_root(store: Path) -> Path | None:
    """The git work-tree root holding *store*: nearest ancestor with a .git entry; no process is started."""
    for base in (store.resolve(), *store.resolve().parents):
        if (base / ".git").exists():
            return base
    return None


def _home() -> str:
    """The account's home directory from the account database (POSIX), never from HOME."""
    if sys.platform != "win32":
        import pwd  # POSIX only

        with contextlib.suppress(KeyError, OSError):
            return pwd.getpwuid(os.getuid()).pw_dir
    return str(Path.home())


def _trusted_path(home: str) -> str:
    try:
        base = (os.confstr("CS_PATH") if hasattr(os, "confstr") else None) or os.defpath
    except (ValueError, OSError) as exc:
        logger.warning("ac_record: cannot read the system path: %s", exc)
        base = os.defpath
    dirs = [*base.split(os.pathsep), *(str(Path(home, d)) for d in _HOME_BINS), *_FIXED_BINS]
    return os.pathsep.join(d for d in dirs if d)


def _child_env() -> dict[str, str]:
    """The oracle child's environment: an allowlist; the caller's other variables never reach it."""
    home = _home()
    env = {name: os.environ[name] for name in ENV_VARS_READ if name in os.environ}
    env.update(HOME=home, PYTHONNOUSERSITE="1", PATH=_trusted_path(home))
    return env


def start_oracle_child(argv: list[str], *, env: dict[str, str], cwd: Path,
                       timeout_s: float) -> subprocess.CompletedProcess[str]:
    """Start the oracle child (the writer's one process start) and wait for it, at most *timeout_s*."""
    try:
        return subprocess.run(argv, env=env, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout_s, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("ac_record: the oracle child did not complete: %s", exc)
        raise


def _unavailable(cause: str) -> dict[str, Any]:
    return {"eligible": False, "reason": f"proof check error: {cause}", "unfinished_children": []}


def _read_answer(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        data = json.loads(proc.stdout)
    except (TypeError, ValueError):
        tail = (proc.stderr or "").strip().splitlines()[-1:] or [""]
        return _unavailable(f"the oracle gave no JSON answer (exit {proc.returncode}) {tail[0]}".strip())
    if not isinstance(data, dict) or "error" in data:
        cause = data.get("error") if isinstance(data, dict) else "the oracle answer is not an object"
        return _unavailable(str(cause))
    children = data.get("unfinished_children")
    if (proc.returncode != 0 or not isinstance(data.get("eligible"), bool)
            or not isinstance(data.get("reason"), str)
            or not isinstance(children, list) or not all(isinstance(c, str) for c in children)):
        return _unavailable(f"the oracle answer is not a verdict (exit {proc.returncode})")
    return {"eligible": data["eligible"], "reason": data["reason"], "unfinished_children": children}


def obtain_verdict(ac_id: str, *, ac_root: Path, test_root: Path) -> dict[str, Any]:
    """Ask the done-proof oracle, in a scrubbed child, for the verdict on *ac_id*; never raises, never passes by default."""
    argv = [sys.executable, "-E", "-s", str(Path(__file__).resolve()), "--oracle-child",
            "--ac-id", ac_id, "--ac-root", str(ac_root), "--test-root", str(test_root)]
    try:
        proc = start_oracle_child(argv, env=_child_env(), cwd=test_root, timeout_s=ORACLE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return _unavailable(f"the oracle did not answer within {ORACLE_TIMEOUT_S:g} seconds and was stopped")
    except (OSError, subprocess.SubprocessError) as exc:
        return _unavailable(f"the oracle could not be run: {exc}")
    return _read_answer(proc)


def _record_files(ac_root: Path, ac_id: str) -> dict[str, str]:
    """Every store file named for *ac_id* with the SHA-256 of its bytes ({} when none)."""
    return {p.relative_to(ac_root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(ac_root.rglob(f"{ac_id}.yaml")) if p.is_file()}


def _children_of(ac_root: Path, ac_id: str) -> list[str]:
    for path in sorted(ac_root.rglob(f"{ac_id}.yaml")):
        try:
            data = yaml.safe_load(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            logger.warning("ac_record: cannot read %s for the covered_by closure: %s", path, exc)
            return []
        return _composite_child_ids(data.get("covered_by")) if isinstance(data, dict) else []
    return []


def take_snapshot(target: Path, ac_root: Path) -> dict[str, dict[str, str]]:
    """Digest the target record and every record in its transitive covered_by closure (absent ones as {})."""
    ac_id = target.stem
    snap: dict[str, dict[str, str]] = {}
    pending = [ac_id]
    while pending:
        current = pending.pop()
        if current in snap:
            continue
        snap[current] = _record_files(ac_root, current)
        pending.extend(_children_of(ac_root, current))
    return snap


def prepare(ac_id: str, target: Path, store: Path) -> Gate:
    """Before the lock: snapshot the records, obtain the verdict; Refusal(refused_done_proof) unless it passes."""
    snapshot = take_snapshot(target, store)
    test_root = find_test_root(store)
    if test_root is None:
        verdict = {"eligible": False, "unfinished_children": [],
                   "reason": f"test tree not found: no git work tree holds the store {store}"}
    else:
        verdict = obtain_verdict(ac_id, ac_root=store, test_root=test_root)
    if not verdict["eligible"]:
        raise Refusal("refused_done_proof", verdict["reason"] or "the done proof did not pass", verdict=verdict)
    return Gate(verdict, snapshot)


def recheck(gate: Gate, target: Path, store: Path) -> None:
    """Under the lock: Refusal(refused_changed_after_read) naming the first record that differs from the snapshot."""
    now = take_snapshot(target, store)
    for name in sorted({*gate.snapshot, *now}):
        if gate.snapshot.get(name) != now.get(name):
            raise Refusal("refused_changed_after_read",
                          f"the record {name} changed after the done verdict was obtained; nothing was written")


def _flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def _children_not_done(ac_id: str, ac_root: Path, test_root: Path) -> list[str]:
    """For a composite *ac_id*, the children check_done_proof's own rule calls not done and proven."""
    from _done_proof_composite import _collect_all_covered_ids, _resolve_child_ac, _unproven_composite_children

    record = _resolve_child_ac(ac_root, ac_id)
    if record is None or not _composite_child_ids(record.get("covered_by")):
        return []
    return _unproven_composite_children(record, ac_root, _collect_all_covered_ids(test_root))


def oracle_child_main(argv: list[str]) -> int:
    """Child entry: print one JSON verdict object for the id, store and test root in *argv*; 3 on an oracle error."""
    try:
        ac_id, ac_root, test_root = _flag(argv, "--ac-id"), _flag(argv, "--ac-root"), _flag(argv, "--test-root")
        import done_proof

        with contextlib.redirect_stdout(sys.stderr):
            raw = done_proof.verify_done_eligible(ac_id, ac_root=Path(ac_root), test_root=Path(test_root))
            # The commit hook also demands every child be done (ACD-400a); the writer agrees with it.
            unfinished = _children_not_done(ac_id, Path(ac_root), Path(test_root)) if raw.get("eligible") else []
        if unfinished:
            raw = {"eligible": False, "unfinished_children": unfinished,
                   "reason": f"children of {ac_id} are not done and proven: {', '.join(unfinished)}"}
        eligible = raw.get("eligible") is True
        reason = str(raw.get("reason") or "")
        if eligible and not reason:
            reason = f"every test linked to {ac_id} passed: {', '.join(map(str, raw.get('passing_tests') or []))}"
        out: dict[str, Any] = {"eligible": eligible, "reason": reason,
                               "unfinished_children": [str(c) for c in raw.get("unfinished_children") or []]}
    except Exception as exc:  # noqa: BLE001  # the child's boundary: any oracle failure is reported, never a pass
        print(f"ac_record oracle child: {type(exc).__name__}: {exc}", file=sys.stderr)
        out, code = {"error": f"{type(exc).__name__}: {exc}"}, 3
    else:
        code = 0
    print(json.dumps(out, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(oracle_child_main(sys.argv[1:]))
