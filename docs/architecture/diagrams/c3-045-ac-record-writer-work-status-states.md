---
title: "AC-Record Writer — work_status States and the Done Guard"
description: "L3 state view of one requirement's work_status as the AC-record writer (scripts/ac_store/ac_record.py) changes it: todo, in_progress and done, every transition the writer allows, and the one guard. Only a move into done is guarded. The writer itself obtains a passing done-proof verdict at write time from the oracle check_done_proof uses, and the composite rule sits inside that verdict. A refused move into done leaves the state as it was. Every other move needs no proof. Each arrow names the callers that trigger it after the ACS-1800g migration."
type: architecture
flight_level: L3-Component
diagram_type: state
status: draft
parent: docs/architecture/components/phantom-done-prevention.md
created: 2026-12-23
last_updated: 2026-12-28
source_ticket: null
components:
  - ac_store
related_docs:
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-1.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-1-i.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-2.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-4.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-5.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800g-1.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800g-1-i.yaml
  - docs/architecture/diagrams/c3-done-proof-evaluation-sequence.md
related_code:
  - scripts/ac_store/ac_record.py
  - scripts/ac_store/_ac_record_done.py
  - scripts/ac_store/done_proof.py
  - scripts/ac_store/_done_proof_composite.py
  - config/ac_store_schema.json
  - config/ac_record_protected_fields.json
tags:
  - ac-store
  - work-status
  - done-proof
  - phantom-done
  - ACS-1800e-5
---

# AC-Record Writer — work_status States and the Done Guard

This page answers one question: **which `work_status` changes does the AC-record writer
allow, and which of them needs proof?**

The answer: only a move **into `done`**. Every other move lands without any proof.

The writer is `scripts/ac_store/ac_record.py` (command `set-field` / `add-item`, functions
`set_field` / `add_item`). Its done gate is `scripts/ac_store/_ac_record_done.py`. The gate
does not look at what the caller typed. It looks at the value the record would load after the
change (`needs_verdict`). If that value is `done` and the record is not `done` now, the
writer asks the done-proof oracle itself, at write time. That oracle is
`done_proof.verify_done_eligible`, the same one `check_done_proof` uses. A caller's say-so,
option, environment variable or verdict cannot stand in for it.

```mermaid
stateDiagram-v2
    state "todo - not built yet" as todo
    state "in_progress - claimed, being built" as in_progress
    state "done - recorded as finished" as done
    state gate_from_todo <<choice>>
    state gate_from_in_progress <<choice>>

    todo --> in_progress : unguarded - fast lane claim, or mark_ac_done after a composite done is refused - finalize, build-ac, ac-fulfillment-gate
    in_progress --> todo : unguarded - fast lane release
    todo --> gate_from_todo : set done - finalize close step, build-ac and ac-fulfillment-gate, all through mark_ac_done
    in_progress --> gate_from_in_progress : set done - fast lane mark-done, or finalize, build-ac and ac-fulfillment-gate through mark_ac_done
    gate_from_todo --> done : GUARD passes - the writer's own verdict is eligible
    gate_from_todo --> todo : GUARD fails - refused, nothing written, state unchanged
    gate_from_in_progress --> done : GUARD passes - the writer's own verdict is eligible
    gate_from_in_progress --> in_progress : GUARD fails - refused, nothing written, state unchanged
    done --> todo : unguarded - no migrated caller, a direct set-field call such as a demotion
    done --> in_progress : unguarded - no migrated caller, a direct set-field call

    note right of done
        GUARD on every arrow into done.
        The writer obtains the done-proof verdict itself, at write time,
        from done_proof.verify_done_eligible, the oracle check_done_proof uses.
        Composite rule inside the verdict - while any child is unfinished,
        eligible is false and the move is refused.
        An unavailable verdict is a refusal, never a pass.
    end note
    note left of todo : not_started and an empty value behave as todo
```

Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)

See also: [Done-Proof Evaluation — sequence](c3-done-proof-evaluation-sequence.md) (what the
oracle does inside the guard) and
[ACS-1800e — finished means proven](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e.yaml)
(the requirement this diagram draws).

## The guard on moves into done

The two diamonds are the same guard. It is drawn twice so that a refusal visibly returns to
the state it came from.

