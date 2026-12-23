"""
MODULE: scripts/build_orchestration/_fl_step.py
GOAL: Ask the shared test-run step (scripts/ac_store/run_tests.py) for the
    Python covering tests of the red gate and hand its one answer back in the
    shapes verify_red_baseline's classifier already reads (TQ-700f-1).
BUSINESS CONTEXT: "Failing as expected" has one definition, verify_red_baseline,
    and it judges the step's answer rather than running pytest itself. This
    module is the seam: it names the covering tests by node id, runs the step
    as a subprocess (argument list, no shell), parses the single JSON answer and
    exposes the run's facts (run_id, interpreter, strict) so the verdict can
    cite them instead of recomputing them.
ARCHITECTURE: ``step_nodeids`` turns covers tags into rootdir-relative node ids
    (class chain included) so each requested test keeps its own entry in the
    answer even when its file fails to collect. ``run_python_step`` runs the
    step and returns a :class:`StepRun`: ``results`` is ``{nodeid: UPPERCASE
    token}`` for the existing matcher (``covers_tag_identity``), ``kinds`` is
    ``{nodeid: assertion | absence}`` read from the answer, and ``restore``
    re-spells an entry's outcome exactly as the answer gives it, so a verdict
    outcome always equals the answer's outcome for the same node id. The step
    stays red-neutral: whether xfailed counts as red is decided by the gate
    alone (_fl_red_baseline_support). A step that cannot answer yields an
    error answer with no tests, never an exception.
    scripts/build_orchestration/ is deployed whole, and the step lives in
    scripts/ac_store/ (already on sys.path via _fl_common).

# DECISION HISTORY
# - 2026-12-22 [python-coder/TQ-700f-1]: Created. The gate passes
#   PYTEST_ADDOPTS=--continue-on-collection-errors to the step so one broken file
#   leaves its siblings judged (a bare project has no pytest.ini to say so); the
#   step itself adds no such option (TQ-700e-3).
# - 2026-12-22 [python-coder/TQ-700f-1]: Three behaviours kept from the old reader that the
#   first cut dropped: (1) a mixin covering test (class not named Test*, run through its
#   inheriting classes) is requested by FILE, since the mixin's own node id is never
#   collected (TQ-500f-3-iii); (2) an answer with reason exit_code_unexplained (exit 1, every
#   test passed) makes its passes inconclusive, never green (TQ-500g-4-i); (3) restore also
#   copies the answer's message onto an entry, so a red shows its failing subtest (TQ-500g-4).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from _fl_common import _AC_STORE_DIR
from covers_tag_identity import _defining_chain, _file_facts

_LOG = logging.getLogger("fast_lane")
_STEP_TIMEOUT_SECONDS = 7200  # outer safety net; the step enforces its own, tighter, budget
_UPPER = {
    "passed": "PASSED", "failed": "FAILED", "xfailed": "XFAIL", "xpassed": "XPASS",
    "skipped": "SKIPPED", "error": "ERROR", "not-run": "ERROR",
}
_CONTRADICTORY_REASON = "exit_code_unexplained"  # exit status 1 while every test line passed
_REFUSAL_REASONS = frozenset({"project_package_not_importable", "test_interpreter_unusable"})


@dataclass
class StepRun:
    """One answer of the test-run step, in the shapes the red gate reads."""

    answer: dict
    results: dict[str, str] = field(default_factory=dict)
    kinds: dict[str, str] = field(default_factory=dict)
    outcomes: dict[str, str] = field(default_factory=dict)
    messages: dict[str, str] = field(default_factory=dict)

    @property
    def refusal_reason(self) -> str | None:
        """The step's refusal reason when it judged nothing for an environment fault, else None."""
        reason = self.answer.get("reason")
        return reason if reason in _REFUSAL_REASONS else None

    def facts(self) -> dict:
        """The run facts a verdict cites: run_id, interpreter and strict, copied from the answer."""
        keys = ("run_id", "interpreter", "strict")
        return {k: self.answer[k] for k in keys if self.answer.get(k) is not None}

    def restore(self, entries: list[dict]) -> list[dict]:
        """Entries with each outcome spelled as the answer gives it, plus the answer's message for that node id.

        The message is how a red entry shows why it failed (e.g. the failing subtest case, TQ-500g-4).
        """
        return [
            {**e, "outcome": self.outcomes.get(e["nodeid"], e["outcome"]),
             **({"message": self.messages[e["nodeid"]]} if self.messages.get(e["nodeid"]) else {})}
            for e in entries
        ]


