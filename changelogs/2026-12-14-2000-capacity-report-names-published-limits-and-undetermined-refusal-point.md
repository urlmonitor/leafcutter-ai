---
title: "Knowledge sync: the capacity report names its ceiling as published limits and the refusal point as not determined (KM-400f-3-i)"
date: "2026-12-14"
time: "20:00"
type: manual
components:
  - knowledge_management
summary: "The headroom report from knowledge sync and status now says that the ceiling it compared against is the backend's published limits, not the point at which the backend starts refusing writes. It states that point is not determined and lists the usages at which this backend is recorded to have refused anyway. The sync workflow declares the two measured read-only latches, both below the published 200,000-node / 400,000-relationship limits."
description: "New AC KM-400f-3-i under KM-400f-3, built and marked done. Code: knowledge/adapters/retention/capacity.py adds ceiling_basis, refusal_point and recorded_refusals to the headroom report and rewords its statement. knowledge/cli_sync.py adds the repeatable --capacity-recorded-refusal NODES,RELATIONSHIPS flag to sync, status and reclaim, and refuses a malformed value before connecting. knowledge/cli_generations.py relays the new fields in the status capacity report. .github/workflows/knowledge-sync.yml declares both measured refusals. docs/how-to/run-knowledge-retrieval.md and docs/reference/knowledge-publication-capacity.md document the fields and the flag. Tests: tests/knowledge/test_km_400f_3_i.py and tests/knowledge_live/publication/test_km_400f_3_i.py. Also carries a business-analyst memory note, memory/feedback_ba_km400f_failed_generation_reclaim.md."
commits:
breaking: false
---

## Entry

The capacity headroom check compares measured usage with a declared ceiling of 200,000 nodes
and 400,000 relationships, which are the hosting provider's published limits. Two hosted
instances latched read-only below those limits: one at 169,568 nodes and 251,326
relationships, the other at 189,950 nodes and 304,498 relationships. A report that reads
"75 percent, within headroom" therefore told the operator something nobody had measured.

The report now names the figures it compared against as the published limits. It states that
the usage at which this backend actually begins refusing changes is not determined, and it
lists each recorded refusal as the reason. If no refusal is recorded, it says so, and adds
that the absence of one does not show the published limits are the real refusal point. If no
ceiling is declared, it reports both the published limits and the refusal point as unknown.
A usage under the limits is worded as "under the published limits", never as a statement
that the publication will be accepted. The refusal and warning thresholds are unchanged.

Recorded refusals are declared with `--capacity-recorded-refusal NODES,RELATIONSHIPS`, which
can be repeated. A malformed value is refused before any connection is made. Declaring
refusals without the four ceiling flags is also refused.
