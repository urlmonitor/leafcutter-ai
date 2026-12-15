---
title: "AC store: approved ACs for re-derived figures, two-way coverage links and a guardrail check that names its working copy"
date: "2026-12-14"
time: "17:00"
type: manual
components:
  - ac_store
  - commit_guardian
summary: "Six new acceptance criteria are carried over from a parked branch. ACS-1100a-4, -4-i and -4-ii ask that a figure in the store names the population it counts and that its total is re-derived, not trusted. ACS-1300b-5 asks that a commit is refused when a test claims a record that does not claim the test back. GE-126b-6 asks that the check which answers whether the guardrails are on names the working copy it judged and can be told which one to judge. Store records only, no code change."
description: "New records: docs/acceptance-criteria/ac-store/ACS-1100-honest-coverage-answers/ACS-1100a-4.yaml, ACS-1100a-4-i.yaml, ACS-1100a-4-ii.yaml; docs/acceptance-criteria/ac-store/ACS-1300-trustworthy-coverage-links/ACS-1300b-5.yaml; docs/acceptance-criteria/guardrail-engine/GE-126-checks-answer-truthfully/GE-126b-6.yaml. Parents ACS-1100a, ACS-1300b and GE-126b gain the covered_by entries. GE-126b gains child_limit_override: 6 as a temporary waiver. The five leaf records are readiness: approved (approve_acs, 2026-12-14)."
commits:
breaking: false
---

## Entry

Six acceptance criteria parked on the unmerged branch `ac/guardrail-input-integrity` are now in
the store, and the five new leaf records are approved for building. None of their behaviour
exists on main yet.

- `ACS-1100a-4` asks that a figure written in a record names the population it was drawn from,
  and that a reconciliation re-derives the total from the store as committed and reports the
  figure as reconciled, disagreeing or unlabelled. `ACS-1100a-4-i` makes a population the tool
  cannot re-derive an abstention, never a pass. `ACS-1100a-4-ii` reports two records that give
  one population different totals as a pair.
- `ACS-1300b-5` refuses a commit whose staged test carries a coverage tag naming a record whose
  own coverage list does not name that test. It reads the staged set together with the store on
  disk, and it writes nothing.
- `GE-126b-6` asks that `verify_precommit_active.py` names the working copy it judged, accepts
  a caller-named subject, and reports "could not determine which working copy" separately from
  "not installed". On main the script still reads `Path.cwd()` in three places.

This record was drafted as `GE-126b-5`, but main has since used that id for a different record,
so it is renumbered to `GE-126b-6`. Every GE-126 L1 already had five L2 children, which is the
cap, so `GE-126b` carries `child_limit_override: 6` as a temporary waiver until it is split.
