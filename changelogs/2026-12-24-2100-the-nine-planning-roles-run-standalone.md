---
title: "The nine planning roles run as standalone specialists"
date: "2026-12-24"
time: "21:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Next to business-analyst, eight further planning roles can now be started on their own through leafcutter agent run, from triage to test design."
description: "Builds DK-700a-5-x. ac-triage, pt-classifier, mock-data-author, mockup-author, flow-author, product-owner, it-po and test-designer use the same runner as business-analyst and the build pair. A run proposes files into an output folder and changes nothing else in the workspace."
breaking: false
---

## Entry

ac-triage, pt-classifier, mock-data-author, mockup-author, flow-author, product-owner, it-po and test-designer can be started as standalone specialists, each from a supplied upstream result.

ac-triage and pt-classifier need read access only and may propose no file; the runner writes their answer to decision.json. The other six propose files into the output folder, and the whole answer is checked before anything is written.

it-po and test-designer start only when the handed-over records are stored at exactly the handed content and in the state the step before them leaves them. This does not show who started the run.

The product-truth authors work against the stored flows, mockups and datasets: a stored artifact is only extended, keeps its steps, screens and records, and loses its approval when it changes. A run publishes nothing when a source it read changed while the answer was being produced.

Three things a standalone run does not do, and refuses by name: it-po splitting a record, enriching an already approved record, and recording a file-findings decision.

Not included: skills, sign-off and spawn rules of a template are not enforced, the real handoffs between the roles are not measured, and the scripted provider returns placeholders only.
