---
title: "A planning run repairs refused drafts itself"
date: "2026-12-30"
time: "16:30"
type: manual
components:
  - decision_kernel
  - ac_driven_dev
summary: "A refused draft goes back to its author up to two times per stage before the run stops, and the test designer answers with field contents that code writes into the records."
description: "DK-900d-2-iv and DK-900d-2-v. The planning run gives the findings of its check to the author itself, at most two times per stage, and records each refused attempt. An answer that leaves out or adds records is told both apart and asked for the whole set. In a planning run the test designer returns structured data instead of YAML files; code writes its fields and keeps every other byte."
breaking: false
---

## Entry

When a planning run's check refuses a draft, the run now gives the findings back to the author itself, at most two times per stage. Before, it stopped each time and somebody had to type `leafcutter resume`. After the second time it still stops as before. Every refused attempt is kept with its findings, and a text you gave with `edit` goes along each time. A check that broke is no longer taken for a refused draft: the run stops at once and no author is paid.

The technical planner and the test designer are now told from the start to return every handed record, also an unchanged one. If one is missing or added, the refusal names both apart and asks for the whole set again. An author whose record is no readable YAML is told the line, the column and the problem instead of only that it failed.

The test designer of a planning run no longer writes YAML files. It answers with the contents of its fields and code writes them into the records, so a comma or a colon in a sentence no longer makes a paid answer useless. Comments and layout of a record stay as they are. `plan-feature.js` works as before.
