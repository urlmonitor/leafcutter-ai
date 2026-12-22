---
title: The linkage integrity check now blocks CI, with a shrink-only baseline for old coverage debt
date: "2026-12-22"
time: "09:36"
type: manual
components:
  - testing_quality
summary: "CI now fails on a dangling covers tag or on a done leaf code AC without a test that is not in the committed baseline."
description: "TQ-100c-3. The linkage integrity check in the proof-of-done job runs without --report-only. Zero-coverage is limited to done L2/L3 code/schema ACs. Today's 87 untested ACs are listed in config/linkage_integrity_baseline.json, which may only shrink: a listed AC that gains a test fails until its entry is removed. The dangling covers tags in the test tree were fixed (renamed to the existing AC id) or turned into refs: comments (KI, ADR and ticket-local ids). Closes TQ-100c and TQ-100."
breaking: false
---

## Entry

The linkage integrity check now blocks CI. A test whose `# covers:` tag names no AC fails the build, and so does a done leaf code AC with no covering test, unless that AC is listed in `config/linkage_integrity_baseline.json`. The baseline holds today's 87 untested ACs (backfill stays with BO-2500f) and can only shrink. Remove an entry when its AC gets a test, or CI fails. `--report-only` stays available on the command line. This closes the trustworthy test gate (TQ-100).
