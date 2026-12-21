---
title: ACS-1700 — store connectedness, framing note
type: reference
status: active
created: '2026-08-13'
last_updated: '2026-12-21'
components:
- ac_store
description: PO framing note for the ACS-1700 tree. Covers its 2026-12-16 split with ACS-1400 (parent and child links), the per-record dispositions, the business-analyst hand-off, and Rule B's RM-200 upstream.
related_docs:
- docs/acceptance-criteria/ac-store/PROJECT_CONTEXT.md
- docs/acceptance-criteria/ac-store/ACS-1400-complete-child-links/ACS-1400.yaml
---
# ACS-1700: framing note for the BA/IT-PO (PO, rewritten 2026-12-16)

> **Parent document:** [PROJECT_CONTEXT.md](../PROJECT_CONTEXT.md). This note lives here
> because PROJECT_CONTEXT.md is over the doc-length limit and may not grow. When this tree
> merges, add ACS-1700 to PROJECT_CONTEXT.md's governance map ("ACS-1700 = PLANNING
> connectedness, record classification and finding ownership; parent and child links
> are ACS-1400") with a link here.

> **Parked 2026-12-21, with eight questions open.** Read
> [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md) before resuming work on this tree or ACS-1400.

## The split with ACS-1400 (user ruling, 2026-12-16)

The store has ONE specification for "every parent lists every child, no orphans,
bulk repair": **ACS-1400** ("Trust a finished claim, because nothing it covers was
left out of the count", on main). ACS-1400's posture wins: **report first, block
once that is earned** (ACS-1400b-4). ACS-1700's 2026-08-13 posture is withdrawn at
every level of this tree. That posture was: block on a real violation, fail closed
on a missing parent, whole store, on both the commit hook and CI.

| L1 | Disposition | Where it lives now |
|---|---|---|
| ACS-1700a (no orphan records) | **retired**, `superseded_by: [ACS-1400a, ACS-1400b, ACS-1400c]` | Commit-time link check is ACS-1400a. Whole-store answer is ACS-1400b. Adjudicated repair is ACS-1400c. |
| ACS-1700b (no approval without a phase) | **kept**, notes amended (posture, RM-200) | This tree |
| ACS-1700c (a finding dispatches the PO) | **kept**, notes amended (findings source, posture, feasibility flag) | This tree |
| ACS-1700d (bulk remediation) | **reframed** to the plan-side backlog only | Record-side half goes to ACS-1400c. Plan-side half stays here. |
| ACS-1700e (classify level-less records) | **kept**, unchanged | This tree |

Why ACS-1700d is reframed rather than retired: ACS-1400 governs parent-to-child links
only. Claiming unscheduled approvals on the plan (ACS-1700d-6 family) and Rule B's
earned switch to blocking (Rule B half of ACS-1700d-7) are covered nowhere in
ACS-1400. Without them, ACS-1700b has no adoption path. ACS-1700b cannot absorb
them either: it already sits at its child-limit override of 6.

Status of ACS-1400 when this was decided (2026-12-16): every ACS-1400 record is
`readiness: draft`, `work_status: todo`. None is approved or done, so widening
ACS-1400 invalidates no approval and no delivered work. ACS-1400d is retired to
ACS-1500.

## Per-record dispositions and BA hand-off

Columns: **Disposition**, then the cited ACS-1400 record (**Covered by / target**),
then the **BA action** (the L2/L3 rewrites; the PO made no L2/L3 edit). "New L3 under
X" means mint a fresh id under X. Ids are positional, so a re-home is always
port-and-supersede: retire the old record with `superseded_by` naming the new one.

### ACS-1700a children: all leave this tree

