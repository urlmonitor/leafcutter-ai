---
title: "A script proposes the files a requirement's work will change"
date: "2026-12-29"
time: "05:00"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "A new command names up to 40 existing files a requirement will probably change, best first and each with a reason, without a model and without network. A second command measures it on past pull requests."
description: "The search mixes the words of the requirement, the paths it names, imports in both directions, the files of sibling requirements and the declared files. Everything is read from git at one commit."
breaking: false
---

## Entry

So far a build depended on the file list written while planning, which held only part of the files and was often missing.

- `python -m kernel.graphs.build_run.file_choice.search --workspace W --ac-id X` prints the proposals as JSON. `--rev` asks about an older commit.
- A file list in the requirement moves its files up. It no longer limits what is found, and a requirement without one is searched too.
- Tests, requirements, changelogs and generated indexes are never proposed.
- The same requirement at the same commit always gives the same list.
- `python -m kernel.graphs.build_run.file_choice.measure --repo R --end SHA --since DATE` replays merged pull requests, each from the state before its merge, and reports the share of the changed files that were proposed.
- An unreadable sibling requirement is skipped. An unreadable or unknown requirement, a wrong revision, date or folder ends with a message and exit code 2. The measurement counts merges it had to skip.
- No build uses the search yet. The step that chooses from the list comes separately.
