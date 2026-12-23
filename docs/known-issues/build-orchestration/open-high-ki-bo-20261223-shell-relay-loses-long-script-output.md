---
title: "KI-BO-20261223-shell-relay-loses-long-script-output — plan-feature loses a script report that is longer than the agent tool shows inline"
description: "high — shell-runner sees only a 2 KB preview of long output, so the rule check of a 77-record run came back without an exit status and the run aborted although the check had passed. The pre-pass report and a pause record were lost the same way."
type: reference
category: reference
status: active
created: '2026-12-23'
last_updated: '2026-12-23'
components:
  - build_orchestration
  - ac_driven_dev
related_docs:
  - docs/known-issues/build-orchestration.md
  - docs/architecture/adrs/ADR-070-shell-runner-runs-workflow-shell-commands.md
  - docs/known-issues/build-orchestration/open-low-ki-bo-20261101-shell-reply-schema-admits-a-wrapped-reply.md
---

# KI-BO-20261223-shell-relay-loses-long-script-output — plan-feature loses a script report that is longer than the agent tool shows inline

> Filed 2026-12-23. Index: [build-orchestration.md](../build-orchestration.md).

- **Severity:** high. The more records a planning run has, the more certain it is to stop, and the
  message says that the check failed when it passed. Every later stage has to be driven by hand.
- **Status:** open. No AC.
- **Occurrences:** 4, in two sessions:
  - 2026-12-23, run `wf_bb0f690f-f95`, workspace `ac/human-work-hub`: `rule-check-itpo`, twice.
  - 2026-12-22, another planning session: once in the pre-pass (`design_prepass.py`), once when a
    pause record was written. Known from that session's notes, not re-run here.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-23
- **Where** (`origin/main` `67a2f73af`):
  - `templates/workflows-js/plan-feature.js`, `runRuleCheck()`: parses the relayed stdout with
    `JSON.parse(reply.output)`. `runStageScript()` does the same.
  - `templates/workflows-js/_shared/workspace-answer.js`, `shellStepReply()`: refuses a reply that
    carries no numeric exit status.
  - `templates/agents/shell-runner.md`: says nothing about output the tool cuts off.

## Symptom

> the check produced no readable report (no valid answer was received from rule-check-itpo (the
> reply carries no exit status))

The run handed the "failure" back to it-po, checked again, failed again and aborted. Running the
same command directly gave exit 0, verdict `passed`, 77 records checked.

## Mechanism

1. The report was 49.6 KB. The agent's shell tool stores output of that size in a file and shows
   only the first 2 KB.
2. shell-runner relayed the preview. In the first reply it explained that the harness had not shown
   an exit status; in the second it left the status out without a word.
3. The workflow reads this as a failed check. It cannot tell "the check failed" from "the report did
   not get through".

The pause record is the same weakness in the other direction: the agent retyped a long record, the
text changed, and the read-back did not match (`pause_persist_failed`).

## Workaround

Run the step's command directly, read the report, and drive the remaining stages by hand.

## Fix direction

- Let the script write its full report to a file and print a short JSON answer: verdict, exit
  status, counts and the report's path. A step that needs the details reads the file.
- Report "no readable answer" as its own outcome, not as a failed check that goes back to it-po.
- The graph port removes the relay: ADR-084 section 3 runs script steps as Python nodes.
- Test with a report larger than the inline limit.

**Pattern:** a language model used as a byte-exact pipe.
