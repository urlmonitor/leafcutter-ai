---
title: The missing-reference check also covers deleted requirements
date: "2026-12-26"
time: "09:30"
type: manual
components: 
  - ac_store
  - commit_guardian
summary: ACS-100a-6 now asks for a check that refuses any change leaving a requirement reference without its record.
description: "The approved requirement covers references to records that never existed, records that are deleted or get a new ID while others still reference them, and applies the same rule to pull requests. The check itself is not built yet."
breaking: false
---

## Entry

PR #1611 reached main with four references to requirements that did not exist, and no pull request check noticed it. ACS-100a-6 already asked for a commit check, but only for the files being changed. It now also covers deleted records and changed IDs, names the changes that must pass, and applies to pull requests as well as local commits. Pushes to main report remaining gaps. This change contains only the requirement and its test design; the check follows separately.
