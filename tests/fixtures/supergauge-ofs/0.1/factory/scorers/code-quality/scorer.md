---
name: Code quality
description: Advisory LLM rubric. Recorded as an advisory judge; never a gate.
stages:
  - verify
labels:
  - value: good
    score: 1
  - value: needs-work
    score: 0
passingScore: 1
model: example-judge-model
---
Grade readability and test coverage of the candidate diff.
