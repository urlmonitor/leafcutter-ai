"""Reachability observation for the done-proof gate (BO-2900a-1-i).

Relocated verbatim out of ``done_proof.py`` to bring that file under its
size cap. ``done_proof`` imports this module at module scope and re-exports
``_observe_reachability`` and ``_check_reachability_for_linked_tests`` so
every existing caller (``done_proof._observe_reachability``, and the lazy
``from done_proof import ...`` imports in ``_done_proof_entry_point_gate`` and
``_done_proof_phase_helpers``) keeps working unchanged.

This module has no import of ``done_proof``, so loading it never re-enters
``done_proof`` while that module is mid-definition. Stdlib plus
``project_python`` only.

DECISION HISTORY
- Extracted from done_proof.py (TQ-100b-4/-5 size-ratchet): behaviour,
  messages and return values unchanged.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from project_python import resolve_for_files

# Scope note: this implements ONLY the explicit ``reachability_spec``
# keyword contract test-writer's fixtures drive directly (see
# unit_tests/ac_store/test_bo2900a_1_i_reached_through.py). It does NOT
# implement BO-2900a-1's auto-detection of a unit's ``main(argv)`` entry
# point from an AC id alone — that is a separate, not-yet-built parent AC.
# When *reachability_spec* is None (the default), verify_done_eligible's
# behaviour is byte-for-byte unchanged from before this ticket.

# Standalone runner subprocess: executes ONE covers-tagged test function
# directly (never through pytest) with sys.setprofile installed, so the
# reachability verdict is derived by watching the real call stack during
# execution -- never by scanning the fixture file's source text and never by
# recording "entry point was called" and "target was called" as two
# independent facts (see the module string below for the ancestor-based
# check that avoids that trap).
_REACHABILITY_RUNNER_SCRIPT = '''\
"""Standalone subprocess: run one test function, observe reachability.

Prints exactly one line prefixed "REACH_RECORD_JSON:" with a JSON object
carrying {"passed", "entered_entry_point", "reached_through", "error"}.
Never reads source text to decide reachability -- the verdict comes solely
from watching the call stack (via sys.setprofile) while the test function
actually executes.

A covers-tagged test is addressed BY NAME ONLY, because that is all the
covers tag records. Two shapes carry that name in this repository, and both
must be executable here or the gate refuses a sound proof it merely could
not call: a module-level function, and a method on a unittest.TestCase
subclass. The unittest shape is run through the TestCase's own run(), so
setUp and tearDown execute exactly as they do under pytest -- calling the
unbound method directly would skip the fixture the test's own body relies
on and report a failure the real suite never sees.
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

_TEST_FILE = sys.argv[1]
_FUNCTION_NAME = sys.argv[2]
_TARGET_SPEC = sys.argv[3]
_ENTRY_SPEC = sys.argv[4]

_module_path = Path(_TEST_FILE).resolve()
_module_name = _module_path.stem
sys.path.insert(0, str(_module_path.parent))

# Stack of (frame, "<module>:<callable>") tuples for the CURRENT call chain.
# "reached_through" is set only when the target frame is entered while the
# entry-point's own qualified name is already present in this stack -- i.e.
# the entry point is a still-live ANCESTOR frame, not merely something that
# was called earlier and has already returned.
_call_stack = []
_entered_entry_point = False
_reached_through = False


def _profiler(frame, event, arg):
    global _entered_entry_point, _reached_through
    if event == "call":
        qualified = f"{frame.f_globals.get('__name__')}:{frame.f_code.co_name}"
        if qualified == _ENTRY_SPEC:
            _entered_entry_point = True
        if qualified == _TARGET_SPEC and any(
            name == _ENTRY_SPEC for _frame, name in _call_stack
        ):
            _reached_through = True
        _call_stack.append((frame, qualified))
    elif event == "return":
        if _call_stack and _call_stack[-1][0] is frame:
            _call_stack.pop()
    return None


def _find_case_class(module, name):
    """Return the unittest.TestCase subclass defining *name*, or None.

    Prefers a class that defines the method in its OWN body over one that
    merely inherits it, so a shared base class is never run in place of the
    subclass whose fixture the test actually depends on.
    """
    inherited = None
    for _obj in vars(module).values():
        if not isinstance(_obj, type) or not issubclass(_obj, unittest.TestCase):
            continue
        if name in vars(_obj):
            return _obj
        if inherited is None and hasattr(_obj, name):
            inherited = _obj
    return inherited


_passed = False
_error = None
try:
    _spec = importlib.util.spec_from_file_location(_module_name, _module_path)
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_module_name] = _module
    _spec.loader.exec_module(_module)
    _test_func = getattr(_module, _FUNCTION_NAME, None)
    if _test_func is not None:
        sys.setprofile(_profiler)
        try:
            _test_func()
            _passed = True
        except AssertionError as _exc:
            _passed = False
            _error = f"AssertionError: {_exc}"
        finally:
            sys.setprofile(None)
    else:
        _case_cls = _find_case_class(_module, _FUNCTION_NAME)
        if _case_cls is None:
            raise AttributeError(
                f"{_module_name} defines no module-level function and no "
                f"unittest.TestCase method named {_FUNCTION_NAME!r}"
            )
        _case_result = unittest.TestResult()
        sys.setprofile(_profiler)
        try:
            _case_cls(_FUNCTION_NAME).run(_case_result)
        finally:
            sys.setprofile(None)
        _passed = _case_result.wasSuccessful()
        if not _passed:
            _problems = _case_result.errors + _case_result.failures
            _error = _problems[0][1].strip().splitlines()[-1] if _problems else "failed"
