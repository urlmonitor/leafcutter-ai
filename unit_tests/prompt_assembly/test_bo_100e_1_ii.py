"""Behavioral tests for BO-100e-1-ii — a prerequisite named the way the ticket
schema says to name it is actually found.

Covers:
  BO-100e-1-ii — "Given an epic whose members name their prerequisites the way
                 the ticket schema permits -- either as a bare sibling
                 filename, or as a path relative to the repository root that
                 ends inside this same epic folder -- ... a prerequisite
                 written either way resolves to the member it names, and a
                 member whose prerequisite has finished is released ...
                 and given a prerequisite that genuinely names no member of
                 this epic ... the dependant is withheld and the report names
                 the unresolved reference as unresolved -- not as merely
                 absent from this run."

THE AC'S OWN SYMPTOM, AND WHAT IS ACTUALLY STILL TRUE OF THE CODE TODAY.
This AC's `notes` describe a live BO-400e drive withholding its second member
because a bare-sibling `depends_on` entry resolved onto the worktree root
instead of beside the dependant's own ticket. That EXACT symptom — same
mechanism, same fixture shape (`depends_on: [01_TICKET-....md]`, verified
against the real on-disk EPIC-WorkIsOnlyEverMarkedFinishedThroughThe tickets
this AC's notes name) — was already fixed by BO-3900e
(commit 8a540723, `work_status: done`), which introduced
`resolveDependsOnPath()` (build-feature.js ~line 1622) and made it the ONE
resolver both the run-set membership check (~line 2870) and the per-ticket
release gate (~line 3064) call. That function already searches beside the
dependant's own folder — `<dir>/<entry>`, `<dir>/done/<entry>`, and
`<dir>/../<entry>` when the dependant itself sits in `done/` — before ever
joining onto the worktree root, and a `tickets/`-prefixed or absolute entry
is still resolved worktree-root-relative / as written.

Verified here by ACTUALLY RUNNING the harness against today's unmodified
build-feature.js with the fixture shapes this AC's own test_spec describes
(bare sibling done before this run; bare sibling completed during this run;
repo-relative form) — never by reading the source — per
"VERIFY BY EXECUTION, NEVER BY GREP" in this AC's own constraints, and per
test-writer's own instruction not to force a false red by mis-asserting a
fixture that does not reproduce a live defect:

  test_bare_sibling_filename_prerequisite_resolves        -> GREEN (fixed by BO-3900e)
  test_repo_relative_prerequisite_still_resolves           -> GREEN (this AC's own
                                                               spec says so: "Expected
                                                               GREEN now")
  test_prerequisite_done_before_the_run_began_still_releases -> GREEN (fixed by BO-3900e)

Two gaps were genuinely open in build-feature.js and its build-ticket.js twin,
and were red against origin/main 9a88a0a3 before this AC's change (re-run
2026-12-15: 3 passed, 2 failed):

  * The eligibility gate's final branch in build-feature.js reported
    `not_in_run_set` for BOTH a depends_on entry that resolves to no file
    anywhere in the epic AND one that simply has not been scheduled yet, so a
    misspelled prerequisite read exactly like ordinary unbuilt work. It now
    reports `unresolved_reference` —
    test_unresolvable_prerequisite_withholds_and_says_so.
  * build-ticket.js carried NO depends_on / prerequisite logic of any kind,
    so it drove a dependant build-feature.js correctly withheld. It now runs
    the shared PREREQUISITE-GATE block (_shared/prerequisite-gate.js) after
    its planner — test_both_drivers_resolve_prerequisites_identically, with
    test_both_drivers_release_a_dependant_whose_prerequisite_is_done as the
    guard against a gate that withholds everything carrying a depends_on.

Every test EXECUTES a real driver's own top-level body via
harness_build_ticket_guard.mjs (through `_driver_harness.run_driver`) and
asserts on what the run actually dispatched and reported — never on a string
found in the source. Per CLAUDE.md "Gate / Workflow ACs — Verify
Behaviorally, Not by Grep".
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _driver_harness as H  # noqa: E402

GATES = ["commit"]
A_NAME = "01_a.md"
B_NAME = "02_b.md"


class _EpicPairCase(unittest.TestCase):
    """Shared scaffolding for a real two-ticket epic (A, B) driven through
    build-feature.js. Mirrors test_bo_100e_1_i.py's `_PairCase`."""

    def setUp(self):
        if not H.node_available():
            self.skipTest("node is not available on PATH")
        self._tmpdirs = []

    def tearDown(self):
        for path in self._tmpdirs:
            shutil.rmtree(path, ignore_errors=True)

    def _worktree(self) -> str:
        path = tempfile.mkdtemp(prefix="bo100e1ii_")
        self._tmpdirs.append(path)
        return path

    @staticmethod
    def _epic_subdir(name: str) -> str:
        return os.path.join("tickets", "00_inbox", "epics", name)

    @staticmethod
    def _completing(name):
        return {
            "title": name,
            "phases": GATES,
            "has_test_requirements": True,
            "results": H.phase_results({"commit": True}),
        }

    @staticmethod
    def _b_was_dispatched(observation, b_path) -> bool:
        return any(
            d.get("label") == "commit" and d.get("ticket_path") == b_path
            for d in H.phase_dispatches(observation)
        )


