---
title: "The presence-only merge-aware tests name the requirements they cover"
date: "2026-12-14"
time: "23:20"
type: manual
components: 
  - commit_guardian
summary: "The three tests in test_presence_only_merge_aware.py carried `# covers: UNKNOWN`; each now names the acceptance criterion whose behaviour it exercises."
description: "Test-tag change only; no hook or test logic changed. test_merge_bringing_in_branch_added_presence_only_assertion_passes covers GE-120e-1 (a check ignores work carried in by a merge). test_merge_resolution_adding_presence_only_assertion_is_refused covers GE-120e-3-ii (a fault introduced by the merge's own resolution is still blocked). test_plain_commit_adding_presence_only_assertion_still_refused covers BP-1100b-5 (an added presence-only assertion is refused). The file passes under AC_ENFORCE_STRICT=1 (3 passed)."
commits: []
breaking: false
---

## Entry
