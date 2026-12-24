---
title: "Known issues — decision-kernel"
description: "Open, observed defects in the decision kernel (kernel/): intake, routing, capabilities, interactions, run records and the host adapters. Recorded on sight and read before adding new capability to this component."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - decision_kernel
related_docs:
  - docs/known-issues/README.md
  - docs/architecture/components/decision-kernel.md
---

# Known issues — decision-kernel

Observed defects in this component that are **not yet fixed**. Read it before adding new capability
here.

**Adding an issue.** Write a new file in [`decision-kernel/`](decision-kernel/) with the id form
`KI-DK-YYYYMMDD-short-slug` and add one row to the table below. File naming and the severity scale
are in [README.md](README.md).

**Hitting an existing issue.** Increment `Occurrences` and update `Last seen`. Do not add a
duplicate entry.

Fixed issues move to `decision-kernel/resolved/`.

**Open: 3** (0 blocker, 1 high, 2 low) · **Resolved: 0**

## Open

| Severity | Issue | File |
|---|---|---|
| `high` | KI-DK-20261223-manifest-conflict-after-publish-leaves-a-false-accepted — when a reused output_dir already holds a different `repair-manifest.json`, the BA lint loop publishes the batch and then raises (`ba_lint_loop.py:189-190`, `output.py:65-74`), and the next run reports `accepted` without replaying (`ba_lint_loop.py:256-269`); DK-700f-5 review follow-up M-2 | [open-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md](decision-kernel/open-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md) |
| `low` | KI-DK-20261223-time-limit-counts-snapshot-and-lint — `limits.seconds` is measured from admission (`runner.py:149`, checked at `:222`), so the lint loop's snapshot clone and lint run count against the specialist's time limit; DK-700f-5 review follow-up M-1; graded medium | [open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md](decision-kernel/open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md) |
| `low` | KI-DK-20261223-asking-for-ideas-by-schema-is-refused — a run whose caller names `leafcutter.options.v1` ends blocked with `no_capability`, although the kernel can generate ideas and its own skill allows the field; graded medium | [open-low-ki-dk-20261223-asking-for-ideas-by-schema-is-refused.md](decision-kernel/open-low-ki-dk-20261223-asking-for-ideas-by-schema-is-refused.md) |

## Resolved

None yet.