| Step | What the writer does | Code |
|---|---|---|
| Trigger | The candidate record loads `work_status: done` and the current record does not | `_ac_record_done.needs_verdict` (`_ac_record_done.py:63-65`), called in `ac_record._verdict_before_lock` |
| Verdict, before the lock | Snapshots the target and its `covered_by` closure, finds the test root by walking up for `.git`, and asks the oracle in a scrubbed child process | `_ac_record_done.prepare` (`_ac_record_done.py:180-191`), `obtain_verdict` (`:136-146`), `oracle_child_main` calling `done_proof.verify_done_eligible` |
| Composite rule | Inside the verdict: a record with unfinished `covered_by` children gets `eligible: false` and names them in `unfinished_children` | `_done_proof_composite._verify_composite_eligible`, reached from `done_proof.verify_done_eligible` |
| Refusal | `eligible` is false, or the verdict cannot be obtained: `refused_done_proof` with the verdict's reason | `_ac_record_done.py:189-190`; test tree not found `:184-186`; oracle error, timeout or malformed answer `_unavailable` (`:115-116`, `:119-133`) |
| Recheck, under the lock | A record in the snapshot changed after the verdict: `refused_changed_after_read` | `_ac_record_done.recheck` (`:194-200`), called by `ac_record._gate_under_lock` |
| No verdict held | The record became a done candidate only after the first read: `refused_changed_after_read` | `ac_record._require_gate` |
| Landing | Only then is the record swapped in. The answer carries the verdict | `guard.swap_in` and the verdict in the answer, both in `ac_record._change_locked` |

Every refusal is raised before `guard.swap_in`, so the file stays byte-identical and the
state stays where it was. The protected-fields list marks `work_status: done` as
`requires: done_proof` (`config/ac_record_protected_fields.json`). The authority check skips
that entry on purpose (`_ac_record_authority.py:211-212`), because the done gate above is
what enforces it.

## The transitions

The callers are the ones that reach the writer after the ACS-1800g migration
([ACS-1800g-1](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800g-1.yaml)
for `mark_ac_done` and the finalize close step,
[ACS-1800g-1-i](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800g-1-i.yaml)
for the fast lane). **That migration is not built yet.** Today the fast lane still writes
through `_fl_lifecycle._update_ac_work_status` and `mark_ac_done.py` through its own
`_set_work_status`.

| From | To | Guard | Callers after migration | Code that allows or guards it | Proven by |
|---|---|---|---|---|---|
| todo | in_progress | none | fast lane claim (`claim_build_set`); `mark_ac_done` when the writer refuses `done` on a composite with unfinished children (finalize, build-ac, ac-fulfillment-gate) | `needs_verdict` is false, so `ac_record._verdict_before_lock` returns `None` and `ac_record._require_gate` passes | `test_acs_1800e_1_i.py::test_todo_to_in_progress_and_back_land_with_the_oracle_rigged_to_fail`, `::test_the_oracle_was_not_called_for_non_done_transitions` |
| in_progress | todo | none | fast lane release (`release_claim`) | as above | the same two tests |
| todo | done | writer's own passing verdict | finalize close step, build-ac agent, ac-fulfillment-gate agent, all through `mark_ac_done.py` | `ac_record._verdict_before_lock` → `prepare`; `ac_record._gate_under_lock` → `recheck` | `test_acs_1800e_1.py::test_passing_verdict_writes_done_and_work_status_loads_done`; `test_acs_1800e_2.py::test_passing_tagged_test_lets_the_same_request_land`; `test_acs_1800e_4.py::test_proven_child_done_lands_for_the_child`, `::test_composite_lands_once_both_children_are_done_and_proven` |
| todo | todo (refused) | guard fails | the same callers | `Refusal("refused_done_proof")` (`_ac_record_done.py:190`) or `refused_changed_after_read` (`:199`, `ac_record._require_gate`) | `test_acs_1800e_1.py::test_done_request_consults_the_real_oracle_at_write_time_with_the_store_and_test_root_check_done_proof_uses`, `::test_record_is_byte_identical_after_every_spelling_request`; `test_acs_1800e_2.py::test_each_unavailable_or_failing_verdict_state_is_refused_naming_the_state`, `::test_record_is_byte_identical_after_each_of_the_four_refusals`; `test_acs_1800e_4.py::test_composite_with_an_unfinished_child_is_refused_naming_that_child`, `::test_parent_file_is_byte_identical_after_the_refusal` |
| in_progress | done | writer's own passing verdict | fast lane mark-done (`mark_done_built_acs`, after the lane's own green gate); finalize, build-ac, ac-fulfillment-gate through `mark_ac_done.py` | the same path as todo → done: `needs_verdict` reads only "candidate is done, current is not" | no test starts from in_progress; the guard path is the same code as todo → done |
| in_progress | in_progress (refused) | guard fails | the same callers | as todo (refused) | no test starts from in_progress |
| done | todo | none | no migrated caller; a direct `set-field` call, such as a demotion (TQ-400b) | `needs_verdict` is false because the candidate is not `done` (`_ac_record_done.py:65`) | `test_acs_1800e_1_i.py::test_demotion_from_done_to_todo_lands_without_an_oracle_call`, `::test_demotion_does_not_start_the_oracle` |
| done | in_progress | none | no migrated caller; a direct `set-field` call | as done → todo | no direct test; same branch as done → todo |

