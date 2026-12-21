---
title: "Plan: ADR-087 and DK-800, Jev first with the host if unsure"
date: "2026-12-21"
time: "11:00"
type: manual
components:
  - decision_kernel
  - ac_store
summary: "Records the decision that every kernel node asking Jev uses one shared template: Jev answers first, and an unsure answer goes as the same whole question to the host. Adds the DK-800 requirements (77 records, approved, medium priority) for building it after DK-700's live adapter. Planning only, no code change."
description: "docs/architecture/adrs/ADR-087-jev-first-host-fallback-template.md (new, proposed), docs/architecture/adrs/README.md (index regenerated), docs/architecture/components/decision-kernel.md (related_docs), docs/acceptance-criteria/decision-kernel/DK-800-jev-first-host-fallback/ (new tree: L0, 7 L1s, 35 L2s, 34 L3s with test design)."
commits:
breaking: false
---

## Entry

Every kernel node that asks Jev will answer through one shared template. Jev answers first. When
Jev is unsure, the same whole question goes to the host, at most once, and the answer records which
engine gave it and why. Each node has a setting: Jev first (default), Jev only, or host only. No
node may default to Jev only until Jev matches the host in a paired eval on questions it was never
tuned on. The build waits for the DK-700 live adapter; the retrieval-needs node also waits for its
own unmerged work.
