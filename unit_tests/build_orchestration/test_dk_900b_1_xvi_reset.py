"""DK-900b-1-xvi: the reset command records who triggered it; the new preparation replaces it."""

# criterion: DK-900b-1-xvi
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import unit_tests.build_orchestration._tq500g1ix_fixtures as ix
import unit_tests.build_orchestration._tq500g1x_fixtures as x
import unit_tests.build_orchestration._tq500g1xi_fixtures as f
import unit_tests.build_orchestration._tq500g1xii_fixtures as v
import unit_tests.build_orchestration._tq500g1xiii_fixtures as w

PROP = "propagation that reaches only one level deep"
BY_OPERATOR = "re-prepared: pin reset by the operator"
BY_RUN = "re-prepared: pin reset by the build run"
RESET_KEYS = ["work_key", "cleared", "not_pinned", "error"]


def _reset(sb, *extra: str) -> dict:
    command = [sys.executable, str(ix.WRITER), "reset", "--work-key", f.WK1, "--name", PROP,
               *extra, "--test-root", str(sb.work)]
    proc = subprocess.run(command, cwd=sb.work, capture_output=True, text=True, timeout=120,
                          env=x.env())
    assert proc.returncode == 0, proc.stderr[-800:]
    return ix.parse_one_json(proc, "reset step")


def _seeded(root: Path):
    sb = v.build(root, [f.N1, PROP])
    w.write_pins(sb, {f.N1: [(f.REFRESH, f.COND, f.COND_ALT)],
                      PROP: [(f.REFRESH, f.COND, "if True")]}, f.WK1)
    return sb


def _listed_source(sb) -> str:
    _, listed = f.run_list(sb, f.WK1)
    return {d["name"]: d["source"] for d in listed["decisions"]}[PROP]


def test_reset_cli_records_trigger_build_run_vs_operator():
    # covers: DK-900b-1-xvi
    # angle: reachability
    with tempfile.TemporaryDirectory() as tmp:
        sb = _seeded(Path(tmp))
        out = _reset(sb, "--trigger", "build-run")
        assert list(out) == RESET_KEYS and out["cleared"][0]["name"] == PROP, out
        marker = f.pins(sb, f.WK1)[f.key_of(PROP)]
        assert marker["reset"] is True and marker["triggered_by"] == "build-run", marker
        assert _listed_source(sb) == BY_RUN
    with tempfile.TemporaryDirectory() as tmp:
        sb = _seeded(Path(tmp))
        out = _reset(sb)
        assert list(out) == RESET_KEYS, out
        marker = f.pins(sb, f.WK1)[f.key_of(PROP)]
        assert marker["reset"] is True and list(marker) == f.PIN_KEYS, marker
        assert _listed_source(sb) == BY_OPERATOR


def test_new_wrong_version_replaces_stored_pin_and_is_checked():
    # covers: DK-900b-1-xvi
    # angle: real_artifact
    with tempfile.TemporaryDirectory() as tmp:
        sb = _seeded(Path(tmp))
        _reset(sb, "--trigger", "build-run")
        _, listed = f.run_list(sb, f.WK1)
        assert [item["name"] for item in listed["to_prepare"]] == [PROP], listed
        entry = ix.prep(PROP, f.repl(f.COND_ALT), caught_by=[x.E1], would_catch=True,
                        outcome="caught")

        done, out = f.finish(sb, [entry], f.WK1)

        assert done.returncode == 0 and out["gate_passed"] is True, out
        rows = [r for r in out["verdict"]["results"] if r["wrong_version"] == PROP]
        assert rows and {(r["source"], r["result"]) for r in rows} == {(BY_RUN, "caught")}, rows
        pin = f.pins(sb, f.WK1)[f.key_of(PROP)]
        new = f.repl_dicts(f.repl(f.COND_ALT))
        assert list(pin) == f.PIN_KEYS and pin["reset"] is False, pin
        assert pin["replacements"] == new and pin["alteration_id"] == f.alteration_id(new)
