---
title: "A planning gate can hand the draft back with your feedback"
date: "2026-12-27"
time: "09:00"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "Answer a planning gate with edit -- <what to change>: the author drafts the stage again and the run waits at the same gate with the revised draft."
description: "DK-900d-3, DK-900b-2, ADR-084 Amendment 1 section 9.8. Runs already started stay answerable and resumable."
breaking: false
---

## Entry

Every planning gate that follows an authoring step now takes `edit -- <what to change>` besides `approve` and `cancel`. The author runs again from the recorded state, the current drafts and your text, as a new step with its own usage record. The same run then waits at the same gate with the revised draft.

A gate takes `edit` once (`edits_per_gate` in the model step settings). After that it offers `redraft -- <what to change>` instead, which stays offered. An empty text is refused and the question stays open.

The revising author is sent each drafted file once; what the step already reads (the handed record, the stored product-truth file) is sent only as changes, each named by its path and the entry's id. No text from a request, feedback or draft can open a section of a step's prompt. Because a revision is sent the draft and the feedback on top, each authoring step has its own `revision_allowance_tokens` (160,000, the most the setting takes); first drafts keep their allowance. A revision that still does not fit stops the run restartably before the model call.

`leafcutter answer` takes one line per answer. A pasted text with line breaks, or a line a Linux or macOS terminal cut, is refused as `input_incomplete` and taken off the terminal; nothing is recorded.

A question that was already waiting before this change keeps `approve` and `cancel`; the run's later gates offer `edit`. The route fingerprint is unchanged, so started runs can still be resumed.
