---
title: "The commit checks also judge files with letters outside ASCII in their name"
date: "2026-12-30"
time: "17:00"
type: manual
components:
  - commit_guardian
summary: "A key in a file such as über.md now refuses the commit, as it does in plain.md."
description: "The commit checks find a staged file under its real name whatever letters the name holds, and their changes to such a file are staged or undone like any other (GE-120e-1-vi)."
breaking: false
---

## Entry

git writes the name of a file such as `über.md` in an escaped form. The commit checks looked for a file with the escaped name, did not find it and let the commit through, so a key in such a file was committed.

- Every commit check now gets the real file names. An over-long `docs/über.md` is refused like `docs/plain.md`.
- When a fixing check changes such a file, the change is part of the commit; what a judging check leaves in it is undone. This now also works for names with a space and for renamed files.
- git settings you hand over in the environment still reach the checks.
- A name with square brackets, such as `my[ab].md`, no longer makes the checks stage or undo your changes in `myb.md` as well.
- A file whose text is not UTF-8 no longer stops the checks for presence-only assertions, undocumented infrastructure settings, missing decision records, references to pattern requirements, agent spawn lists and agent verification. A few other checks still need UTF-8 text.
- Not covered: names with a double quote, a backslash or a control character stay escaped.
- Not covered: one file name that is itself not UTF-8 (possible on Linux), even of an untracked file, keeps all names outside ASCII escaped, and the checks overlook those files as before. The checks then print a line that names the file to rename.
