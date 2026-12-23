---
title: "Known issues — decision-kernel"
description: "Open, observed defects in the decision-kernel component: the kernel and its standalone agent runner under kernel/, including the business-analyst graph and its bounded lint loop. Recorded on sight so they are not lost, and read before adding new capability to this component."
type: reference
category: reference
status: active
created: 2026-12-23
last_updated: '2026-12-23'
components:
  - decision_kernel
related_docs:
  - docs/known-issues/README.md
  - docs/architecture/components/decision-kernel.md
---


# Known issues — decision-kernel

Observed defects in this component that are **not yet fixed**. This file exists so a
defect noticed in passing can be recorded in seconds, without authoring a full
acceptance criterion for something nobody has decided to build yet.

Opened on 2026-12-23 with the two review follow-ups of `DK-700f-5` (PR #1583).

## How to use this file

**Read it before adding new capability to this component.** Fixing what is already
broken takes precedence over building more.

**Adding an issue.** Write a new file in [`decision-kernel/`](decision-kernel/) with a
date-and-slug id, `KI-DK-YYYYMMDD-short-slug`, and add one row to the table below. The id
form, the severity scale and the file naming are the ones in [README.md](README.md).

**Hitting an existing issue.** Increment `Occurrences` and update `Last seen`. Do not
add a duplicate entry.

**Severity** is `blocker` (work cannot land) / `high` (silent wrong behaviour) /
`medium` (real but survivable) / `low` (noise, dead code, cosmetics).

---

## How this register is stored

This file is an **index**. Each known issue is its own file under [`decision-kernel/`](decision-kernel/), named `<status>-<severity>-<ki-id>.md`, so the directory listing answers "is anything open, and how bad" without opening anything:

```
ls docs/known-issues/decision-kernel/open-blocker-*   # anything critical open?
ls docs/known-issues/decision-kernel/open-*           # everything still live
```

Severity in the **filename** is a three-level index bucket (`blocker` / `high` / `low`). The original grading is preserved verbatim on each entry's own `**Severity:**` line — the bucket never overwrites it. `critical` indexes as `blocker`; `medium` indexes as `low`.

Fixed issues move to `decision-kernel/resolved/` and are no longer listed as open. They are kept, not deleted.

**Open: 2** (0 blocker, 1 high, 1 low) · **Resolved: 0** (counted from the directory 2026-12-23)

## Open

| Severity | Issue | File |
|---|---|---|
| `high` | KI-DK-20261223-manifest-conflict-after-publish-leaves-a-false-accepted — when a reused output_dir already holds a different `repair-manifest.json`, the BA lint loop publishes the batch and then raises (`ba_lint_loop.py:189-190`, `output.py:65-74`), and the next run reports `accepted` without replaying (`ba_lint_loop.py:256-269`); DK-700f-5 review follow-up M-2 | [open-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md](decision-kernel/open-high-ki-dk-20261223-manifest-conflict-after-publish-leaves-a-false-accepted.md) |
| `low` | KI-DK-20261223-time-limit-counts-snapshot-and-lint — `limits.seconds` is measured from admission (`runner.py:149`, checked at `:222`), so the lint loop's snapshot clone and lint run count against the specialist's time limit; DK-700f-5 review follow-up M-1; graded medium | [open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md](decision-kernel/open-low-ki-dk-20261223-time-limit-counts-snapshot-and-lint.md) |

## Resolved

None yet.
