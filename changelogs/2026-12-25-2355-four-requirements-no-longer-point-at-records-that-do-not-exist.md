---
title: Four requirements no longer point at records that do not exist
date: "2026-12-25"
time: "23:55"
type: manual
components: 
  - decision_kernel
  - build_orchestration
  - ac_store
summary: The knowledge projection sync no longer fails on links to three requirements that were never written.
description: "ACS-1900a, BO-4600e-2, BO-4600e-3 and BO-4600e-5 drop their depends_on links to DK-1100c, DK-1100e and DK-1100f; each record's notes say which link is missing and when to restore it."
breaking: false
---

## Entry

Four requirement records depended on DK-1100c, DK-1100e and DK-1100f, whose records were never written, so the knowledge projection sync refused the whole store. The links are removed for now. Each record names its missing prerequisite in its notes, so the link can be restored once the record exists. No product code changes.
