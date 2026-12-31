---
title: No change can leave a requirement reference without its record
date: "2026-12-26"
time: "11:53"
type: manual
components: 
  - ac_store
  - commit_guardian
summary: A new check refuses commits and pull requests that leave a depends_on or expects_from reference without its record.
description: "The check reads the whole staged AC store. It names every record that references the missing ID, also when only a record was deleted or its ID changed. Gaps that already existed in untouched records do not block."
breaking: false
---

## Entry

The new hook `check-ac-dangling-refs` implements ACS-100a-6. It runs on every commit, in the required pull request job "AC store valid" and, as a report only, on pushes to main. It refuses a missing reference if the change added or edited the referencing record, or if the reference still had its record before the change. A store it cannot read ends in `could_not_check` instead of a pass, and the whole-store report on main now says `NOT VERIFIED` in that case.

The pull request job now compares with the first parent of the merge commit instead of the current tip of main. Otherwise, a repair on main could have made it refuse unrelated pull requests.

Git does not run commit hooks for a merge without conflicts. In that case only the pull request job applies the check.
