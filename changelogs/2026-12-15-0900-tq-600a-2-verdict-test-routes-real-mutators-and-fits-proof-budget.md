---
title: "TQ-600a-2 verdict test now routes the real mutating tests through the plugin, runs in about two minutes, and TQ-600a-2 is done"
date: "2026-12-15"
time: "09:00"
type: manual
components:
  - testing_quality
summary: "The TQ-600a-2 verdict-preservation test took about 685 s, so the proof-of-done gate (about 330 s per linked file) could not verify it. It also never routed a single test through the shared-layout plugin, because no test_bp_900g_8* test declares a marker or requests the layout. The new test declares each real mutating test a shared_layout_mutator that requests the layout and runs every test in its own child session, with and without the plugin, all concurrently. It runs in about 134 s and fails when routing hands a mutator the shared root. TQ-600a-2 is marked done."
description: "unit_tests/suite_performance/test_tq_600a_2.py: TestVerdictPreservation replaced. Population: every test_bp_900g_8* test that builds a scratch package copy (build_synthetic_full_package / _copy_package_tree), found by AST, currently 9. Each one runs in two child sessions, baseline (-p no:<plugin>) and plugin, through a small injected plugin that adds the shared_layout_mutator marker and, in the plugin arm, an autouse fixture requesting shared_reference_layout. The layout's production is stubbed, because these tests deploy only scratch copies they build themselves. Compared per test: outcome and reason text, child exit status, the routing summary line, no MISROUTED line, the handed root is not the shared root, and the roots are pairwise distinct. The _MANUAL suffix is dropped. AC store: TQ-600a-2 work_status todo -> done via mark_ac_done.py."
commits:
breaking: false
---

## Entry

The TQ-600a-2 check that the shared-layout plugin never changes a mutating test's verdict
ran the real `test_bp_900g_8*.py` files twice, once with the plugin and once without. That
took about 685 s against a proof-of-done budget of about 330 s, so the AC could not be
marked done.

Measuring it showed a second problem. None of those tests declares a routing marker or
requests the shared layout, so the plugin never routed any of them. With the routing
deliberately broken, a real mutating test still passed, and the plugin reported
`declared_mutators=0`. The old comparison could not have failed.

The new test declares each real mutating test a `shared_layout_mutator` that requests the
layout. It runs each test in its own child session, with and without the plugin, all at the
same time. Per test it compares the outcome, the named reason, the run's exit status and
which root the test was handed. It runs in about two minutes. With routing broken so that
mutators get the shared root, it fails. It now runs in CI as well, and TQ-600a-2 is done.
