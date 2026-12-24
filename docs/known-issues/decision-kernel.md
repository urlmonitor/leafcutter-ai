---
title: "Known issues — decision-kernel"
description: "Open, observed defects in the decision kernel (kernel/): intake, routing, capabilities, interactions, run records and the host adapters. Recorded on sight and read before adding new capability to this component."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-24'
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

**Open: 2** (0 blocker, 0 high, 2 low) · **Resolved: 1**

## Open

| Severity | Issue | File |
|---|---|---|
| `low` | KI-DK-20261223-time-limit-counts-snapshot-and-lint — `limits.seconds` is measured from admission (`runner.py:149`, checked at `:222`), so the lint loop's snapshot clone and lint run count against the specialist's time limit; DK-700f-5 review follow-up M-1; graded medium | [open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md](decision-kernel/open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md) |
| `low` | KI-DK-20261223-asking-for-ideas-by-schema-is-refused — a run whose caller names `leafcutter.options.v1` ends blocked with `no_capability`, although the kernel can generate ideas and its own skill allows the field; graded medium | [open-low-ki-dk-20261223-asking-for-ideas-by-schema-is-refused.md](decision-kernel/open-low-ki-dk-20261223-asking-for-ideas-by-schema-is-refused.md) |

## Resolved

| Severity | Issue | File |
|---|---|---|
| `high` | KI-DK-20261223-manifest-conflict-after-publish-leaves-a-false-accepted — a foreign `repair-manifest.json` let the BA lint loop publish then raise, and a later run report `accepted`; fixed 2026-12-24 by DK-700f-5-v | [resolved-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md](decision-kernel/resolved/resolved-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md) |
