"""
MODULE: unit_tests/build_orchestration/test_tq500f3vii_vitest_red_baseline.py
GOAL: The red-baseline gate judges TypeScript (vitest) covering tests: a failed
    .spec.ts(x) file is red, its pass is recorded on the ticket with file-level
    identity and reused, an import-only red is refused when the test is declared,
    and a runner that cannot start stops the gate with its own reason.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500f-3-vii.yaml

REAL ARTIFACTS: a real git origin + clone (shared fixtures), the real
heavy_lane_gate CLI, a real ticket written by yaml.safe_dump. Node is not a
dependency of this repository, so ``node_modules/.bin/vitest`` is a small
executable stand-in that prints vitest's JSON reporter shape: a spec whose
relative import does not resolve fails to load (no test runs, a "Failed to
resolve import" message), one whose module exports ``value = 2`` passes, any
other fails an assertion. The gate launches it exactly as it launches vitest.

BEFORE THE FIX: every .spec.ts tag was handed to pytest, which exits 4, so the
gate answered ``no_red_outcome_among_new_tests`` in every case below.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import yaml

import unit_tests.build_orchestration._tq500f3i_fixtures as fx

AC_ID = "TQ-FIX-3VII-TS"
TEST_NAME = "test_widget_value_is_two"
SITE = "site"
SPEC_REL = f"{SITE}/__tests__/widget.spec.ts"
WIDGET_REL = f"{SITE}/__tests__/widget.ts"
TICKET_REL = "tickets/01_todo/10_ticket.md"

_FAKE_VITEST = r'''#!/usr/bin/env python3
import json, re, sys
from pathlib import Path

results = []
for arg in sys.argv[1:]:
    if arg in ("run", "--reporter=json"):
        continue
    spec = Path(arg)
    text = spec.read_text(encoding="utf-8")
    target = re.search(r'from "(\./[^"]+)"', text).group(1)
    module = spec.parent / (target[2:] + ".ts")
    if not module.exists():
        results.append({"name": str(spec), "status": "failed", "assertionResults": [],
                        "message": f'Error: Failed to resolve import "{target}" from "{spec.name}". Does the file exist?'})
    elif "value = 2" in module.read_text(encoding="utf-8"):
        results.append({"name": str(spec), "status": "passed", "message": "",
                        "assertionResults": [{"title": "t", "status": "passed", "failureMessages": []}]})
    else:
        results.append({"name": str(spec), "status": "failed", "message": "",
                        "assertionResults": [{"title": "t", "status": "failed",
                                              "failureMessages": ["AssertionError: expected 1 to be 2"]}]})
print(json.dumps({"numTotalTestSuites": len(results), "testResults": results}))
'''


def _spec_source() -> str:
    return (
        'import { value } from "./widget";\n'
        f"it(\"{TEST_NAME}\", () => {{\n"
        f"  // covers: {AC_ID}\n"
        "  expect(value).toBe(2);\n"
        "});\n"
    )


def _write_ticket(path: Path) -> None:
    front = {
        "title": "vitest gate fixture ticket",
        "status": "todo",
        "components": ["build_orchestration"],
        "created": "2026-12-09",
        "depends_on": [],
        "source_ac": AC_ID,
        "agents": {"test-writer": "signed_off", "frontend-coder": "needed"},
        "files_touched": [WIDGET_REL],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n\n# Fixture\n", encoding="utf-8")


def _build(tmp: Path, *, test_spec: list[dict] | None = None, runner: bool = True,
           widget: str | None = "export const value = 1;\n", spec_at_base: bool = False) -> Path:
    """Repo whose base holds site/package.json (and, optionally, the spec); the spec is the new work."""
    base = {f"{SITE}/package.json": json.dumps({"name": "site", "private": True}) + "\n"}
    if spec_at_base:
        base[SPEC_REL] = _spec_source()
    work, _sha = fx.make_worktree(tmp, base)
    fx.write_ac_yaml(work / "docs" / "acceptance-criteria", AC_ID, test_spec or [{"name": TEST_NAME}])
    fx.write(work / SPEC_REL, _spec_source())
    if widget is not None:
        fx.write(work / WIDGET_REL, widget)
    if runner:
        binary = work / SITE / "node_modules" / ".bin" / "vitest"
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.write_text(_FAKE_VITEST, encoding="utf-8")
        binary.chmod(binary.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    _write_ticket(work / TICKET_REL)
    return work


def _gate(work: Path) -> dict:
    argv = [sys.executable, str(fx.GATE_SCRIPT), "heavy_lane_gate", "--source-ac", AC_ID,
            "--test-root", str(work), "--ac-root", str(work / "docs" / "acceptance-criteria"),
            "--ticket", str(work / TICKET_REL)]
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=180,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert proc.stdout.strip().startswith("{"), f"no JSON verdict: exit={proc.returncode} stderr={proc.stderr[-600:]!r}"
    return json.loads(proc.stdout)


def _record(work: Path) -> dict:
    text = (work / TICKET_REL).read_text(encoding="utf-8")
    front = yaml.safe_load(text.split("---\n")[1])
    return front.get("red_baseline_gate") or {}


def test_failed_spec_file_is_red_and_its_pass_is_recorded_and_reused(tmp_path: Path):
    # covers: TQ-500f-3-vii
    # angle: criterion
    # must_catch: .ts/.tsx covers tags still handed to pytest, so the gate reports no_red_outcome_among_new_tests
    work = _build(tmp_path)
    verdict = _gate(work)
    assert verdict["gate_passed"] is True, verdict
    assert [e["nodeid"].replace("\\", "/").endswith(SPEC_REL) for e in verdict["red"]] == [True], verdict["red"]
    assert verdict.get("recorded") is True, verdict
    assert _record(work)["red"] == [{"file": SPEC_REL, "function": None}], _record(work)
    fx.write(work / WIDGET_REL, "export const value = 2;\n")  # the coder's work: now green
    again = _gate(work)
    assert again["gate_passed"] is True and again.get("reused") is True, again


def test_spec_already_green_is_green_at_baseline(tmp_path: Path):
    # covers: TQ-500f-3-vii
    # angle: boundary
    # must_catch: a vitest file that passes counted as red because done_proof's runner reads any non-pass as FAILED
    verdict = _gate(_build(tmp_path, widget="export const value = 2;\n"))
    assert verdict["gate_passed"] is False, verdict
    assert verdict["reason"] == "all_new_tests_green_at_baseline", verdict
    assert verdict.get("halt_classification") == "green_at_baseline", verdict


def test_import_only_red_counts_unless_the_test_is_declared(tmp_path: Path):
    # covers: TQ-500f-3-vii
    # angle: discrimination
    # must_catch: the declared-test refusal skipped for TypeScript files, so an import-only red passes a must_catch test
    undeclared = _gate(_build(tmp_path / "plain", widget=None))
    assert undeclared["gate_passed"] is True, undeclared
    declared_spec = [{"name": TEST_NAME, "must_catch": ["revert the fix"]}]
    declared = _gate(_build(tmp_path / "declared", widget=None, test_spec=declared_spec))
    assert declared["gate_passed"] is False, declared
    assert declared["reason"] == "declared_test_refused_absence_only_red", declared
    assert [r["kind"] for r in declared["refused"]] == ["absence"], declared["refused"]
    control = _gate(_build(tmp_path / "control", test_spec=declared_spec))  # assertion red: accepted
    assert control["gate_passed"] is True, control


def test_unlaunchable_runner_stops_with_its_own_reason(tmp_path: Path):
    # covers: TQ-500f-3-vii
    # angle: failure
    # must_catch: a missing node_modules read as inconclusive tests and reported as no_red_outcome_among_new_tests
    verdict = _gate(_build(tmp_path, runner=False))
    assert verdict["gate_passed"] is False, verdict
    assert verdict["reason"] == "js_test_runner_unavailable", verdict
    assert "node_modules" in verdict.get("refusal", ""), verdict


def test_spec_tagged_at_the_base_is_preexisting_not_new(tmp_path: Path):
    # covers: TQ-500f-3-vii
    # angle: boundary
    # must_catch: TypeScript tags partitioned by Python def names, so every tag in an existing spec reads newly added
    verdict = _gate(_build(tmp_path, spec_at_base=True))
    assert verdict["gate_passed"] is False, verdict
    assert verdict["reason"] == "no_new_covering_tests", verdict
