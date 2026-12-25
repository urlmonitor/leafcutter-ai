---
title: "KI-BP-20261224-agent-card-build-resolves-the-same-sources-again — building the agent cards resolves 267 source references, only 34 of them different, each from scratch, and takes a fifth of the workspace maker's build limit"
description: "low — agent_card_source_resolver.py _resolve_source_to_path keeps no result between calls. Measured 2026-12-24 on Windows: 267 references from the agent registry, 34 distinct, 60 s in total, of which 26 s went into 29 walks of the package tree. The workspace maker allows 300 s for the whole build, and four builds on 2026-12-23 ran past it."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - build_pipeline
related_docs:
  - docs/known-issues/build-pipeline.md
---

# KI-BP-20261224-agent-card-build-resolves-the-same-sources-again — building the agent cards resolves 267 source references, only 34 of them different, each from scratch, and takes a fifth of the workspace maker's build limit

> Filed 2026-12-24. Index: [build-pipeline.md](../build-pipeline.md).

- **Severity:** low. The result is right; it costs time in every build and every new workspace.
- **Status:** open, no AC.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `9fee9977b`): `scripts/agent_card_source_resolver.py`,
  `_resolve_source_to_path` (strategies 2 and 3 each run `os.walk` over the package root) and
  `_is_git_ignored` (starts one `git check-ignore` process per candidate); called for every
  reference by `_linkify_source` in `scripts/generate_agent_cards.py`.

## Symptom

`worktree.py ensure` answered `BOOTSTRAP_FAILED` ("could not launch the build") four times on
2026-12-23 because the build passed the maker's 300 s limit on a heavily loaded Windows machine.
The card step is not the only cause: the load was the larger one.

## Measurement

Every `source` in the `knowledge_channels` of `config/agent_registry.json`, resolved once each as
the card step does, on a calm machine: 267 references, 34 distinct, 29 tree walks, 60 s in total,
26 s of it inside the walks. The other 34 s were not broken down.

## Detection

Count the calls: more calls of `_resolve_source_to_path` than distinct sources means the same
lookup is repeated.

## Workaround

None needed on a calm machine. On a loaded one, run the maker again when there is more room.

## Fix direction (not decided)

Keep the result per (source, package root) for the length of one build, for example with
`functools.lru_cache`, and walk the tree once for all lookups. The build must not keep results
between runs, because files come and go.
