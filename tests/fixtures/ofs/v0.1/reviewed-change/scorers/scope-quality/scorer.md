---
name: Scope quality
scopeMode: task
model: judge-model-placeholder
labels:
  - value: clear
    score: 1
  - value: unclear
    score: 0
passingScore: 1
samplingRate: 100
---
Return clear when the proposed scope is bounded, assumptions are explicit, and
the verification plan checks the requested behavior. Otherwise return unclear.