**Not drawn as arrows.** Asking for the value a record already holds (for example `done`
on a `done` record) answers `already_set`, writes nothing and asks no oracle: `needs_verdict`
is false because the current value is already `done` (`_ac_record_done.py:65`), and
`ac_record._change_locked` answers before any write. A value outside the
schema enum (`config/ac_store_schema.json`, `work_status`: `not_started`, `todo`,
`in_progress`, `done`, or null) is refused as `refused_value_not_allowed` before the done
gate runs.

## Agreement with ACS-1800e-1-i and ACS-1800e-2

| Scenario | Transition it exercises | Guard in the scenario | Guard in the diagram |
|---|---|---|---|
| ACS-1800e-1-i, scenario 1 | todo → in_progress, in_progress → todo | none (oracle not called) | none |
| ACS-1800e-1-i, scenario 2 | done → todo | none (oracle not called) | none |
| ACS-1800e-2, scenario 1 (failing test, no linked test, test tree not found, proof check error) | todo → done, refused | verdict fails, file byte-identical | GUARD fails, back to todo |
| ACS-1800e-2, scenario 2 (passing tagged test) | todo → done | verdict passes | GUARD passes |

## Legend

| Element | Meaning |
|---|---|
| Rounded box | A `work_status` value one record can hold. The text after the dash says what it means |
| Diamond | The done guard. Every arrow into `done` passes through it |
| Arrow labelled "unguarded" | The writer lands this change without asking for any proof |
| Arrow labelled "GUARD passes" or "GUARD fails" | The outcome of the writer's own done-proof verdict |
| Arrow from a diamond back to the state it came from | A refused move into `done`. Nothing is written |
| Text after "unguarded -" or "set done -" | The callers that trigger the move after the ACS-1800g migration |
| Note | A rule that applies to the state it is attached to |

## Cross-Links

- Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)
- Writer: `scripts/ac_store/ac_record.py`
- Done gate: `scripts/ac_store/_ac_record_done.py`
- Oracle: `scripts/ac_store/done_proof.py`, composite rule in `scripts/ac_store/_done_proof_composite.py`
- Requirement: [ACS-1800e](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e.yaml),
  drawn for [ACS-1800e-5](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800e-5.yaml)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-23 [architecture-diagram-author, ACS-1800e-5]: Initial creation.
  Numbered c3-045, not the unnumbered c3-ac-record-writer-work-status-states.md
  the AC declared: check-diagram-naming requires c{level}-NNN. The allocator
  (scripts/next_diagram_seq.py 3) returned 41 in this workspace, but after
  git fetch origin c3-041 and c3-042 are on origin/main and c3-043, c3-044 on
  origin/feature/bo-4500a-commit-step-docs; c3-045 was free on every remote
  branch and in every local worktree on 2026-12-23. The AC's declared_files
  path is updated in the same change (its it_requirements). Drawn under the
  user's scaffold-free pass, decision dec-b10271ebb40b9eaa, because
  scripts/scaffold/new_arch_doc.py does not exist in this repository; the
  frontmatter takes the shape of the sibling L3 state diagram c3-039, which
  has the same parent. States and arrows come from the code
  (_ac_record_done.needs_verdict, prepare, recheck; ac_record._verdict_before_lock,
  _require_gate, _change_locked), not from the AC text. The callers on each
  arrow are the post-migration ones named by ACS-1800g-1 and ACS-1800g-1-i,
  which are not built yet; the prose says so.
- 2026-12-28 [reference-author, ACS-1800f-2 follow-up]: line references into
  ac_record.py shifted; they now name the function instead.
====================================================================
-->
