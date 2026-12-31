---
title: "KI-ACD-20261222-resume-takes-merged-stage-commits-as-its-own — plan-feature's crash-resume scan treats every plan-feature(<STAGE>) commit in origin/main..HEAD as this run's, so a branch that merged another run's stage commits skips every stage and reports Pipeline complete with nothing written"
description: "medium — occurred 2026-12-22 on ac/bo-4500d-6-routes-call-catch-up, which had merged fastlane/bo-4500d (carrying the BO-4500d run's plan-feature(BA), (IT-PO) and (TEST-DESIGN) commits). A new /plan-feature run for BO-4500d-6 skipped BA, IT PO and test design, returned a Pipeline-complete payload whose acs_written listed old BO-4500d ids, and wrote no file."
type: reference
category: reference
status: active
created: '2026-12-22'
last_updated: '2026-12-23'
components:
  - ac_driven_dev
  - build_orchestration
related_docs:
  - docs/known-issues/ac-driven-dev.md
  - docs/known-issues/README.md
  - docs/known-issues/ac-driven-dev/open-high-ki-acd-20261009-resume-reclassifies.md
  - docs/known-issues/ac-driven-dev/open-high-ki-acd-20261009-resume-reads-own-drafts-as-orphans.md
---

# KI-ACD-20261222-resume-takes-merged-stage-commits-as-its-own — a branch carrying another run's stage commits skips every stage

> Filed 2026-12-22. Index: [ac-driven-dev.md](../ac-driven-dev.md).

- **Severity:** medium. Nothing is lost and nothing wrong is written, but the run reports
  success for work it never did, and its `acs_written` names another run's records. A caller
  that trusts the payload moves on with no requirements authored.
- **Status:** open, no AC.
- **Occurrences:** 2. First: 2026-12-22, `ac/bo-4500d-6-routes-call-catch-up` after merging
  `origin/fastlane/bo-4500d`. Worked around by dispatching business-analyst, it-po and
  test-designer directly and committing each stage from the main loop.
  Second: `ac/human-work-hub`, which had merged two branches with stage commits of other runs.
  Worked around by excluding those branches in a session copy of the workflow script.
- **First seen:** 2026-12-22 · **Last seen:** 2026-12-23
- **Where:** on `origin/main` `65c57796e`, `templates/workflows-js/plan-feature.js`:
  - `:730-787` (`scanCommittedStages`): runs `git log --oneline origin/main..HEAD` and adds a
    stage key for every subject matching `plan-feature(<STAGE>`. It does not read the
    `run-id:` line the stage commits carry (`:362`), so it cannot tell this run's commits from
    merged ones.
  - `:2004`: the resulting set decides which stages are skipped.

## Symptom

1. Branch B merges a branch that holds an earlier plan-feature run's stage commits (for
   example, an AC branch updated from the build branch of the previous feature).
2. `/plan-feature` for a new request in B's workspace.
3. Every stage found in those commits is skipped; the run ends `Pipeline complete` and its
   `acs_written` lists the earlier run's ids. `git status` shows no new file.

## Workaround

Author on a workspace whose `origin/main..HEAD` holds no other run's `plan-feature(...)`
commits, or drive the stage agents directly and commit each stage by hand.

## Fix direction

Match on the stage commit's `run-id:` line (and the record ids it names) rather than the
subject alone, using `git log --format=%H%x00%B origin/main..HEAD`; or limit the scan to
first-parent commits authored after the run's own start marker.

**Pattern:** a resume marker that identifies the kind of step but not the run that did it.
