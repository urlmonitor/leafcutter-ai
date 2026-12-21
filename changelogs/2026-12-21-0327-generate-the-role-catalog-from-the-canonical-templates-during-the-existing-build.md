---
title: Generate the role catalog from the canonical templates during the existing build
date: "2026-12-21"
time: "03:27"
type: manual
components:
  - build_pipeline
  - agent_registry
  - template_compiler
  - decision_kernel
summary: "Generate an installed role catalog from active agent templates."
description: "DK-700a-5-i installs each active role’s prompt reference and output declarations. The CLI distinguishes unknown roles from roles that still need an execution adapter. Only the scripted business analyst can run in this release."
breaking: false
---

## Entry