def _tag_nodeid(tag: dict, root: Path) -> str:
    """``rel/file.py::[Class::]function`` for *tag*, relative to the test root."""
    path = Path(tag["file"]).resolve()
    rel = path.relative_to(root).as_posix()
    facts = _file_facts(path)
    chain = _defining_chain(tag, facts[0]) if facts is not None else None
    if any(not name.startswith("Test") for name in chain or ()):
        # a mixin pytest does not collect itself: ask for the file so every inheriting class is judged
        return rel
    return "::".join([rel, *(chain or ()), tag["function"]])


def step_nodeids(tags: list[dict], test_root: Path) -> list[str]:
    """The distinct node ids of *tags*, named one by one so none can be lost to a bad file."""
    root = Path(test_root).resolve()
    return list(dict.fromkeys(_tag_nodeid(t, root) for t in tags))


def _error_answer(cause: str) -> dict:
    """The answer standing in for a step that printed nothing usable."""
    return {"run_id": None, "outcome": "error", "reason": "step_unavailable", "cause": cause,
            "interpreter": None, "strict": None, "tests": []}


def _gate_env() -> dict:
    """The step's environment: the caller's, plus pytest's own continue-on-collection-errors.

    The red gate judges each covering test on its own, so one file that cannot be imported
    (an inconclusive test) must not stop its siblings from being judged. The step itself adds
    no option for this (TQ-700e-3: the suite's setting is kept); the gate asks pytest through
    ``PYTEST_ADDOPTS``, which a project that already sets the option sees repeated harmlessly.
    """
    env = dict(os.environ)
    flag = "--continue-on-collection-errors"
    env["PYTEST_ADDOPTS"] = f"{env.get('PYTEST_ADDOPTS', '')} {flag}".strip()
    return env


def _call_step(test_root: Path, nodeids: list[str], *, ac_ids: list[str] | None = None,
               ac_root: Path | None = None) -> dict:
    """Run ``run_tests.py --test-root ... --paths <nodeids>`` (or ``--ac-ids``) and parse its one JSON answer."""
    cmd = [sys.executable, str(_AC_STORE_DIR / "run_tests.py"), "--test-root", str(test_root)]
    if ac_ids:
        cmd += ["--ac-root", str(ac_root), "--ac-ids", *ac_ids]
    else:
        cmd += ["--paths", *nodeids]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=_STEP_TIMEOUT_SECONDS, check=False,
                              env=_gate_env())
    except (OSError, subprocess.TimeoutExpired) as exc:
        _LOG.warning("verify_red_baseline: the test-run step could not run: %s", exc)
        return _error_answer(str(exc))
    try:
        answer = json.loads(proc.stdout.strip())
    except ValueError as exc:
        _LOG.warning("verify_red_baseline: the test-run step gave no JSON answer: %s", exc)
        return _error_answer(f"no JSON answer: {exc}")
    if not isinstance(answer, dict):
        _LOG.warning("verify_red_baseline: the test-run step answer is not one object")
        return _error_answer("the answer is not one JSON object")
    return answer


def run_python_step(tags: list[dict], test_root: Path) -> StepRun:
    """Ask the step about the covering tests *tags* (by node id) and adapt its answer."""
    answer = _call_step(Path(test_root), step_nodeids(tags, test_root))
    tests = [t for t in answer.get("tests") or [] if isinstance(t, dict) and "nodeid" in t]
    # a run that failed overall with no failing test (TQ-500g-4-i) vouches for none of its passes
    contradictory = answer.get("reason") == _CONTRADICTORY_REASON
    return StepRun(
        answer=answer,
        results={t["nodeid"]: _token(t.get("outcome"), contradictory) for t in tests},
        kinds={t["nodeid"]: t["kind"] for t in tests if t.get("kind") in ("assertion", "absence")},
        outcomes={t["nodeid"]: t["outcome"] for t in tests if t.get("outcome")},
        # only a test's own failure says why it is red; an error's message names run-specific paths
        messages={t["nodeid"]: t["message"] for t in tests
                  if t.get("outcome") in ("failed", "xfailed") and isinstance(t.get("message"), str)},
    )


def _token(outcome: str | None, contradictory: bool) -> str:
    """The classifier token of one answer outcome; a pass in a contradictory run is inconclusive."""
    token = _UPPER.get(outcome, "ERROR")
    return "ERROR" if contradictory and token in ("PASSED", "XPASS") else token
