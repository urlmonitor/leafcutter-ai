---
title: "File-size check no longer refuses a commit because one git lookup was slow"
date: "2026-12-22"
time: "15:00"
type: manual
components:
  - commit_guardian
summary: "check-file-size now gives each git call 120 seconds instead of 15, so a large merge on a busy Windows machine is not refused as INDETERMINATE when git is only slow. A git call that really hangs still refuses."
description: "GE-127b-1-ii. One-line change to _SUBPROCESS_TIMEOUT_SECONDS in templates/scripts/commit_guardian/_file_size_ratchet.py, plus a unit test."
commits:
breaking: false
---

## Entry

On 2026-12-22 the hand-run merge commit for PR #1135 (5,622 staged paths) was refused twice by
`check-file-size` with `INDETERMINATE: reason=the previous lengths could not be read: git could not
be invoked (... timed out after 15 seconds)`. No file was over its limit. The check starts git once or
more for each staged file and each merge parent, and each call had a fixed 15-second limit. On a
loaded machine a single `git cat-file -e` can take longer than that, and the timeout was reported as
"git could not be invoked", which refuses the whole commit.

The per-call limit is now 120 seconds. A git call that does not finish inside it still ends in the
same could-not-be-read INDETERMINATE verdict (GE-127b-1-i), so a genuinely hung git still blocks.
