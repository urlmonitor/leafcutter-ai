---
title: "An agent may hold Write without the verification flag only when it declares one named file as its only output; every other case is refused"
date: "2026-12-23"
time: "20:33"
type: manual
components: 
  - testing_quality
  - build_orchestration
  - agent_registry
summary: "Fast-lane delivery of 'An agent may hold Write without the verification flag only when it declares one named file as its only output; every other case is refused'."
description: "Fast-lane build of TQ-500g-1-xxxvi (branch fastlane/tq-500g-1-xxxvi). Built acceptance criteria: TQ-500g-1-xxxvi. Files modified: scripts/registry_verification_flags.py, docs/reference/agent-template-frontmatter.md."
breaking: false
---

## Entry

An agent template may hold `Write` without `requires_verification: true` when it declares, with the new key `writes_only_input`, that one of its own `file_path` inputs is the only file it writes. Its tools must be `Write`, or `Read` and `Write`, and nothing else, and it may not sign off a phase. A template that uses the key but misses a condition refuses the build with a message naming the condition. All other templates are judged as before.