| Record | Disposition | Covered by / target | BA action |
|---|---|---|---|
| a-1 store-wide scan, two kinds | superseded | ACS-1400b-1-i (single detector), ACS-1400b-2 | Amend ACS-1400b-2 with a fifth case: a record whose parent does not exist, classified as needing action and naming the expected parent. Retire a-1. |
| a-1-i read once, linear | folded | new L3 under ACS-1400b-1 | Counted reads, never wall clock, for the store-wide run. |
| a-1-ii root by declared level | folded | new L3 under ACS-1400a-2 | Decide "genuine root" versus "parent underivable" by declared level, not id shape (ACS-1000 fixture). Mirror the clause in the ACS-1400b-2 amendment. Coordinate with ACS-1700e-2-i. |
| a-1-iii four-digit derivation doc | folded | new L3 under ACS-1400a-5 | Target is now `docs/reference/ac-id-hierarchy.md`. Its rules 1-2 (lines 80-81) still say `[0-9]{3}`, re-verified 2026-12-16. |
| a-1-iv four-digit regression pin | folded | new L3 under ACS-1400a-2 | Pin both derivation copies against real four-digit ids. |
| a-1-v retired parent = advisory | superseded by ACS-1400b-2-i | ACS-1400b-2-i, ACS-1400c-4 | Updated 2026-12-17: the user decided that a live child under a retired parent is an advisory that never blocks, so that half is now behaviour in ACS-1400b-2-i. The "both retired: report nothing" outcome and the question of whether a retired parent lists its children stay open in ACS-1400c-4. |
| a-2 missing parent blocks, fail closed | superseded | ACS-1400a-2 (commit time: did-not-run, never pass), ACS-1400b-4 | Retire. The posture ruling removes fail-closed. |
| a-2-i internal failure warns | superseded (gap folded) | ACS-1400a-2, ACS-1400b-3 | New L3 under ACS-1400b-3: an unreadable record in the store-wide run is named, never counted healthy, and does not hide other findings. |
| a-3 whole store blocks untouched records | superseded | ACS-1400b-4 (and ACS-1400a-3, staged-only by design) | Retire. |
| a-4 commit and CI parity | superseded | ACS-1400b-1-i | Retire. ACS-1400a and ACS-1400b are different instruments by design, so two-surface parity is dropped. |
| a-4-i works from installed layout | folded | new L3 under ACS-1400b-1 | Every file the new run reads is in the deploy manifest. Verify from a consumer layout. |
| a-5 reference states the rule | superseded | ACS-1400a-5 | Retire. Its retired-parent clause lands with ACS-1400c-4's decision. |
| a-6 one component diagram | **kept, re-mint** | new L3 ACS-1700b-4-i (not ACS-1400) | Keep the plan-to-check claim arrow, the absent return path, the ownership boundary and the dispatch path. Show ACS-1400's detector as an external neighbour, and drop "one detector, three callers". Re-point ACS-1700b-7's `superseded_by` to the new id: a successor that is itself retired un-retires b-7. |
| a-7 one telemetry entry per run | split | ACS-1400b-1 (run record, clean run still recorded) | Re-mint the ACS-1700-only counts as a new L3 under ACS-1700c-1: Rule B violations, unclassified size, dispatches made and suppressed. Re-point ACS-1700c-5 and ACS-1700e-2-ii to it. |
| a-7-i sink failure never changes verdict | kept with a-7 | second new L3 under ACS-1700c-1 | Fold into the a-7 re-mint pair. |

### ACS-1700d children: record side out, plan side narrowed

| Record | Disposition | Covered by / target | BA action |
|---|---|---|---|
| d-1 bulk and gate name same set | Rule A half superseded, Rule B half kept | ACS-1400b-1-i, ACS-1400c-1 | Narrow to unclaimed approvals: the plan sweep and the approval check name the same set. `expects_from` changes from a-1 to b-1. |
| d-2 reviewable batches | Rule A half folded, Rule B half kept | new L3 under ACS-1400c-1 | ACS-1400 L3: an adjudication may cover a portion. Only adjudicated records change, the rest are reported as awaiting adjudication, and a re-run re-offers only what is left, derived from the store and idempotent. Narrow d-2 to plan batches and absorb d-2-ii. |
| d-2-i resume without repeats | Rule A half folded, Rule B half kept | same new L3 under ACS-1400c-1 | Narrow to resuming from the current plan state. |
| d-2-ii plan edit in same batch as records | retire | `superseded_by: ACS-1700d-2` | Mixed record-and-plan batches no longer exist. Keep "plan change reviewed, accept and reject atomic" inside d-2. |
| d-3 change report | Rule A half folded, Rule B half kept | ACS-1400c-1, ACS-1400c-5, new L3 under ACS-1400c-1 | ACS-1400 L3: the pass's report reconciles with a fresh store-wide check (after = before − repaired). Narrow d-3 to plan changes. |
| d-3-i unrepairable reported | superseded | ACS-1400c-1, ACS-1700d-6 | Retire. Make sure ACS-1400c-1 names "parent does not exist" and "level and id shape disagree" as left-alone-with-reason shapes. |
| d-4 only targeted field, idempotent | superseded | ACS-1400c-3 (byte stability, same run), ACS-1700d-6-i (plan side) | Retire. Record-side idempotence goes into the d-2 L3 above. |
| d-5 how-to | Rule A half superseded, Rule B half kept | ACS-1400c-5 | Narrow to the plan sweep. Replace "switch the blocking whole-store gate on after" with Rule B's promotion (d-7). |
| d-6, d-6-i, d-6-ii plan-side repair | kept | (no ACS-1400 counterpart) | Change the upstream RM-100d-3 to RM-200a and drop the ACS-1700a-3 references. |
| d-7 per-rule setting, refuse promotion | Rule A half superseded, Rule B half kept | ACS-1400b-4 | Rule B only, with `expects_from` changed to b-1. Rule B's setting is independent of ACS-1400b-4's posture. Decide whether "off" survives: ACS-1400 has no off. |
| d-7-i unreadable setting falls back to reporting | Rule A half folded, Rule B half kept | new L3 under ACS-1400b-4 | Same fallback for the parent-link posture. Narrow d-7-i to Rule B. |

