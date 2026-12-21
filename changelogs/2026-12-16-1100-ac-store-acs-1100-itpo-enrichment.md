---
title: "AC store: IT-PO enrichment for 16 ACS-1100 honest-coverage records"
date: "2026-12-16"
time: "11:00"
type: manual
components:
  - ac_store
summary: "Sixteen ACS-1100 records gain their technical enrichment: assigned agent, complexity, declared files, IT requirements, test designs, contracts and doc links. The work dates from August and was blocked by a false check-ac-schema demand (KI-CG-015, fixed in #1488). Store records only, no code change; every record stays draft."
description: "docs/acceptance-criteria/ac-store/ACS-1100-honest-coverage-answers/: ACS-1100a-1, a-2, a-3, b-1, b-2, b-4, b-4-i, c-1, c-1-i, c-2, d-1, d-2, d-4, d-5, d-5-i, e-1. IT-PO fields only; criteria, title, readiness, req_status and depends_on unchanged. Facts re-checked against main on 2026-12-16 (moved functions, line numbers, counts); ACS-1100a-3 carries no declares_side_effect because the schema check derives false for it; ACS-1100e-1 keeps main's 2026-12-15 note about ACS-1100e-2."
commits:
breaking: false
---

## Entry

The IT-PO enrichment written for the ACS-1100 tree in August is now in the store. It was held back
by KI-CG-015, a check-ac-schema demand for `declares_side_effect` that #1488 showed to be a false
positive.

Each of the 16 records now names its builder, its size, the files it changes (`declared_files`),
its technical requirements and a test design. Facts that had drifted since August were re-checked
against main: functions that moved, line numbers and counts. Nothing main added since then was
overwritten. Every record is still `draft` and needs approving before it can be built.
