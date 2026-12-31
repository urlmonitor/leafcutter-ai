---
title: "test-writer and python-coder run as standalone specialists"
date: "2026-12-24"
time: "16:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Next to business-analyst, the test-writer and python-coder can now be started on their own through leafcutter agent run, with rights limited to the smallest of all sources."
description: "Builds DK-700a-5-vii and DK-700a-5-xi as far as noted below. Both roles use the same runner and graph factory as business-analyst. The run proposes files into an output folder; it does not run tests and does not change the workspace's own files."
breaking: false
---

## Entry

The test-writer and the python-coder can be started as standalone specialists. Each gets one acceptance criterion and proposes files into an output folder. The test-writer may only propose tests, the python-coder only the source files named in its assignment.

What a run may do is the smallest right that its template, the assignment, the repository rule and the provider all allow. Anything else is refused with a receipt and leaves no files behind. That covers other spellings of a protected path, output into the acceptance criteria store and a reply that claims to have run tests.

The business-analyst now needs read and write in its template's tools to start; otherwise it works as before.

Not included yet: skills, sign-off and spawn rules of a template are carried but not enforced, the caller of a run is not verified, and nothing proves that a supplied test really fails. The scripted provider returns placeholders only.
