---
title: "KI-BO-20261221-finalize-person-gates-cannot-be-answered — /finalize-feature passes its argument as a string, so no person gate can ever receive an answer, and the gates look for their pause records under three different run ids"
description: "high — templates/commands/finalize-feature.md:17 runs Workflow(\"finalize-feature\", $ARGUMENTS). A string has no resume_answer, so resolveGate (finalize-feature.js:345-383) pauses at every person gate, and nothing documents the object form ({target, run_id, resume_answer}) that would resume it. The run id defaults differ: 'default-run' in the pause helpers (:345), 'finalize-<branch>' at step 3.5 (:1269), and the branch name at step 4 (:1634)."
type: reference
category: reference
status: active
created: '2026-12-21'
last_updated: '2026-12-21'
components:
  - build_orchestration
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/known-issues/build-orchestration/resolved/resolved-blocker-ki-bo-20260925-finalize-gate-accepts-agent-answers.md
  - docs/known-issues/build-orchestration/resolved/resolved-high-ki-bo-20260928-pause-verify-rejects-an-enveloped-read-back.md
---

# KI-BO-20261221-finalize-person-gates-cannot-be-answered — the documented call can only pause

- **Severity:** high. Through its documented entry point, finalize cannot get past its first person gate, so it cannot merge.
- **Status:** open. Mapped to the workspace lifecycle redesign (see [Resolved by](#resolved-by)).
- **Occurrences:** structural. Found by reading the code on 2026-12-21. Not yet reproduced in a run.
- **First seen:** 2026-12-21 · **Last seen:** 2026-12-21
- **Where:** `templates/commands/finalize-feature.md:17`. `templates/workflows-js/finalize-feature.js` on `origin/main` `3c7739948`: `resolveGate` `:328-400`, argument parsing `:464-474`, step 3.5 gate `:1266-1280`, step 4 gate `:1634`.

## What happens

1. The command runs `Workflow("finalize-feature", $ARGUMENTS)`, so `args` is a string such as `"EPIC-Foo"`.
2. `resolveGate` reads `args.resume_answer` (`:353`). A string has none, so every person gate writes a pause record and returns `paused_awaiting_input`.
3. To resume, the caller has to pass an object, `{target, run_id, resume_answer: {channel: "person", ...}}` (`:468-471`, `:1277`). The command and its skill document no such form.
4. The gates do not agree on the run id that keys the pause record:

| Site | Default run id |
|---|---|
| pause helpers `:345` | `"default-run"` |
| step 3.5 `:1269` | `finalize-<branch with / replaced by ->` |
| step 4 `:1634` | the branch name, else `"default-finalize-run"` |

A resume that supplies no `run_id` reads a different record at each gate. Even one that does supply it was paused under the default of whichever gate wrote first.

## Fix direction

Decision D3 of the redesign (2026-12-21): "no answer" means one thing in finalize, which is pause and change nothing, with one run id for the whole run, recorded at the start and named in the pause answer, together with the exact way to resume. The entry point passes a structured argument. The answer is accepted only from the person (the provenance rule kept from `KI-BO-20260925-finalize-gate-accepts-agent-answers`).

## Resolved by

Workspace lifecycle redesign, user decisions of 2026-12-21 (D1 automatic clearing only when provably safe; D2 hub branch deleted only when merged; D3 no answer = pause; D4 one identity per work). When the derived ACs are written, their ids replace the planned rows.

| Covered by | Must deliver | State |
|---|---|---|
| planned: finalize-feature v2 flow, step `answer-gates` and its `pauseResume` branch | one run id per run; the documented entry point can answer a gate; no answer = paused, nothing changed | not yet written |

**Mark resolved when:** every AC in this table has `work_status: done` on `origin/main`. Then move this file to `resolved/` and rename `open-` to `resolved-`.
