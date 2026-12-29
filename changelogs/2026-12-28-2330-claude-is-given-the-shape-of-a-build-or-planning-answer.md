---
title: "Claude is given the shape of a build or planning answer"
date: "2026-12-28"
time: "23:30"
type: manual
components:
  - decision_kernel
  - build_orchestration
summary: "Build and planning steps on Claude now hand over the shape of the answer as a JSON Schema, so a wrong form is corrected inside the call instead of stopping the run."
description: "Claude answers through its StructuredOutput tool within three turns. No other tool is offered. An answer that never gets the right shape is kept with its usage and reported as a refused answer. The business analyst's step is unchanged."
breaking: false
---

## Entry

A paid answer could be lost only because of its form: broken JSON, or a missing outer object.

- Build and planning steps on Claude now give the model the shape of the answer. Claude Code checks the answer against it and tells the model what is wrong, for at most three turns. No other tool is offered.
- Our own checks still apply to every answer. An answer given as text is still read as before.
- If no answer of that shape arrives, the step stops with a refused answer. Every answer of the call, the reason and the tokens of every turn are kept.
- The token budget of a step now counts for each request of a call, because a call can hold up to three. The recorded context size is that of the largest request.
- If the installed Claude Code is too old for this, the message says so and asks for an update.
- The test-breaker is told where the object its role describes belongs.
