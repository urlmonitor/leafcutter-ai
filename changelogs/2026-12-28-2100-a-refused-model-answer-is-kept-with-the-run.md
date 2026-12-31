---
title: "A refused model answer is kept with the run, and a wrapped complete answer is accepted"
date: "2026-12-28"
time: "21:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A paid answer that a check refuses can now be read afterwards, and a complete answer inside a code fence or a sentence no longer stops the run."
description: "The failed record of a model step holds the answer text and the reason of the refusal. One strict reader accepts exactly one complete JSON object with no bracket around it and repairs nothing."
breaking: false
---

## Entry

In a build or planning run, an answer that a check refused was paid for and then kept nowhere, so its fault could not be found.

- The record of the failed model step now holds the answer exactly as it came and the reason of the refusal. Nothing of the answer is published, and the record is never taken for a result.
- A refusal of unreadable JSON now says what is wrong, at which position, and shows the characters around it.
- An answer that holds exactly one complete JSON object with only a code fence or a sentence around it is taken and checked like any other.
- A damaged or cut-off answer, a second object or any bracket outside the first is still refused. Nothing is repaired.
