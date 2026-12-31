"""TQ-500f-3-viii: the red check says so when the run of the new tests did not finish."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as fx

sys.path.insert(0, str(fx.GATE_SCRIPT.parent))

import fast_lane  # noqa: E402
from _fl_vitest_red import JsReading  # noqa: E402

AC_ID = "TQ-93908a-1"
NAME = "test_the_new_thing"
LIMIT = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"
TIMED_OUT, BROKE_OFF = "test_run_timed_out", "test_run_unfinished"
NO_RED = "no_red_outcome_among_new_tests"
SLOW = f"import time\n\n\ndef {NAME}():\n    # covers: {AC_ID}\n    time.sleep(120)\n"
KILLED = f"import os\n\n\ndef {NAME}():\n    # covers: {AC_ID}\n    os._exit(9)\n"
NOT_IMPORTABLE = f"import no_such_module_93908\n\n\ndef {NAME}():\n    # covers: {AC_ID}\n    assert False\n"
FIXTURE_ERROR = (
    "import pytest\n\n\n@pytest.fixture\ndef shop():\n    raise RuntimeError('no shop')\n\n\n"
    f"def {NAME}(shop):\n    # covers: {AC_ID}\n    assert False\n")


def _project(tmp_path: Path, source: str, *, committed: bool = False) -> Path:
    """A real git work tree holding one covering test, new unless it is committed."""
    path = "tests/test_new_thing.py"
    work, _base = fx.make_worktree(tmp_path, {path: source} if committed else None)
    fx.write_ac_yaml(work / "ac", AC_ID, [{"name": NAME}])
    if not committed:
        fx.write(work / path, source)
    return work


def _red_check(work: Path, *, with_store: bool = True) -> dict:
    """The answer of the real red check; it must refuse with exit status 1."""
    store = ["--ac-root", str(work / "ac")] if with_store else []
    done = subprocess.run(
        [sys.executable, str(fx.GATE_SCRIPT), "verify_red_baseline", "--ac-ids", AC_ID,
         "--test-root", str(work), *store],
        capture_output=True, encoding="utf-8", timeout=300, check=False)
    assert done.returncode == 1, done.stdout + done.stderr
    answer = json.loads(done.stdout)
    assert answer["gate_passed"] is False, answer
    return answer


@pytest.mark.parametrize("with_store", [True, False])
def test_a_run_cut_by_the_time_limit_is_refused_with_the_limit(tmp_path, monkeypatch, with_store):
    # covers: TQ-500f-3-viii
    # angle: criterion
    """Both readers of a pytest run, the one with a requirement store and the one without."""
    monkeypatch.setenv(LIMIT, "3.5")
    answer = _red_check(_project(tmp_path, SLOW), with_store=with_store)

    assert answer["reason"] == TIMED_OUT, answer
    assert "3.5s timeout budget" in answer["refusal"], answer
    assert fx.names(answer["inconclusive"]) == {NAME}


def test_a_run_that_breaks_off_is_told_apart_from_the_time_limit(tmp_path):
    # covers: TQ-500f-3-viii
    # angle: discrimination
    answer = _red_check(_project(tmp_path, KILLED))

    assert answer["reason"] == BROKE_OFF, answer
    assert "returncode 9" in answer["refusal"], answer


def test_new_tests_that_error_by_themselves_keep_the_reason(tmp_path):
    # covers: TQ-500f-3-viii
    # angle: boundary
    answer = _red_check(_project(tmp_path, FIXTURE_ERROR))

    assert answer["reason"] == NO_RED, answer
    assert "refusal" not in answer


def test_a_new_test_file_that_cannot_be_imported_keeps_the_reason(tmp_path):
    # covers: TQ-500f-3-viii
    # angle: boundary
    """pytest also ends early here (exit status 2), but the test file itself is at fault."""
    answer = _red_check(_project(tmp_path, NOT_IMPORTABLE))

    assert answer["reason"] == NO_RED, answer
    assert "returncode 2" in answer["refusal"], answer


def test_an_old_test_that_is_too_slow_does_not_change_the_reason(tmp_path, monkeypatch):
    # covers: TQ-500f-3-viii
    # angle: boundary
    monkeypatch.setenv(LIMIT, "3.5")
    answer = _red_check(_project(tmp_path, SLOW, committed=True))

    assert answer["reason"] == "no_new_covering_tests", answer


def test_a_red_web_test_does_not_carry_an_unfinished_python_run(tmp_path, monkeypatch):
    # covers: TQ-500f-3-viii
    # angle: failure
    monkeypatch.setenv(LIMIT, "3.5")
    work = _project(tmp_path, SLOW)
    web = {"nodeid": "web/new.spec.ts", "ac_id": AC_ID, "outcome": "FAILED"}
    with mock.patch.object(fast_lane, "read_js_tags", return_value=JsReading(red=[web])):
        answer = fast_lane.verify_red_baseline(ac_ids=[AC_ID], test_root=work)

    assert (answer["gate_passed"], answer["reason"]) == (False, TIMED_OUT), answer
    assert answer["red"] == [web]