class TestBareSiblingFilenameResolves(_EpicPairCase):
    def test_bare_sibling_filename_prerequisite_resolves(self):
        # covers: BO-100e-1-ii
        # angle: criterion
        # A is `todo` at look 1, completes THIS run, and B's depends_on names
        # A by BARE SIBLING FILENAME ONLY ("01_a.md", no path segments at
        # all) — the exact schema-blessed spelling `goal_to_epic.py` emits
        # and the AC's own notes name. Verified GREEN against today's
        # build-feature.js (BO-3900e's resolveDependsOnPath already resolves
        # this beside B's own folder) — see module docstring.
        worktree = self._worktree()
        epic_subdir = self._epic_subdir("EPIC-BareSibling")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        a_path = H.write_ticket_record(
            worktree, A_NAME, GATES, title=A_NAME, subdir=epic_subdir,
            extra_frontmatter={"component": "build-orchestration"},
        )
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={
                "component": "build-orchestration",
                "depends_on": [A_NAME],  # bare sibling filename
            },
        )
        reads = [
            {
                "present": [{"path": a_path, "status": "todo"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": a_path, "status": "todo"}]}],
            },
            {
                "present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
            },
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}], "batches": []},
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}]},
        ]
        tickets = {a_path: self._completing(A_NAME), b_path: self._completing(B_NAME)}
        scenario = H.epic_scenario(worktree, epic_path, tickets, reads, title="EPIC-BareSibling")
        observation = H.run_driver(H.BUILD_FEATURE_JS, scenario)

        self.assertIsNone(
            observation.get("error"),
            f"the workflow body threw while executing: {observation.get('error')}",
        )
        self.assertTrue(
            self._b_was_dispatched(observation, b_path),
            "B, whose depends_on names A by BARE SIBLING FILENAME, must be "
            "released once A finishes — a prerequisite named the way the "
            "ticket schema permits must resolve to the member it names "
            f"(dispatches={H.phase_dispatches(observation)!r})",
        )


class TestRepoRelativePrerequisiteStillResolves(_EpicPairCase):
    def test_repo_relative_prerequisite_still_resolves(self):
        # covers: BO-100e-1-ii
        # angle: boundary
        # REQUIRED regression guard (this AC's own test_spec: "Expected GREEN
        # now"). The SAME epic, but B's depends_on is written repo-relative —
        # "tickets/00_inbox/epics/EPIC-.../01_a.md" — the OTHER schema-blessed
        # spelling, which already worked before this AC. Proves a fix to the
        # bare-sibling spelling does not regress this one.
        worktree = self._worktree()
        epic_subdir = self._epic_subdir("EPIC-RepoRelative")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        a_path = H.write_ticket_record(
            worktree, A_NAME, GATES, title=A_NAME, subdir=epic_subdir,
            extra_frontmatter={"component": "build-orchestration"},
        )
        repo_relative_entry = epic_subdir.replace(os.sep, "/") + "/" + A_NAME
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={
                "component": "build-orchestration",
                "depends_on": [repo_relative_entry],
            },
        )
        reads = [
            {
                "present": [{"path": a_path, "status": "todo"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": a_path, "status": "todo"}]}],
            },
            {
                "present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
            },
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}], "batches": []},
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}]},
        ]
        tickets = {a_path: self._completing(A_NAME), b_path: self._completing(B_NAME)}
        scenario = H.epic_scenario(worktree, epic_path, tickets, reads, title="EPIC-RepoRelative")
        observation = H.run_driver(H.BUILD_FEATURE_JS, scenario)

        self.assertIsNone(
            observation.get("error"),
            f"the workflow body threw while executing: {observation.get('error')}",
        )
        self.assertTrue(
            self._b_was_dispatched(observation, b_path),
            "B, whose depends_on names A by REPO-RELATIVE PATH, must still "
            "resolve and release once A finishes — widening the reader for "
            "the bare-sibling spelling must not trade away this one "
            f"(dispatches={H.phase_dispatches(observation)!r})",
        )


