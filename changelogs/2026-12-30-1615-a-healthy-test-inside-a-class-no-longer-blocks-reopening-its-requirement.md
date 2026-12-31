---
title: "A healthy test inside a class no longer blocks reopening its requirement"
date: "2026-12-30"
time: "16:15"
type: manual
components:
  - testing_quality
summary: "The check against reopening a requirement now finds covering tests inside unittest and pytest classes instead of calling them all failing."
description: "The check addressed a test without its class, so pytest could not find it. It now puts the classes in front of the name wherever it is certain which test the tag belongs to."
breaking: false
---

## Entry

The check that blocks reopening a done requirement while its tests fail left out the class of a test. pytest could not find such a test, and the check reported it as failing. That blocked reopening each of the about 1390 requirements with a covering test inside a class.

- Tests inside classes, nested ones included, are now judged by their own result. Tests with the same name in several classes are told apart by the line of their tag.
- A class test that really fails still blocks.
- Where it is not certain which test a tag belongs to, it still counts as failing, as before. That holds for 26 tags in 19 requirements: 21 stand outside a test, most of them above a class, and 5 are on tests another class inherits. The requirement TQ-100c-2-iv lists them. A tag above a class works again once it is moved into the test.