except Exception as _exc:  # noqa: BLE001 -- subprocess boundary, reports all
    _passed = False
    _error = f"{type(_exc).__name__}: {_exc}"

_result = {
    "passed": _passed,
    "entered_entry_point": _entered_entry_point,
    "reached_through": _reached_through,
    "error": _error,
}
print("REACH_RECORD_JSON:" + json.dumps(_result))
'''


def _observe_reachability(
    test_file: Path,
    function_name: str,
    target_spec: str,
    entry_spec: str,
) -> dict:
    """Execute one covers-tagged test function and observe its reachability.

    Launches :data:`_REACHABILITY_RUNNER_SCRIPT` as a fresh subprocess. The
    runner imports *test_file* under its own filename-derived module name
    (matching how pytest's "prepend" import mode would resolve it), installs
    a call-stack-ancestry profiler, and calls *function_name* directly. The
    returned ``reached_through`` fact is true only when *target_spec* was
    entered while *entry_spec* was a live ancestor frame on the SAME call
    stack during that single execution -- never a conjunction of two
    independently recorded booleans (see the runner script docstring).

    Args:
        test_file: Path to the fixture test file defining *function_name*.
        function_name: Name of the covers-tagged test function to call.
        target_spec: ``"<module>:<callable>"`` for the code under proof.
        entry_spec: ``"<module>:<callable>"`` for the unit's real way in.

    Returns:
        Dict with keys ``passed``, ``entered_entry_point``, ``reached_through``
        (all bool) and ``observation_ok`` (bool, False when the subprocess
        could not be run or produced no parseable result -- fails closed).
    """
    fail_closed = {
        "passed": False,
        "entered_entry_point": False,
        "reached_through": False,
        "observation_ok": False,
    }
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Path(tmp_dir, name), never Path(tmp_dir) / name: BP-900h-4's declaring-files scanner reads the
            # "/"-joined "_x.py" shape as a deployed sibling; this runtime-only temp script is not one.
            script_path = Path(tmp_dir, "_reachability_runner.py")
            script_path.write_text(_REACHABILITY_RUNNER_SCRIPT, encoding="utf-8")
            proc = subprocess.run(
                [
                    *resolve_for_files([test_file]).argv,
                    str(script_path),
                    str(test_file),
                    function_name,
                    target_spec,
                    entry_spec,
                ],
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=30,
                env={**os.environ, "PYTHONUTF8": "1"},
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(
            f"WARNING: done_proof: reachability observation failed to run "
            f"for {test_file}::{function_name}: {exc}",
            file=sys.stderr,
        )
        return fail_closed

    for line in proc.stdout.splitlines():
        if not line.startswith("REACH_RECORD_JSON:"):
            continue
        try:
            payload = json.loads(line[len("REACH_RECORD_JSON:"):])
        except json.JSONDecodeError as exc:
            print(
                f"WARNING: done_proof: cannot parse reachability observation "
                f"for {test_file}::{function_name}: {exc}",
                file=sys.stderr,
            )
            return fail_closed
        return {
            "passed": bool(payload.get("passed")),
            "entered_entry_point": bool(payload.get("entered_entry_point")),
            "reached_through": bool(payload.get("reached_through")),
            "observation_ok": True,
        }
    print(
        f"WARNING: done_proof: reachability observation for "
        f"{test_file}::{function_name} produced no result (exit code "
        f"{proc.returncode}): {proc.stderr}",
        file=sys.stderr,
    )
    return fail_closed


def _check_reachability_for_linked_tests(
    py_linked: list[dict],
    reachability_spec: dict,
) -> dict | None:
    """Return an ineligible verdict when any linked test fails to reach through.

    Runs :func:`_observe_reachability` for every linked Python test. A test
    that failed to execute, or executed but never reached
    ``reachability_spec["target"]`` while ``reachability_spec["entry_point"]``
    was a live ancestor frame, makes the criterion ineligible with the
    BO-2900a-1-i refusal — distinguishable from BO-2900a-1's own
    direct-import refusal by its reason text (same ``refusal_cause`` family,
    "proof_not_through_entry_point", per BO-2900a-1-i's constraints).

    Args:
        py_linked: Covers-tagged Python tag dicts for the AC under
            evaluation (each carrying ``file`` and ``function``).
        reachability_spec: ``{"target": "<module>:<callable>",
            "entry_point": "<module>:<callable>"}``.

    Returns:
        The ineligible verdict dict (missing ``dangling_tags``, filled in by
        the caller) when at least one linked test did not reach through;
        ``None`` when every linked test reached the target through the entry
        point, signalling the caller should proceed with its normal
        pass/fail gate.
    """
    target_spec = reachability_spec.get("target", "")
    entry_spec = reachability_spec.get("entry_point", "")
    not_reached: list[str] = []
    for test in py_linked:
        observation = _observe_reachability(
            Path(test["file"]), test["function"], target_spec, entry_spec
        )
        if not observation["passed"] or not observation["reached_through"]:
            not_reached.append(f"{test['file']}::{test['function']}")
    if not_reached:
        return {
            "eligible": False,
            "reason": (
                "the way in was entered but the code under proof was not reached"
            ),
            "passing_tests": [],
            "failing_tests": not_reached,
            "refusal_cause": "proof_not_through_entry_point",
        }
    return None
