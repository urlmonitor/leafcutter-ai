---
title: "KI-CG-20261224-ac-commit-checks-take-most-of-the-commit-time-limit — on a busy Windows machine a commit of four AC files needs about 26 of its 30 allowed minutes, and four checks account for about 16 of them"
description: "medium — a commit of four AC YAML files (20 insertions, 8 deletions) was ended at commit_time_limit_seconds (1800) once and took about 26 minutes on the retry. By process sampling, check_identifier_uniqueness took about 361 s, check_done_proof 207 s, check_ac_parent_covered_by 195 s and check_ac_limits 185 s. At least the uniqueness, parent and limits checks read the whole AC store (about 6,500 files), each in its own process, and they run one after another."
type: reference
category: reference
status: active
created: '2026-12-24'
last_updated: '2026-12-24'
components:
  - commit_guardian
related_docs:
  - docs/known-issues/commit-guardian.md
  - docs/architecture/components/commit-guardian.md
  - docs/known-issues/build-orchestration/open-medium-ki-bo-20261222-claim-parses-the-whole-store-twice-and-outruns-the-step-limit.md
---

# KI-CG-20261224-ac-commit-checks-take-most-of-the-commit-time-limit — a small AC commit can run into the commit time limit

> Filed 2026-12-24. Index: [commit-guardian.md](../commit-guardian.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. The refusal is loud and nothing wrong is committed, but a correct change
  can be refused after 30 minutes with no finding, and a retry costs another half hour.
- **Status:** open, no AC.
- **Occurrences:** 2 runs of one commit (`8c7dfdfcb`, PR #1601), 2026-12-23/24, Windows 11.
- **First seen:** 2026-12-23 · **Last seen:** 2026-12-24
- **Where** (`origin/main` `03769f428`): the four checks below in
  `templates/scripts/commit_guardian/`; the limit is `commit_time_limit_seconds: 1800` in
  `config/commit_step.json`.

## Symptom

The change was four AC YAML files, 20 insertions and 8 deletions.

1. First run: ended after 1,800 s with `step_timed_out`. No check had reported a finding. Several
   commits from other sessions were running at the same time.
2. Second run, with one other commit running at the start: committed after about 26 minutes.

| Check (second run) | Approximate time |
|---|---|
| `check_identifier_uniqueness.py` | 361 s |
| `check_done_proof.py` | 207 s |
| `check_ac_parent_covered_by.py` | 195 s |
| `check_ac_limits.py` | 185 s |
| `validate_product_truth.py` | 75 s |
| all other visible checks together | about 140 s |
| no check visible (start-up, gaps between checks) | 269 s |

The times come from sampling the running processes about every 7 seconds, so they are approximate
and very short checks may be missing.

## Cause, as far as known

- The uniqueness check walks the whole collection by design (ADR-037).
  `check_ac_parent_covered_by.py` and `check_ac_limits.py` walk the whole AC store too: about
  6,500 YAML files. Each check does this in its own process, and nothing is shared between them.
- `check_ac_parent_covered_by.py` and `check_ac_limits.py` parse with the pure-Python
  `yaml.SafeLoader`. That is deliberate, because `CSafeLoader` accepts more. The comment in
  `check_ac_limits.py` gives about 22-36 s for one pass over a store of 4,766 files. On a loaded
  host one pass over 6,028 records was measured at 113 s
  (`KI-BO-20261222-claim-parses-the-whole-store-twice-and-outruns-the-step-limit`), so load
  probably multiplies the cost of every pass.

**Not verified:** how much is due to machine load. No check was timed alone on an idle machine, and
`check_done_proof.py` was not profiled.

## Detection

A commit that touches AC files ends with `step_timed_out` and no `hook_name`, or the commit step
runs for more than about 15 minutes. `pre-commit run --verbose` prints the duration of each check.

## Workaround

Commit AC changes when few other commits, builds or test runs are active, then repeat the same
commit step. Do not skip the checks.

## Fix direction (not decided)

- Time the four checks alone on an idle machine first, to separate their own cost from load.
- Parse the store once per commit and share the result, or cache parsed files by content hash, so
  the strict loader can stay.
- Say in the `step_timed_out` answer which check was running, so a slow check can be told from a
  hung one.