### Kept records that pointed at a or d

- **ACS-1700b-1**: depends_on (d, d-6, d-7) stays valid. Reword "is blocked" as the
  behaviour at the blocking setting, report-first before it.
- **ACS-1700b-5**: depends_on a-4 (retired). Decide whether Rule B rides ACS-1400b-1's
  store-wide run or runs alone, keep one claim source either way, and drop the
  commit-versus-CI parity clause. Retitle (it says "both connectedness rules").
- **ACS-1700c-1**: `expects_from` a-1 becomes ACS-1400b-2's classified report plus the
  Rule B finding. Dispatch only on records needing action, never on exclusions.
  Settle where dispatch runs first (see the feasibility flag in ACS-1700c's notes).
- **ACS-1700e-1 / e-2-i / e-2-ii**: re-point from a-1-iii, a-1-ii and a-7 to their new ids.

## Rules still load-bearing (carry into L2/L3)

1. Report first, block once earned. A promotion to blocking is refused while that
   rule's backlog is outstanding (ACS-1400b-4, ACS-1700d-7). Never reintroduce
   block-now or fail-closed-on-missing-parent.
2. A check that could not look says so (ACS-1400a-2, ACS-1400b-3). This is separate
   from the standing fail-open-on-internal-error convention. Do not collapse the two.
3. One detector per relation: ACS-1400b-1-i for parent and child links, ACS-1700b-1
   for plan claims. A second scanner drifts.
4. Rule B is single direction. The claim mapping is read from the phase's own
   declared work list (RM-200). No per-record phase field (ACS-1700b-4).
5. Rule B exempts draft and reviewed records. Authoring is never blocked.
6. Nothing in either tree writes `work_status` (ACS-1400 L0 refusal).
7. The sweep never picks a phase and never un-approves on its own (ACS-1700d-6, d-6-ii).

Agent line for the IT-PO is unchanged: python-coder for code, documentation-expert
and architecture-diagram-author for the doc ACs.

## Rule B's upstream is RM-200

RM-200, "Every phase states the work it contains", **exists**. It was authored
2026-08-13 as a sibling L0 of RM-100 under ac-tree-split Pattern A, because RM-100
was at its 7-L1 cap. RM-200a ("Choose the work a phase contains, deliberately") and
RM-200b ("Trust the plan, because its mistakes are visible") carry what was parked
as RM-100d-3 and RM-100d-4, and RM-200c carries RM-100d-5. RM-200's own notes name
ACS-1700b as its consumer. It is not an open option and no `child_limit_override` on
RM-100 is wanted. As of 2026-12-16 RM-200 is on the roadmap-tracks branch
(`origin/ac/roadmap-tracks-renumber`), not on main. Wire ACS-1700b's depends_on to it
once both trees share a branch. The port of RM-100d-3/-4/-5 into RM-200 is its own
BA step.

## Numbering history

Authored as ACS-1100 on the roadmap-tracks branch. Renumbered ACS-1100* to ACS-1700*
(suffixes unchanged) on 2026-12-15, because main had minted ACS-1100 "honest
coverage answers" in the meantime. Mentions of ACS-1100 in PROJECT_CONTEXT.md mean
main's honest-coverage tree. ACS-1700 was verified free on 2026-12-15. Re-verify at
merge time.
