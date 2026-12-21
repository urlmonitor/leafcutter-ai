---
title: "check-ac-schema no longer forces a side-effect declaration on a criterion that says nothing is written (BO-2900g-2-iii)"
date: "2026-12-14"
time: "23:32"
type: manual
components:
  - commit_guardian
  - ac_store
summary: "derive_declares_side_effect now ignores a durable-effect phrase that sits inside a negated statement, so 'no ticket file is written' no longer derives declares_side_effect: true. Affirmative writes are still demanded. Resolves KI-CG-014."
description: "BO-2900g-2-iii. The declares_side_effect derivation matched write phrases with a plain regex and had no notion of negation, so a Then clause stating that a write does NOT happen derived true, and check-ac-schema then rejected both an absent declaration and an authored false (KI-CG-014). A match now counts only when no negator (no, not, never, nothing, none, neither, nor, without, cannot, ...n't) precedes it inside its own statement; a statement starts after clause punctuation, a line-initial Gherkin keyword or a joining and/but/then/while/whereas. Measured over the real store: 138 -> 110 records marked, all 28 flips true -> false, each with only negated matches. Five records whose authored declares_side_effect: true rested only on a negated clause (ACD-1300e-3-i, BO-2000g-2-i, BP-900g-10, INF-400c-4-v, TKT-600b-5) had the field removed in the same change, each with an amended_by note. KI-CG-014 moves to resolved; KI-CG-015 stays open with an amendment."
commits:
  - 7807ba243
breaking: false
---

## Entry

An acceptance criterion that says "no ticket file is written" was told by the
commit check that it must declare it writes a file, and an author who tried to
record the truth was rejected. The check now notices the "no", so honest
criteria commit. A criterion that really does write a file is still asked to
declare it, and a "no" in one statement does not cancel a write stated in the
next.
