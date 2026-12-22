---
title: "KI-TQ-20261222-unlinked-test-can-still-downgrade-itself — a test whose covers tag names no AC can still turn its failure informational with an xfail or skip marker"
description: "medium — the self-downgrade refusal added in TQ-100c-2 fires only when the covering AC is done; a test whose covers tag resolves to no AC (unlinked-enforced) keeps its xfail marker, pytest.xfail() call or bare skip, so the fail-safe state can be left silently"
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-22'
components:
  - testing_quality
related_docs:
  - docs/known-issues/testing-quality.md
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100c-2.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-1.yaml
  - docs/architecture/diagrams/c3-039-tagged-test-enforcement-lifecycle-states.md
---

# KI-TQ-20261222-unlinked-test-can-still-downgrade-itself — a test whose covers tag names no AC can still turn its failure informational with an xfail or skip marker

> Filed 2026-12-22. Index: [testing-quality.md](../testing-quality.md).

- **Severity:** medium. Unlinked-enforced is meant to be the fail-safe state; a test in it can still stop blocking without any notice.
- **Status:** open, no AC. Found while drawing the TQ-100b-3 test lifecycle state diagram. TQ-100c-2 only promises the refusal for done ACs, so this is a gap in the fail-safe, not a regression.
- **Occurrences:** 1 (code reading, 2026-12-22).
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-22
- **Where:** `scripts/ac_store/pytest_ac_enforcement.py` (`_refuse_self_downgrade`).

## Symptom

A test tagged `# covers: XX-999` (no such AC) and marked `@pytest.mark.xfail` fails. The run reports XFAIL and stays green. The same test with a done AC is forced to FAILED.

## Mechanism

`_refuse_self_downgrade` returns early unless `_get_ac_cache().get(ac_id) == "done"`. For an unknown id the lookup is `None`, so the downgrade stands. The dangling tag is recorded only on a real failure path, which the xfail bypasses.

## Fix direction

Treat a tag that resolves to no AC like a done AC in `_refuse_self_downgrade` (refuse the downgrade and name the dangling id), and add a test next to the TQ-100c-2 ones.
