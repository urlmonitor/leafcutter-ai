---
title: "A database test no longer fails at random on a busy machine"
date: "2026-12-28"
time: "06:30"
type: manual
components:
  - testing_quality
summary: "A test of the live-database lane sometimes reported the database as reachable and turned an unrelated pull request red. It now gives the same result every time."
description: "The stand-in database of the test no longer lets a second connection in, however late its thread is scheduled."
breaking: false
---

## Entry

The test stands in a database that answers its health probe and then refuses the next connection. The stand-in closed its door only after its own thread had seen the probe. On a busy machine the lane's next connection got in first and stayed open long enough to be judged healthy, so the test failed in a pull request that had not touched it.

The stand-in now has room for one connection and never takes it off the queue: the probe gets in, nothing after it does. It moved to its own file, `_database_stand_in.py`. The lane itself is unchanged.
