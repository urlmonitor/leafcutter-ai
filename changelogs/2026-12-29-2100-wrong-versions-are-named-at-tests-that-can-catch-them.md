---
title: "A test plan names a wrong version only at a test that can catch it"
date: "2026-12-29"
time: "21:00"
type: manual
components:
  - testing_quality
  - build_orchestration
summary: "The test designer now checks each wrong-version name against the set-up of the test it stands at, to avoid build runs that stop because a test could never notice the named change."
description: "Two placement rules in the test-designer role text for drop-a-condition and gate-always-allows names, one new eval set, and two open test plans corrected (TQ-500f-2-iv)."
breaking: false
---

## Entry

Two build runs stopped at their last check although code and tests were right: a test plan named a wrong version at a test that could not notice it.

- For each `must_catch` name the test designer asks whether the test, with exactly its set-up, would fail if the code were changed that way. Every test carrying a name must fail under it.
- "drop the <X> condition" goes on a test where only X is missing and the action must not happen.
- "the gate always allows" goes only on tests of the same decision. A separate refusal gets its own "drop the <X> condition".
- The plans of BO-3500e-2 and BO-3500e-3 each had "the gate always allows" at two different decisions; one of each was removed. BO-3500e-2 also names the refusal of a test file now.
- Limit: names are placed within one requirement. Equal names of requirements built together are still merged and can clash.
- The test-designer eval accepts the required names spread over several tests of one clause; a missing name still fails.
- To get the new role text, an existing install has to be built again.
