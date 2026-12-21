---
title: "Shipped features are always protected, and protection can't be quietly removed"
date: "2026-12-21"
time: "16:16"
type: manual
components:
  - testing_quality
summary: "A test covering a done AC can no longer mark itself expected-to-fail or skip itself unconditionally, and a new linkage check reports broken covers tags, done ACs without tests and done ACs set back while their test fails."
description: "TQ-100c-1, -1-i, -2, -2-i, -2-ii. The pytest AC plugin reports a done-AC test as failed when an xfail marker, an in-test pytest.xfail() call or an unconditional skip marker would have softened it; conditional skipif and in-test pytest.skip() stay allowed as environment skips, and the known-failing allowlist (TQ-100d) remains the only sanctioned escape. The linkage integrity check gains two violation classes (done AC with zero covering tests; done to not-done downgrade, read from git history, while a covering test fails) and a --report-only flag, and runs report-only in CI. Switching it to blocking after the store is cleaned is TQ-100c-3."
breaking: false
---

## Entry

- **Self-downgrade refused (TQ-100c-2):** for a test whose covers tag names a done AC, an `xfail` marker, a `pytest.xfail()` call or a bare `skip` marker now ends as a failure that names the AC. `skipif` and `pytest.skip()` remain allowed.
- **Linkage integrity check (TQ-100c-2-i, -2-ii):** `python -m scripts.ac_store.linkage_integrity_check --test-root . --ac-store-root docs/acceptance-criteria` now also reports done ACs with no covering test and done ACs set back to not-done while a covering test fails. The downgrade check reads only the AC files changed since the merge-base.
- **CI:** the check runs report-only in the proof-of-done job. On 2026-12-21 it reports 412 violations (166 dangling tags, 246 done ACs without a test); cleaning those up and switching to blocking is TQ-100c-3.
