---
title: "KI-TQ-20261221-tag-readers-disagree-on-literal-and-docstring-text — the done-proof reader is position-aware, the other three covers readers are not, and the parity check cannot see it"
description: "medium — after TQ-100b-4-ii the done-proof reader (R1) ignores covers text inside string literals and non-leading docstring rows; R1f, R2 and R3 still count it, and check_coverage_tag_parity.py compares only the four regexes per marker line, so it reports ok. TypeScript scanning was not made position-aware and reports no malformed tags."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - testing_quality
related_docs:
  - docs/known-issues/testing-quality.md
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-4-ii.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100b-5.yaml
---

# KI-TQ-20261221-tag-readers-disagree-on-literal-and-docstring-text — the parity check is blind to position

> Filed 2026-12-21. Index: [testing-quality.md](../testing-quality.md). Filename severity is the
> three-level index bucket (`medium`); the original grading is the `**Severity:**` line below.

- **Severity:** medium. The readers give different answers for the same file, and the guard that
  exists to catch that says they agree.
- **Status:** open, no AC. Found by the code review of TQ-100b-4-i/-ii (findings M-2 and M-3).
- **Occurrences:** 1 (code review plus a probe, 2026-12-21).
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `scripts/ac_store/test_enforcement.py` (`read_tag_lines`, R1);
  `templates/scripts/commit_guardian/check_done_proof.py` (R1f fallback regex),
  `check_test_ac_tags.py` (R2, regex over the whole docstring), `check_ac_coverage.py` (R3,
  `finditer` over the whole file content); `check_coverage_tag_parity.py`;
  `scripts/ac_store/_done_proof_tag_scan.py` (`_scan_single_ts_file`).

## Symptom

A fixture line `# covers: ACS-999z-9` inside a string literal yields no tag for the done-proof
reader and a tag for the coverage reader. A docstring whose tag block follows prose (for example
`unit_tests/test_final_gate_edit_fallthrough.py`, ACD-300c-3) is "tagged" for the commit hook (R2)
and unlinked for done-proof (R1). `python scripts/commit_guardian/check_coverage_tag_parity.py
--test-root .` still prints `"disagreements": [], "ok": true`.

## Mechanism

TQ-100b-4-ii made R1 parse each file and count a covers marker only in a real comment or in a
docstring led by the marker. The other three readers still match raw text. The parity check
compares the four compiled patterns per marker line, so a difference that lies in position or
literal context, not in the pattern, is outside what it can see. TypeScript files still go through
the line regex: `// covers:` text inside a TS string counts, and a malformed TS tag is not
reported (`malformed_tags` is Python-only).

## Fix direction

Either move R1f, R2 and R3 onto the shared `read_tag_lines` position rule, or extend the parity
check to compare each reader's per-file answer instead of its regex. Decide whether TS needs the
same position rule. Then state in the docs which docstring form counts.
