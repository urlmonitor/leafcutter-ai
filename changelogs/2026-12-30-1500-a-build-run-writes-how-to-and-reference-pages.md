---
title: "A build run writes how-to and reference pages"
date: "2026-12-30"
time: "15:00"
type: manual
components:
  - build_orchestration
  - decision_kernel
summary: "A requirement assigned to how-to-author, reference-author or documentation-expert can be built by a build run: its author writes the one page, a script checks it instead of tests, the reviewer judges it."
description: "The three documentation agents are switched on in the list of producers (BO-3500e-3). Python and web requirements are built as before."
breaking: false
---

## Entry

A build run used to refuse every requirement assigned to a documentation agent.

How a page is built:

- The folder of the declared page decides who writes it: `docs/how-to/` belongs to how-to-author, `docs/reference/` to reference-author. This holds for all three agents, so documentation-expert never writes itself.
- The author writes only that page. It is also sent the files the requirement names in `doc_links`, to read only. A file that is missing, protected, ignored by git, no text, outside the workspace or too large for the step is left out; the largest goes first. The author and the record of the step get its name and the reason.
- No test is written, and there is no red check and no wrong-version run. Only writing and reviewing call a model.
- Instead of the green check the new script `scripts/build_orchestration/page_check.py` requires that the page changed (a new `created` or `last_updated` date alone is no change), holds more than headings and template text, has relative links that resolve, has a description in its frontmatter, and is linked from a page or an active requirement a person maintains. A generated page such as `docs/INDEX.md` does not count.
- The same script also runs three of the installed commit checks on the page: frontmatter, length and secrets. A page the commit would refuse for one of them is refused before the reviewer is paid. When the page holds something that looks like a secret, the only reason given is the rule and the line, never the text. The author is told the frontmatter fields and limits, and is sent the day and the ids in `docs/components.json`.
- A page that fails goes back to its author once with the reasons. After a second failure the run asks: retry, redraft or cancel.
- When the page passes, the run regenerates `docs/INDEX.md` and commits it with the page.
- A high finding of the reviewer stops the run, as for code.

What the start refuses before anything is claimed or paid for:

- The requirement does not say `test_required: false`, or gives no `test_rationale`.
- It declares anything but exactly one `.md` page below one of the two folders.
- Nothing links to the page yet. The link, or a `doc_links` entry that names the page, must be committed before the run starts.
- Git ignores the page or `docs/INDEX.md`, the index cannot be generated, one of the three commit checks is not installed, or the page's name holds a quotation mark, a backslash or a control character.

A build run that failed or was interrupted before this update cannot be continued with the continue command, whatever it builds. It is refused with the code `route_changed` and a message that names both versions of the route; start the requirement again. A run that only waits for an answer or for its merge is not checked for this and goes on.

Limits:

- The check does not look at anchors (`#part` of a link), at web addresses, or at whether the page is right. The last is the reviewer's part.
- The three commit checks run for every page, also in a project that does not run them at its commits. An installed check that crashes stops the run only after the author was paid. Other commit checks are not run ahead; a project's own check can still refuse the page at the commit.
- The author is told the default limits, 300 lines and 25 sections. A project that set others gets a refusal with its own numbers.
- The author has no tools. The writing guide its role refers to reaches it only when the requirement names it in `doc_links`.
- The stored receipt of BO-3500c-1 is not written.
