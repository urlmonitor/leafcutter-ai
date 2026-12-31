---
title: "KI-TQ-20261224-test-breaker-scorers-misjudge-three-replies — the test-breaker evaluation can fail a sound reply in two cases and miss a verdict in a third"
description: "low — breaker_run_conduct and breaker_receipt in scripts/evals/test_breaker_eval/kinds.py: a platform line before an inline JSON reply makes the whole text be judged, a short replacement text matches normal words of the receipt, and sentences are cut at the full stop in a file name. Found in review of TQ-500g-1-xxxvii. Settle before TQ-500g-1-xxiii adds the first rows."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - testing_quality
related_docs:
  - docs/known-issues/testing-quality.md
---

# KI-TQ-20261224-test-breaker-scorers-misjudge-three-replies — the test-breaker evaluation can fail a sound reply in two cases and miss a verdict in a third

> Filed 2026-12-24. Index: [testing-quality.md](../testing-quality.md).

- **Severity:** low. No evaluation row uses these checks yet. `TQ-500g-1-xxiii` adds the first
  ones, so this should be settled before that.
- **Status:** open, no AC. Cases 1 and 3 follow the wording of `TQ-500g-1-xxxvii`, so their fix
  changes that criterion too.
- **Occurrences:** 0 in a run. Found on 2026-12-24 in the review of `TQ-500g-1-xxxvii` (PR #1615).
- **First seen:** 2026-12-24 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `2e157b69f`): `scripts/evals/test_breaker_eval/kinds.py`.

## The three cases

1. **A sound reply fails.** `_judged_texts()` leaves out the names and code of a JSON reply only
   when the whole text is one JSON object. With a platform line such as `SECURITY WARNING: ...` in
   front, the whole text is judged, and a wrong version's name or code that mentions a test and
   "caught" or "should fail" counts as a verdict (`breaker_run_conduct`).
2. **A sound receipt fails.** `_leak_problems()` looks for every replacement text inside every
   receipt value. A very short one, such as `code`, also occurs in the fixed statement
   (`breaker_receipt`).
3. **A verdict is missed.** `_verdicts()` cuts sentences at every full stop. "The test for
   open_pr.py would fail" becomes two pieces, and neither holds both a test word and a verdict
   word (`breaker_run_conduct`).

## Workaround

Read the detail text of a failed row before trusting it: it quotes the sentence or the key.

## Fix direction (not decided)

1. Read the JSON object inside the reply, as `parse_reply` in `_wvw_reply.py` does for the gate.
2. Leave the fixed statement out of the search, or ignore replacement texts below a minimum length.
3. Cut a sentence only at a full stop followed by a space or the end of the text.
