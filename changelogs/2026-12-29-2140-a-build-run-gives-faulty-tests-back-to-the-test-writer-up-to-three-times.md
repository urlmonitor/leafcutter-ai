---
title: A build run gives faulty tests back to the test writer up to three times
date: "2026-12-29"
time: "21:40"
type: manual
components: 
  - decision_kernel
  - build_orchestration
summary: "A build run now gives faulty tests back to the test writer up to three times, not only once, before a failed check asks a person."
description: "The green check of a build run counts its returns of the tests to the test writer and allows three per run (DK-900b-1-v)."
breaking: false
---

## Entry

Until now a build run gave its tests back to the test writer once. A second faulty test draft then ended at a question to a person.

- A run may now give its tests back three times. After that a failed check goes where it goes when nothing is given back.
- If the new tests fail with the coder's draft put back unchanged, the coder drafts again first when it still has its own redraft. Otherwise the test writer drafts the tests again and is told the errors.
- New code that fails the same tests in the same way as at the check before still gives the tests back.
- A return does not use up the coder's own redraft, and a check that a person runs again on the same files sends nothing back.
- A run stopped before this change can be continued. A return it has already made counts as one of the three.
