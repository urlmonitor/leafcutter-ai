---
title: "KI-ACS-20261217-composite-child-status-precommit-vs-ci — the pre-commit done-proof gate and the CI done-proof gate judge a composite's children by different rules, so the same done composite can pass one and fail the other"
description: "medium. The pre-commit path requires every live child of a done composite to be work_status done and fails closed on a child id that does not resolve. The CI path ignores the children's work_status and skips unresolvable ids. Found by reading the code on 2026-12-17; not yet reproduced with a fixture."
type: reference
category: reference
status: active
created: '2026-12-17'
last_updated: '2026-12-17'
components:
  - ac_store
related_docs:
  - docs/known-issues/ac-store.md
  - docs/known-issues/README.md
---

# KI-ACS-20261217-composite-child-status-precommit-vs-ci — the pre-commit done-proof gate and the CI done-proof gate judge a composite's children by different rules, so the same done composite can pass one and fail the other

> One known issue. Index: [ac-store.md](../ac-store.md).
> Filename severity is the three-level index bucket (`low`); the
> original grading is the `**Severity:**` line below, unchanged.

- **Severity:** medium. The two gates that decide whether a composite AC may be `done` disagree in both directions. The weaker side is the CI gate, which is the required check.
- **Status:** open. Found by reading the code while checking whether TQ-400f (closed unbuilt, PR #643) should be carried over. No fixture reproduces it yet.
- **Occurrences:** 1 (code reading, 2026-12-17)
- **First seen:** 2026-12-17 · **Last seen:** 2026-12-17
- **Where:** `scripts/ac_store/_done_proof_composite.py`. The pre-commit path is `_unproven_composite_children()` → `_judge_child()`. It is used by `scripts/commit_guardian/check_done_proof.py`, `mark_ac_done.py`, `untagged_done_count.py` and `check_ticket_ac_status_parity.py`. The CI path is `_verify_composite_eligible()` → `_resolve_all_child_ids()`, reached from `done_proof.py` via `_done_proof_phase_helpers.py`.

**Two differences.**

1. **Child `work_status`.** `_judge_child()` reports a live child that is not `work_status: done` as unproven. `_resolve_all_child_ids()` and `_verify_composite_eligible()` never read `work_status`. They only ask whether each leaf descendant has a covers tag (or a waiver) and whether the linked tests pass. So a done composite with a `todo` child that already has a passing covers-tagged test is refused at pre-commit and accepted in CI.
2. **Unresolvable child ids.** `_judge_child()` reports a child id with no record in the store as unproven, failing closed. `_resolve_all_child_ids()` skips an entry that does not resolve in the status map ("An entry that does not resolve in *ac_status_map* is skipped entirely"). A composite whose only unresolvable child is a typo therefore loses nothing in CI, as long as another live child resolves.

The `_composite_child_ids()` docstring says it is shared "so the two never disagree". That holds for *which* `covered_by` entries count as children. It does not hold for how each child is judged.

**Why it has not bitten yet.** Pre-commit runs on every local commit, so the stricter rule usually catches the case first. CI's version matters when the parent is changed without the hooks: a merge commit, a bulk script, or a branch whose hooks were not active (see "Workspace pre-commit config" in `CLAUDE.md`).

**Fix direction.** Decide which rule is right. The ACD-400a falsely-done-composite history argues for the stricter one: a composite is done only when every live child is done. Then make `_verify_composite_eligible()` apply the same per-child judgement, ideally by calling the shared helper rather than re-deriving it. Pin it with one fixture run through both paths: a done L1 with one done, tagged L2 and one `todo` L2 that has a passing tag, plus a variant with a dangling child id. Both paths must give the same verdict. This is the same fast-versus-authoritative drift as KI-ACS-20260914-composite-proof-drops-path-leaves, on a different axis.

**Pattern:** two gates share the code that picks the children, and each judges those children with its own rules.
