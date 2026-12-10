"""Behavioral tests for TQ-500g-3-vi -- a halted ticket's unlisted test edits stop the later tickets of its run.

Found in the DIAGraph adopter (run wf_c290db75-e62). Seven tickets owing wrong-version runs ran one per
chunk in one worktree. Ticket 04 halted at finish (sweep list missing) and left four edited existing tests
uncommitted; tickets 07, 08, 10, 11 and 16 still ran, and each one's before-commit sweep check (which reads
the whole working tree) listed 04's edits as its own and halted too. The leftover guard was read once per
BATCH and only withheld on files_touched overlap.

Every test EXECUTES templates/workflows-js/build-feature.js's epic loop through the shared driver harness
(as test_bo_100e_4_continue_past_halt.py does) and asserts on what the run dispatched and returned.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prompt_assembly")
)

import _driver_harness as H  # noqa: E402

pytestmark = pytest.mark.skipif(not H.node_available(), reason="node is not available on PATH")

GATES = ["test-runner", "commit"]
EPIC_SUBDIR = os.path.join("tickets", "00_inbox", "epics", "EPIC-SerialLeftovers")
LEFT_TEST = "site/components/ui/__tests__/Breadcrumbs.spec.tsx"
A, E, F = "04_a.md", "07_e.md", "08_f.md"
SPECS = {A: {"halts": True}, E: {"files": ["src/e.ts"]}, F: {"files": ["src/f.ts"]}}
DIRTY = {"readable": True, "staged": [], "unstaged": [LEFT_TEST, "src/a.ts"], "untracked": []}


def _fwd(path: str) -> str:
    return path.replace("\\", "/")


@pytest.fixture
def wt():
    path = _fwd(tempfile.mkdtemp(prefix="tq500g3vi_"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


def drive(wt, leftovers, end=()):
    """One look, ONE batch [A, E, F] run serially (E and F owe wrong-version runs -> one ticket per chunk); A halts."""
    epic = _fwd(os.path.join(wt, EPIC_SUBDIR))
    os.makedirs(epic, exist_ok=True)
    paths = {n: _fwd(os.path.join(epic, n)) for n in SPECS}
    tickets = {}
    for name, spec in SPECS.items():
        frontmatter = {"component": "build-orchestration", "files_touched": list(spec.get("files") or ["src/a.ts"])}
        H.write_ticket_record(wt, name, GATES, title=name, subdir=EPIC_SUBDIR, extra_frontmatter=frontmatter)
        tickets[paths[name]] = {
            "title": name, "phases": GATES, "has_test_requirements": True,
            "files_touched": frontmatter["files_touched"],
            "results": ({"test-runner": {"status": "blocker", "record": False}} if spec.get("halts")
                        else H.phase_results({g: True for g in GATES})),
        }
    present = lambda done: [{"path": paths[n], "status": "done" if n in done else "todo"} for n in SPECS]  # noqa: E731
    # the batch item's source_ac drives chunking and the between-chunk ask; the ticket plans carry none, so no
    # wrong-version step runs for E or F themselves
    owes = {A: [], E: ["TQ-X-1"], F: ["TQ-X-2"]}
    batch = [{"batch_number": 1, "tickets": [{"path": paths[n], "status": "todo", "source_ac": owes[n]} for n in (A, E, F)]}]
    reads = [{"present": present(()), "batches": batch}, {"present": present(end), "batches": []}, {"present": present(end)}]
    scenario = H.epic_scenario(wt, epic, tickets, reads, title="EPIC-SerialLeftovers")
    scenario["dirty"] = DIRTY
    scenario["wrong_version"] = {"bf-wv-leftovers": leftovers}
    obs = H.run_driver(H.BUILD_FEATURE_JS, scenario)
    assert obs["error"] is None, f"the driver threw: {obs['error']}"
    assert isinstance(obs["result"], dict), f"no payload: {obs['result']!r}"
    return obs, obs["result"], paths


def touched(obs) -> set:
    return {d["ticket_path"] for d in H.phase_dispatches(obs) if d.get("ticket_path")}


def unbuilt_entry(res, path):
    return next((e for e in (res.get("unbuilt") or []) if isinstance(e, dict) and e.get("ticket_path") == path), None)


def test_unlisted_test_edits_left_by_a_halted_ticket_withhold_the_later_serial_tickets(wt):
    # covers: TQ-500g-3-vi
    # angle: criterion
    # must_catch: the dirty state read only after the whole batch, so later serial tickets run on the halted ticket's leftovers
    # must_catch: leftover edits to existing tests withheld only on a files_touched overlap
    leftovers = {"readable": True, "unlisted": [{"file": LEFT_TEST, "test": "renders a home step"}], "files": [LEFT_TEST], "error": None}
    obs, res, p = drive(wt, leftovers)
    assert touched(obs) == {p[A]}, f"later tickets ran on the halted ticket's test edits: {sorted(touched(obs))}"
    assert obs["dirty_reads"], "the leftovers are read right after the halted ticket's chunk"
    for name in (E, F):
        entry = unbuilt_entry(res, p[name])
        assert entry is not None, f"{name} missing from unbuilt: {res.get('unbuilt')!r}"
        assert entry.get("withheld_by_leftover_test_edits") == [LEFT_TEST], entry
        assert entry.get("withheld_by_shared_files") == [], entry
    assert (res.get("leftover_test_edits") or {}).get("files") == [LEFT_TEST], res
    assert LEFT_TEST in H.output_text(res) and res.get("epic_complete") is False


def test_listed_or_no_test_edits_keep_the_overlap_rule(wt):
    # covers: TQ-500g-3-vi
    # angle: discrimination
    # must_catch: every later ticket withheld whenever any file is left modified
    clean = {"readable": True, "unlisted": [], "files": [], "error": None}
    obs, res, p = drive(wt, clean, end=[E, F])
    assert {p[E], p[F]} <= touched(obs), f"unrelated tickets were withheld: {sorted(touched(obs))}"
    assert not any(e.get("withheld_by_leftover_test_edits") for e in (res.get("unbuilt") or []) if isinstance(e, dict))
    assert "leftover_test_edits" not in res


def test_unreadable_leftover_answer_withholds_the_later_tickets(wt):
    # covers: TQ-500g-3-vi
    # angle: failure
    # must_catch: an unreadable unlisted-edits answer read as "no test edits left"
    obs, res, p = drive(wt, {"readable": False, "unlisted": [], "files": [], "error": "git diff failed"})
    assert touched(obs) == {p[A]}, sorted(touched(obs))
    assert (unbuilt_entry(res, p[E]) or {}).get("withheld_by_leftover_test_edits") == "unreadable", res.get("unbuilt")
