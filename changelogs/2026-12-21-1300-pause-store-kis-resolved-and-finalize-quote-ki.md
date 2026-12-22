---
title: "Pause-store known issues resolved; finalize-feature quote bug filed"
date: '2026-12-21'
time: '13:00'
type: manual
components:
  - build_orchestration
summary: "KI-BO-20261022 and KI-BO-20260928 move to resolved after PR #1509; new KI-BO-20261221 records that finalize-feature.js still writes pause records as single-quoted raw JSON."
description: |
  Documentation only. KI-BO-20261022 (pause persist failed at gate BA in a maker workspace) and
  KI-BO-20260928 (pause verify rejects an enveloped read-back) are fixed by PR #1509 and move to
  docs/known-issues/build-orchestration/resolved/, with inbound links updated. KI-BO-20261101 and
  KI-BO-20260927 stay open with a dated note. New KI-BO-20261221 records that
  templates/workflows-js/finalize-feature.js:439 pastes the pause record JSON inside a single-quoted
  shell argument, so an apostrophe in the record breaks the write.
commits: []
breaking: false
---