class TestUnresolvablePrerequisiteWithholdsAndSaysSo(_EpicPairCase):
    def test_unresolvable_prerequisite_withholds_and_says_so(self):
        # covers: BO-100e-1-ii
        # angle: boundary
        # B's depends_on names "99_nonexistent.md" — no member of this epic,
        # under either accepted spelling. TWO obligations, asserted
        # separately so a failure names exactly which one broke:
        #   (a) WITHHOLDING — B must not be dispatched. GREEN today.
        #   (b) SAYING SO — the report must distinguish an unresolved
        #       reference from ordinary unscheduled work. RED today: the
        #       eligibility gate's final `else` branch always reports
        #       `not_in_run_set`, the exact same value it would report for a
        #       real epic member that simply has not been driven yet.
        worktree = self._worktree()
        epic_subdir = self._epic_subdir("EPIC-Unresolvable")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={
                "component": "build-orchestration",
                "depends_on": ["99_nonexistent.md"],
            },
        )
        reads = [
            {
                "present": [{"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
            },
            {"present": [{"path": b_path, "status": "todo"}]},
        ]
        tickets = {b_path: self._completing(B_NAME)}
        scenario = H.epic_scenario(worktree, epic_path, tickets, reads, title="EPIC-Unresolvable")
        observation = H.run_driver(H.BUILD_FEATURE_JS, scenario)

        self.assertIsNone(
            observation.get("error"),
            f"the workflow body threw while executing: {observation.get('error')}",
        )

        # (a) WITHHOLDING.
        self.assertFalse(
            self._b_was_dispatched(observation, b_path),
            "(a) WITHHOLDING failed: B must not be dispatched when its only "
            "depends_on entry names no member of this epic "
            f"(dispatches={H.phase_dispatches(observation)!r})",
        )

        # (b) SAYING SO.
        result = observation.get("result") or {}
        unbuilt = result.get("unbuilt") or []
        b_entry = next(
            (e for e in unbuilt if isinstance(e, dict) and e.get("ticket_path") == b_path),
            {},
        )
        prerequisite_states = b_entry.get("prerequisite_states") or {}
        reported_states = set(prerequisite_states.values())
        self.assertTrue(
            reported_states and reported_states != {"not_in_run_set"},
            "(b) SAYING SO failed: an unresolvable depends_on entry (names no "
            "member of this epic under either accepted spelling) must be "
            "reported as an UNRESOLVED REFERENCE, distinguishable from "
            "ordinary work this run simply has not scheduled yet — got "
            f"prerequisite_states={prerequisite_states!r} (result={result!r})",
        )


class TestPrerequisiteDoneBeforeTheRunBeganStillReleases(_EpicPairCase):
    def test_prerequisite_done_before_the_run_began_still_releases(self):
        # covers: BO-100e-1-ii
        # angle: criterion
        # THE RESUME CASE. A's own frontmatter already reads `status: done`
        # before this run starts, so the planner OMITS it from every batch —
        # this run never drives A and never will. B names A by BARE SIBLING
        # FILENAME. Verified GREEN against today's build-feature.js: the
        # eligibility gate reads A's own record (line ~3101), resolves the
        # bare sibling correctly (BO-3900e), and finds `status: done`,
        # releasing B via the `succeeded_before_this_run` path — exactly the
        # machinery this AC's own notes say "cannot be reached while the path
        # is built wrong". It can be reached now.
        worktree = self._worktree()
        epic_subdir = self._epic_subdir("EPIC-Resume")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        a_path = H.write_ticket_record(
            worktree, A_NAME, GATES, title=A_NAME, subdir=epic_subdir,
            status="done",
            extra_frontmatter={"component": "build-orchestration"},
        )
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={
                "component": "build-orchestration",
                "depends_on": [A_NAME],  # bare sibling filename
            },
        )
        reads = [
            {
                "present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
                "already_done": [a_path],
            },
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}]},
        ]
        tickets = {
            a_path: self._completing(A_NAME),
            b_path: self._completing(B_NAME),
        }
        scenario = H.epic_scenario(worktree, epic_path, tickets, reads, title="EPIC-Resume")
        observation = H.run_driver(H.BUILD_FEATURE_JS, scenario)

        self.assertIsNone(
            observation.get("error"),
            f"the workflow body threw while executing: {observation.get('error')}",
        )
        self.assertTrue(
            self._b_was_dispatched(observation, b_path),
            "B must be released when its bare-sibling-named prerequisite A "
            "was already done BEFORE this run began — this run never drives "
            "A and never will, so demanding a verdict this run cannot hold "
            f"would make every such resumed drive unbuildable "
            f"(dispatches={H.phase_dispatches(observation)!r})",
        )


