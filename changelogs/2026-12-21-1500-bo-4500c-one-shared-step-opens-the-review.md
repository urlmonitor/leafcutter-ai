---
title: "AC store: BO-4500c — one shared step delivers a branch for review, planned and approved"
date: "2026-12-21"
time: "15:00"
type: manual
components:
  - build_orchestration
summary: "Acceptance criteria for templates/scripts/open_pr.py: the one step every route calls to push its branch and open or reuse a pull request. 33 records, 32 approved at priority high. BO-4500c-5-iv is held as draft. Acceptance criteria only; no code changes."
description: "New L1 BO-4500c with 32 L2/L3 children (BO-4500c-1 to BO-4500c-5-ix) in docs/acceptance-criteria/build-orchestration/BO-4500-fix-once-every-route/. BO-4500.yaml covered_by gains BO-4500c."
commits:
breaking: false
---

## Entry

Routes push a branch and open a pull request through several separate copies today, and the
copies differ. The requirements for a single shared step are now in the store, under BO-4500c.
Each route will call that step: first as a node in the LangGraph routes (ADR-084, ADR-086 §4),
then from the existing JS routes.

The step:

- reads the GitHub account from the install configuration (`github_delivery`) instead of a
  hard-coded name, and checks after switching that the switch took;
- clears `GH_TOKEN` and `GITHUB_TOKEN` for every `gh` call;
- takes the pull-request body from a file and sends it byte for byte, on both the command-line
  and REST paths;
- finds and reuses an open pull request for the branch;
- never pushes to `main`, `master` or the repository's default branch, and never force-pushes;
- ends every call with one JSON answer: `opened`, `reused`, `refused` or `failed`. A result it
  cannot read, or a partial one, is never `opened` or `reused`.

The step never asks a person anything. Confirmation belongs to the graph and Atlas (ADR-085).

The base is finalize-feature.js Pre-flight 2 and Step 1, the most hardened of today's copies.
Two parts come from other copies: the body file from quick-fix.js, and the answer reading from
fast-lane-ship.js. The regression tests of the known issues it replaces
(KI-BO-20260925-templates-hardcode-a-personal-gh-account, the PR half of KI-BO-007, and the EMU
REST fallback) are re-proven by running the step itself.

32 records are `approved` at priority `high`. BO-4500c-5-iv (quick-fix delivery from its
tier-3 graph node) stays `draft` until the quick-fix graph L1 declares the node file.
