---
title: "The wrong-version gate reuses each wrong version it has prepared and checked, instead of testing a new guess every run"
date: "2026-10-30"
time: "18:00"
type: manual
components:
  - build_orchestration
  - testing_quality
  - ac_store
summary: "Pins: once a named wrong version is prepared and passes its checks for a piece of work, every later run applies the same replacement to the current code. Pins are re-checked before use, can be cleared by an operator, can be overridden by an AC-declared replacement, and every verdict row names the alteration it judged."
description: "EPIC-OnceANamedWrongVersionIsPreparedAnd, eight tickets (TQ-500f-2-iii, TQ-500g-1-xi to -xvii) and two fixes to already-committed tickets found by the gates (a test that starts a child process keeps its run verdict; the pin load check registers the module before executing it). ADR-079, ADR-080; reference page docs/reference/wrong-version-pins.md."
adrs:
  - docs/architecture/adrs/ADR-079-wrong-version-pins-replay-replacements-per-work.md
  - docs/architecture/adrs/ADR-080-declared-replacement-wins-over-pin-and-preparer.md
commits:
  - be35fa963
  - c4bb81f32
  - 00cbfe733
  - 5211dbe4e
  - fde974ed6
  - c443b9894
  - 82877f13b
  - f04fd969f
  - 7fa2b12e6
  - 1be0875c3
  - 6e4bc0c19
breaking: false
---

## Entry

**Why.** The test-breaker turned each `must_catch` name into code afresh on every run, so a test
proven to catch a name in one round could be judged a survivor against a different guess in the
next, and the gate could not converge (measured in
`docs/analysis/2026-10-23-the-wrong-version-gate-tests-a-different-guess-each-run.md`).

**What changed.**

- **Pins (TQ-500g-1-xi).** A prepared name whose every verdict row is caught or survived is pinned
  under `<git-dir>/leafcutter/pins/<work-key>.json` and rebuilt from the current code on later runs.
  `list --work-key` reports `to_prepare`; the routes ask the test-breaker only for those names. A
  failed pin write fails the gate.
- **When a name is re-asked (TQ-500g-1-xii).** Only a new name, a pin whose old text no longer
  matches, or a reworded name goes back to the test-breaker.
- **Checks before use (TQ-500g-1-xiii).** Scope, old text exactly once, changes something, loads, and
  a naming test runs a changed line. A failing pin is re-prepared, never used and never dropped.
- **Effect check (TQ-500g-1-xiv).** A test that runs no line a wrong version changes reads
  `not_executed` (unfinished), not survived. A test that starts a child process keeps its run
  verdict, because the trace cannot see the child.
- **Row identity and kept manifests (TQ-500g-1-xv).** Every row carries `alteration_id`, `source` and
  `replacements`; earlier manifests move to `history/<NNNN>/`.
- **Operator reset (TQ-500g-1-xvi).** `wrong_version_writer.py reset --work-key <key> [--name <n>]`.
- **Declared replacements (TQ-500g-1-xvii).** A `test_spec` entry may declare the exact replacement:
  declared > pinned > prepared.
- **Test designer (TQ-500f-2-iii).** A name that describes a defect in a test is kept out of
  `must_catch`.