class TestBothDriversResolvePrerequisitesIdentically(unittest.TestCase):
    """BO-400a-2-ii's twin seam: build-feature.js (the epic driver) and
    build-ticket.js (the single-ticket driver) must not disagree about
    whether a ticket's prerequisite exists.

    build-ticket.js has NO depends_on / prerequisite concept of any kind
    (confirmed: zero occurrences of either word in that file) — it drives
    whatever ticket it is pointed at unconditionally. This test drives the
    SAME ticket B, carrying an unresolvable depends_on entry, through both
    drivers and asserts they reach the SAME dispatch decision. RED today:
    build-feature.js withholds B (see
    TestUnresolvablePrerequisiteWithholdsAndSaysSo above); build-ticket.js
    drives it anyway.
    """

    def setUp(self):
        if not H.node_available():
            self.skipTest("node is not available on PATH")
        self._tmpdirs = []

    def tearDown(self):
        for path in self._tmpdirs:
            shutil.rmtree(path, ignore_errors=True)

    def _worktree(self) -> str:
        path = tempfile.mkdtemp(prefix="bo100e1ii_seam_")
        self._tmpdirs.append(path)
        return path

    def test_both_drivers_resolve_prerequisites_identically(self):
        # covers: BO-100e-1-ii
        # angle: seam
        worktree = self._worktree()
        epic_subdir = os.path.join("tickets", "00_inbox", "epics", "EPIC-Seam")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={
                "component": "build-orchestration",
                "depends_on": ["99_nonexistent.md"],
            },
        )
        ticket_cfg = {
            "title": B_NAME,
            "phases": GATES,
            "has_test_requirements": True,
            "results": H.phase_results({"commit": True}),
        }

        # --- build-feature.js, as an epic member -----------------------------
        epic_reads = [
            {
                "present": [{"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
            },
            {"present": [{"path": b_path, "status": "todo"}]},
        ]
        epic_scenario = H.epic_scenario(
            worktree, epic_path, {b_path: ticket_cfg}, epic_reads, title="EPIC-Seam"
        )
        epic_observation = H.run_driver(H.BUILD_FEATURE_JS, epic_scenario)
        epic_dispatched = any(
            d.get("label") == "commit" and d.get("ticket_path") == b_path
            for d in H.phase_dispatches(epic_observation)
        )

        # --- build-ticket.js, driving B directly -----------------------------
        single_scenario = H.single_ticket_scenario(worktree, b_path, ticket_cfg)
        single_observation = H.run_driver(H.BUILD_TICKET_JS, single_scenario)
        single_dispatched = any(
            d.get("label") == "commit" and d.get("ticket_path") == b_path
            for d in H.phase_dispatches(single_observation)
        )

        # Both bodies must have RUN to a decision: a driver that threw would
        # dispatch nothing and satisfy the equality below vacuously.
        self.assertIsNone(epic_observation.get("error"), epic_observation.get("error"))
        self.assertIsNone(single_observation.get("error"), single_observation.get("error"))
        self.assertEqual(
            epic_dispatched,
            single_dispatched,
            "build-feature.js and build-ticket.js must reach the SAME "
            "decision about whether B — whose only depends_on entry names no "
            "member of the epic — may be dispatched. build-feature.js's own "
            f"dispatches={H.phase_dispatches(epic_observation)!r}; "
            f"build-ticket.js's own dispatches="
            f"{H.phase_dispatches(single_observation)!r}",
        )
        self.assertFalse(single_dispatched, "the unresolvable prerequisite must withhold B")
        single_result = single_observation.get("result") or {}
        self.assertEqual(
            set((single_result.get("prerequisite_states") or {}).values()),
            {"unresolved_reference"},
            f"build-ticket.js must report the SAME state build-feature.js does (result={single_result!r})",
        )
        self.assertEqual(single_result.get("unresolved_references"), ["99_nonexistent.md"])

    def test_both_drivers_release_a_dependant_whose_prerequisite_is_done(self):
        # covers: BO-100e-1-ii
        # angle: seam
        # The positive half of the twin seam: A is already `status: done` and B
        # names it by BARE SIBLING FILENAME. Both drivers must RELEASE B — a
        # single-ticket gate that withheld everything carrying a depends_on
        # would pass the unresolvable case above and still be wrong.
        worktree = self._worktree()
        epic_subdir = os.path.join("tickets", "00_inbox", "epics", "EPIC-SeamDone")
        epic_path = os.path.join(worktree, epic_subdir)
        os.makedirs(epic_path, exist_ok=True)
        a_path = H.write_ticket_record(
            worktree, A_NAME, GATES, title=A_NAME, subdir=epic_subdir, status="done",
            extra_frontmatter={"component": "build-orchestration"},
        )
        b_path = H.write_ticket_record(
            worktree, B_NAME, GATES, title=B_NAME, subdir=epic_subdir,
            extra_frontmatter={"component": "build-orchestration", "depends_on": [A_NAME]},
        )
        ticket_cfg = {
            "title": B_NAME,
            "phases": GATES,
            "has_test_requirements": True,
            "results": H.phase_results({"commit": True}),
        }
        epic_reads = [
            {
                "present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "todo"}],
                "batches": [{"batch_number": 1, "tickets": [{"path": b_path, "status": "todo"}]}],
                "already_done": [a_path],
            },
            {"present": [{"path": a_path, "status": "done"}, {"path": b_path, "status": "done"}]},
        ]
        epic_observation = H.run_driver(
            H.BUILD_FEATURE_JS,
            H.epic_scenario(worktree, epic_path, {a_path: ticket_cfg, b_path: ticket_cfg}, epic_reads, title="EPIC-SeamDone"),
        )
        single_scenario = H.single_ticket_scenario(worktree, b_path, ticket_cfg)
        # The harness answers a record read-back only for paths it knows; A is
        # made known so the gate's read of A's real on-disk record succeeds. A
        # is never driven by build-ticket.js — it is pointed at B alone.
        single_scenario["tickets"][a_path] = ticket_cfg
        single_observation = H.run_driver(H.BUILD_TICKET_JS, single_scenario)
        self.assertIsNone(epic_observation.get("error"), epic_observation.get("error"))
        self.assertIsNone(single_observation.get("error"), single_observation.get("error"))
        for name, observation in (("build-feature.js", epic_observation), ("build-ticket.js", single_observation)):
            self.assertTrue(
                any(d.get("label") == "commit" and d.get("ticket_path") == b_path for d in H.phase_dispatches(observation)),
                f"{name} must release B once its bare-sibling prerequisite is done "
                f"(dispatches={H.phase_dispatches(observation)!r})",
            )


if __name__ == "__main__":
    unittest.main()
