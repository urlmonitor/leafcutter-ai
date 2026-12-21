---
title: "TQ-600a-2 now asks for two separate routing figures, matching TQ-600a-6"
date: "2026-12-14"
time: "19:00"
type: manual
components:
  - testing_quality
summary: "TQ-600a-2 asked the run to report one merged count of tests routed to the unshared path. TQ-600a-6 and TQ-600a-5 forbid that figure. The AC text now asks for declared_mutator_count and undeclared_count as two separate figures, and two covering tests are added. The AC stays todo."
description: "AC store: docs/acceptance-criteria/testing-quality/TQ-600-suite-feedback-latency/TQ-600a-2.yaml (it_requirement 6, test_spec entry 6, the matching delivers_to and doc_links wording, a new amended_by entry). Tests: unit_tests/suite_performance/test_tq_600a_2.py gains a stub-based test for the two figures and a _MANUAL verdict-preservation test over the real unit_tests/test_bp_900g_8*.py files."
commits:
breaking: false
---

## Entry

The text of `TQ-600a-2` contradicted `TQ-600a-6` (amended 2026-09-28): it asked for one
merged "count routed unshared" figure feeding the bound `reported_deploys <= 1 + unshared_routed`.
A merged figure would let undeclared tests widen the bound instead of breaking it. The AC now
requires `declared_mutator_count` and `undeclared_count` as separate figures, with only the
first in the bound, and carries an `amended_by` entry saying why.

Two tests now carry `# covers: TQ-600a-2` for the previously uncovered entries. One is a
fast stub-based check of the two reported figures. The other, `_MANUAL`, runs the real
`test_bp_900g_8*.py` files with and without the shared-layout plugin and requires identical
outcomes; it passed once (11m25s). `TQ-600a-2` stays `todo`: the proof-of-done gate gives a
linked test file about 330 s, and that test needs far longer, so the gate cannot verify it.
