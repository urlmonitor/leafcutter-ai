---
title: "CI: ADRs, docs/INDEX.md and the product-truth index count as data-only changes"
date: "2026-12-22"
time: "21:30"
type: manual
components:
  - build_pipeline
summary: "A pull request whose only non-AC files are ADRs (docs/architecture/adrs/), docs/INDEX.md or docs/product-truth/index.json now takes the data-only CI path instead of the full test suite. The first AC pull request on the new CI (#1553) ran the full suite only because of those files."
description: "scripts/ci/data_only_changes.json gains exact data_files (docs/INDEX.md, docs/product-truth/index.json) and the ADR folder as a data root; data_only_changes.py honours data_files. One more data guard: the real docs/INDEX.md frontmatter test."
breaking: false
---

## Entry

The data-only CI path (skip the eight test shards, run the data guards) missed the files that
usually travel with AC and KI pull requests:

- `docs/INDEX.md`, rewritten by the transform-doc-index hook on docs commits;
- `docs/product-truth/index.json`, rebuilt from the store. The Product truth valid job checks on
  every pull request that it equals a fresh rebuild;
- ADRs and their amendments under `docs/architecture/adrs/`. The Numbering guarantee valid job
  checks their numbers on every pull request.

These now count as data. The data guards add `TestRealIndexMdFrontmatter`, which reads the real
`docs/INDEX.md`. Every other file still counts as code, and push to main still runs the whole
suite.
