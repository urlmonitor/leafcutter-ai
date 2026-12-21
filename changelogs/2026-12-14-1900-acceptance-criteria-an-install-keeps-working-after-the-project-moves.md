---
title: "Acceptance criteria: an install keeps working after the project moves"
date: "2026-12-14"
time: "19:00"
type: manual
components:
  - build_pipeline
summary: "Adds BP-900i, a draft L1 under BP-900 with five L2 children: every change is proven against a consumer install made in a foreign layout, read back for machine paths, moved with the original path removed, and committed and cloned elsewhere, all in the one consumer-simulation CI job. Re-filed from the unmerged branch ac-authoring/consumer-install-regression (2026-08-18) after a check against main found none of it covered."
description: "New BP-900i.yaml and BP-900i-1..5.yaml in docs/acceptance-criteria/build_pipeline/BP-900-deployment-completeness/ (readiness: approved, priority high); BP-900 covered_by gains BP-900i and child_limit_override goes from 8 to 9, with an amended_by entry; build_pipeline/PROJECT_CONTEXT.md gains a BP-900 section (static guards vs empirical install proof) and the BA's authoring lessons from the decomposition. Fixture notes point at unit_tests/portability/_bp900h4_layout_helpers.py, which landed after authoring. No code changed."
commits:
breaking: false
---

## Entry

Two shipped defects (BP-016, BP-017) produced build output that only worked on the machine
that built it, and a consumer found both. No test caught them, because every build test
installs into this repository's own workspace layout, where an absolute path always
resolves. BP-900i asks for an install that looks like an adopter's instead: a project
that is not ours, with the package checked out under a name of the adopter's choosing. That
install is checked four ways. Nothing in it may name the build machine. It must still work
after the project is moved and the original folder deleted. It must also still work after
the output is committed to the adopter's own repository and cloned somewhere else. The four
checks are added to the existing consumer-simulation CI job, not set up as a second job.
Every check must be shown to fail on a deliberately broken install.

The six criteria were approved on 2026-12-14 at priority high. BP-900 now has nine features against a default cap of seven,
allowed by an audited override (raised from 8 to 9). Splitting the install-proof features into their own goal is still an open
question.
