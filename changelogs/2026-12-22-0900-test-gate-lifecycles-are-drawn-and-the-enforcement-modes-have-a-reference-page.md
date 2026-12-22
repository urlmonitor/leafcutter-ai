---
title: Test gate lifecycles are drawn and the enforcement modes have a reference page
date: "2026-12-22"
time: "09:00"
type: manual
components:
  - testing_quality
summary: "Two state diagrams and a reference page document the trustworthy test gate; TQ-100a, b, d and e are closed."
description: "Docs for TQ-100b-3, TQ-100d-2 and TQ-100e-2 (branch fastlane/tq-100-docs): c3-039 tagged-test lifecycle, c3-040 allowlist entry lifecycle, docs/reference/test-enforcement-modes.md. Two known issues filed. TQ-100a, TQ-100b, TQ-100d and TQ-100e marked done."
breaking: false
---

## Entry

- A state diagram (c3-039) shows when a tagged test is informational, when it
  blocks, and what happens when its covers tag names no AC.
- A state diagram (c3-040) shows when a known-failing allowlist entry exempts its
  test and when it is flagged for removal.
- `docs/reference/test-enforcement-modes.md` lists the three enforcement modes,
  how to select one and what each does to a test run.
- Two known issues were filed: an allowlist entry whose test never runs is never
  flagged, and a test whose covers tag names no AC can still downgrade itself.
