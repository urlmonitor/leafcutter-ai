---
title: ACS-1700 and ACS-1400 — open questions before approval (parked)
type: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
- ac_store
description: The eight questions that must be answered before the ACS-1700 and ACS-1400 records can be approved, each with the record it blocks and a recommendation. Work on these trees and on the roadmap trees (RM-100, RM-200, UXP-900) is parked as of 2026-12-21.
related_docs:
- docs/acceptance-criteria/ac-store/ACS-1700-store-connectedness/README.md
- docs/acceptance-criteria/ac-store/ACS-1400-complete-child-links/ACS-1400.yaml
---
# ACS-1700 and ACS-1400: open questions before approval

> **Parked 2026-12-21.** The user deprioritised the roadmap work: RM-100, RM-200 and
> UXP-900, plus ACS-1700's plan rule, which depends on RM-200. Every record in these
> trees stays `readiness: draft`. Nothing here is decided. This page collects in one
> place the questions that are spread across the records' notes, so whoever picks the
> work up starts here.

Each question names the record whose notes raise it. The recommendation is the one given
to the user on 2026-12-21. The user has not yet accepted any of them.

## Blocking the IT-PO step

The IT-PO cannot enrich the affected records until these two are settled.

### 1. Where does the owner dispatch run?

**Raised in:** ACS-1700c-1. **Also affects:** ACS-1700c-5, ACS-1700c-1-ii, ACS-1700b-4-i.

ACS-1700c-1 sends the Product Owner agent to the offending records when the check finds
an orphan or an approved feature no phase claims. It was modelled on the
glossary-coverage pre-commit hook, but commit hooks in this project cannot dispatch
agents. Its clause "whether the run was the commit gate or the continuous-integration
gate" and ACS-1700c-5's re-entrancy guard both assume a commit-time origin.

**Recommendation:** dispatch from the store-wide run's delivery (ACS-1400b-1, in CI or
a workflow), not from the commit hook.

### 2. Does Rule B ride ACS-1400b-1's store-wide run?

**Raised in:** ACS-1700b-5. **Also affects:** ACS-1700c-1-ii.

The plan-claim check (Rule B) can either share the parent-link check's store-wide run
and its one telemetry record, or run on its own. ACS-1700b-5's last three clauses apply
only if it rides.

**Recommendation:** ride. The two detectors stay separate (one detector per relation),
but they share one run and one run record.

## Design choices

### 3. Does Rule B keep an "off" setting?

**Raised in:** ACS-1700d-7.

ACS-1400b-4 gives the parent-link check two postures, reporting and blocking. ACS-1700d-7
gives Rule B three: off, report-only and blocking.

**Recommendation:** keep "off" for now. Until RM-200 lands, no phase declares its work
list, so report-only would flag every approved feature. "Off" says plainly that the rule
did not run, so it is never mistaken for a clean result.

### 4. Does "advisory, never blocks" also hold at commit time?

**Raised in:** ACS-1400b-2-i.

The user decided on 2026-12-17 that a live child under a retired parent is an advisory
that never blocks. ACS-1400b-2-i states that for the store-wide check only. The
commit-time check (ACS-1400a) has no matching clause.

**Recommendation:** yes. Add one record under ACS-1400a, so a commit is never refused
for something the store-wide check calls an advisory.

### 5. Child and parent both retired: report nothing?

**Raised in:** ACS-1400c-4, ACS-1400b-2-i.

The retired ACS-1700a-1-v had a third outcome: when child and parent are both retired,
report nothing. That was not part of the 2026-12-17 decision. ACS-1400c-4 also leaves
open whether a retired parent should list its retired children.

**Recommendation:** report nothing. Neither record counts toward anything.

### 6. What does "each affected record" mean in ACS-1400c-1-i?

**Raised in:** ACS-1400c-1-ii.

ACS-1400c-1-i refuses a repair requested "without an adjudication naming a disposition
for each affected record". ACS-1400c-1-ii reads "affected" as "a record the request
would write". A record the adjudication does not cover is therefore reported as awaiting
adjudication rather than causing a refusal, and repairs can go in portions.

**Recommendation:** accept that reading, and have the business analyst write it into
ACS-1400c-1-i's criteria so it stops being an interpretation in another record's notes.

## Technical call

### 7. Does the four-digit pin cover all three copies of the derivation rule?

**Raised in:** ACS-1400a-2-ii.

The hand-off asked to pin "both copies" of the parent-id derivation against real
four-digit ids. A third copy now exists in the store scanner (ACS-800d-5), and a parity
test already asserts that all three agree.

**Recommendation:** pin all three. It costs little, and a copy left unpinned can drift.

## Measurement

### 8. Re-measure the orphan population

**Raised in:** ACS-1400 (notes) and ACS-1700 (notes).

ACS-1400 measured 47 orphans on 2026-09-08 and split them into four populations. Six of
them (KM-200a to KM-200f) must not be repaired. ACS-1700 measured about 1,086. The two
counts were taken months apart, on different branches.

**Recommendation:** re-run `scripts/ac_store/scan_ac_orphans.py` on current main, and
record the result in the notes with its denominator and exclusions (ACS-1100).

## Picking the work up

1. Get the user's answers to questions 1 to 7.
2. The answers change protected fields (criteria, depends_on), so the edits go through
   the product owner and the business analyst, not by hand.
3. Then the IT-PO enriches the records, and the user approves them.
