---
title: "CI: data-only pull requests skip the eight test shards and run data guards instead"
date: "2026-12-22"
time: "13:00"
type: manual
components:
  - build_pipeline
summary: "A pull request that changes only AC records, product-truth flows/mock data/mockups, known issues, changelogs or tickets now skips the eight pytest shards (11-31 min) and runs a short data-guard job instead: fixed real-store tests plus every test whose covers tag names a changed AC. Push to main still runs the whole suite."
description: "New scripts/ci/data_only_changes.py (+ .json) and jobs `changes` and `data-guards` in ci.yml. test-shard and workspace-maker-windows now depend on `changes`; done-proof stays unconditional (TQ-600a-13-xxiv). The required `Test suite (pytest)` aggregator fails unless the classifier succeeded and the branch it chose passed."
breaking: false
---

## Entry

A pull request that changed one known-issues markdown file waited 28 minutes, 26 of them in
the eight test shards. CI now classifies each pull request first.

- **Data-only** means every changed file is a `.yaml`, `.yml`, `.json`, `.md` or `.html` file
  under `docs/acceptance-criteria/`, `docs/product-truth/{flows,mock-data,mockups}/`,
  `docs/known-issues/`, `changelogs/` or `tickets/`. Anything else is code, including
  `templates/**/*.md` (shipped agent text) and product-truth `schemas/` and `scripts/`.
- On a data-only pull request the shards and the Windows maker job are skipped. Proof-of-done
  still runs on every pull request (TQ-600a-13-xxiv). The new **Data guards** job runs the real-store tests
  listed in `scripts/ci/data_only_changes.json` (untagged-done ratchet, whole-store parse,
  derivation and numbering checks, product-truth counts) and every test file whose
  `# covers:` tag names a changed AC, with `AC_ENFORCE_STRICT=1`.
- It fails closed: an empty diff, a diff git cannot produce, or any push to main counts as
  code, so main still runs the whole suite after every merge.
- Skipped jobs report success to the ruleset. The required `Test suite (pytest)` job is what
  keeps this honest: it fails unless the classifier succeeded and either every shard passed
  (code) or the shards were skipped and the data guards passed (data-only).
- A pull request that edits the guard machinery (`data_only_changes.py`/`.json`, `ci.yml`)
  runs the data guards beside the shards, so the change that edits the guard list proves it.
