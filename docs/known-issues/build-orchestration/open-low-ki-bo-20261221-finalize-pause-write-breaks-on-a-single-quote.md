---
title: "KI-BO-20261221-finalize-pause-write-breaks-on-a-single-quote — finalize-feature.js writes its pause record by pasting JSON.stringify(record) inside a single-quoted shell argument, so any apostrophe in the record (gate prompt, record listing, branch name, context, or the built-in default prompt, which always contains two) breaks the command and the pause is not saved"
description: "medium — found by reading origin/main d14a5a54e on 2026-12-21, not reproduced. plan-feature.js moved to the shared pause store (templates/workflows-js/_shared/pause-store.js, percent-encoded record, ACD-1300e-3-iii) in PR #1509; finalize-feature.js still builds its own write command at line 439."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/README.md
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20261022-pause-persist-failed-at-gate-ba-in-a-maker-workspace.md
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20260928-pause-verify-rejects-an-enveloped-read-back.md
  - docs/architecture/adrs/ADR-024-interactive-pause-resume.md
---

# KI-BO-20261221-finalize-pause-write-breaks-on-a-single-quote — finalize-feature's pause record is single-quoted raw JSON

> Filed 2026-12-21. Index: [build-orchestration.md](../build-orchestration.md).
> Filename severity is the three-level index bucket (`low`); the original grading is the
> `**Severity:**` line below.

- **Severity:** medium. At the person-only merge gate the failed write is caught (`confirmWrite`,
  read-back) and the run ends `pause_persist_failed`, so nothing merges without a person, but the run
  cannot be resumed with an answer. At the step-3.5 closure gate the write result is not checked, so
  the run reports `paused_awaiting_input` with no record on disk, and a later resume finds nothing to
  answer.
- **Status:** open, no AC.
- **Occurrences:** 0 observed. Found by reading during the PR #1509 follow-up, 2026-12-21.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** cited on `origin/main` `d14a5a54e`:
  - `templates/workflows-js/finalize-feature.js:439` (`pauseAtGate`):
    `"... pause_store.py write --run-id " + runId + " --record '" + JSON.stringify(rec) + "'"`.
    Nothing escapes a `'` inside the JSON, and `{{config.output_root}}` is not quoted either.
  - `finalize-feature.js:424-425`: the default prompt, used when a gate passes no prompt, is
    `"Interactive gate '" + gateId + "' requires a human decision. ..."`, so it always contains `'`.
  - `finalize-feature.js:1268`: the closure-gate prompt carries `${BRANCH}` and
    `derived.listing_text` (ticket and record names), which can contain `'`.
  - `finalize-feature.js:1641`: the merge-gate prompt carries `${BRANCH}`.

## Symptom

1. A finalize-feature gate pauses (headless, or no usable live answer) and its record holds a `'`
   anywhere: prompt, listing, branch name or context snapshot.
2. The shell sees the `'` as the end of the `--record` argument. The rest of the JSON becomes extra
   words, so `pause_store.py write` refuses its arguments, or gets a truncated record that is not
   valid JSON.
3. Merge gate: the run ends `pause_persist_failed` with the step's error. Closure gate: the run says
   it is paused, but there is no record in `.leafcutter/paused_runs/`.

Both gates pass their own prompt today, so the default prompt only bites a future gate that passes
none.

## Mechanism

The shared pause store fixed exactly this for plan-feature: ACD-1300e-3-iii carries the record as one
percent-encoded argument, and the store's paths are absolute and double-quoted
(`templates/workflows-js/_shared/pause-store.js`, header lines 11-13 and 24). finalize-feature.js was
not moved to the shared store, so it kept the old hand-built command.

## Workaround

None inside the run. Answer the gate live (an interactive session) so no pause record is needed.

## Fix direction

Write finalize-feature's pause records through `_shared/pause-store.js`, as plan-feature does, and
drop the local `pauseAtGate` write/verify code. Test with a record whose prompt and context contain
`'`, `"`, `$` and a newline, at both gates.

**Pattern:** a fix made in the shared module, with one workflow still on its own copy of the old code.
