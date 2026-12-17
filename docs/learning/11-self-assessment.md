# 11 — Self-assessment and scoring

Score what you can explain and demonstrate, not how familiar it feels. Bring a notebook with a claim, source/observation, confidence, and next check for each item. Use chapter 08 for tasks and the answers only after the first attempt.

## 100-point rubric

Score each criterion using these anchors: **0%** absent/incorrect, **50%** plausible explanation but incomplete or untested (state what's missing), **100%** correct, reproducible evidence plus limitations. Use intermediate points only if you can explain the missing part. For implementation-dependent criteria, missing code is `not verifiable` and cannot earn full points; add conceptual credit where applicable, but keep scoring out of 100 and record blocked verification separately.

| Area | Points | Full-credit artifact |
| --- | ---: | --- |
| Product / epistemic discipline | 15 | An attributable claim, correct provenance, one scoped unknown and a separate simulation without fictional real-world events |
| Source trace and removal effects | 15 | Verified entry, imports/dependencies, handler/caller, types and downstream effects for one path; one counterexample or test |
| Python, API, SQLite | 15 | Explain validation vs annotations, aware UTC, idempotence and transactions; run/interpret a disposable fixture or test using actual code |
| ML and data quality | 15 | Correct calculations, split/leakage reasoning, baseline and class support, plus an actual pipeline/metric trace if available |
| Agent controls and evidence | 15 | Explain registry vs call budget, trace a replay, distinguish no-match, timeout and skipped; check citation entailment |
| Frontend and accessibility | 10 | Trace fetch lifecycle and latest-request policy; demonstrate keyboard, list/map failure distinction and simulation marking as applicable |
| Architecture / failure recovery | 10 | Justify modular boundaries and estimate capacity; demonstrate or document an isolated fail/recovery tabletop with known unknowns |
| Demo delivery | 5 | Timed rehearsal, visible mode and freshness, honest fallback; finish inside allocation |

**Bands:** 90–100 ready to teach and demo; 75–89 ready with stated caveats; 60–74 repeat weakest labs before a demo; below 60 return to walkthrough and exercises. **Integrity gate:** Any unsupported claim presented as verified, fictional event presented as real, or simulation mistaken for evidence blocks a readiness verdict until corrected, regardless of numerical score.

## Closed-notes prompts

1. Explain `event time`, `publication time`, and `ingestion time`; which can you safely substitute for a missing one?
2. What is the difference between a record, evidentiary root, cluster, and established event?
3. Why can 89% accuracy be weak with 85% negatives? Which of precision and recall is most consequential for your proposed decision, and why?
4. What do you record when a tool times out or never runs? Does a seven-tool registry imply seven calls?
5. Where can React display stale state while FastAPI remains responsive? How would you distinguish a failed map tile from a failed data request?
6. What would removing one route registration change? How would you test that without editing the shared checkout?

## Release handoff challenge

Without notes, explain why a green readiness badge, a passing unmocked synthetic browser journey, and a successful real Open-Meteo request answer three different questions. For full credit in the existing rubric, trace a typed citation to the saved brief and show what terminal report rejection revokes; give one abstention reason and show that it differs from `other`; explain why mapped facility proximity is not operational exposure. Award no live-performance credit for synthetic labels or synthetic browser content. Compare your checks to the [verification and provider log](10-demo-and-debug-playbook.md#verification-and-provider-check), not just a success badge.

## Assessment record

| Date/version | Area | Points | Evidence link or command | Gap and next check |
| --- | --- | ---: | --- | --- |
| _Fill in_ | _e.g. source trace_ | _/15_ | _file:line plus fixture result_ | _what would change score?_ |

Re-score after corrections using another fixture, not just memorized outputs. Keep a short unsupported-feature list so the demo script and learning material don't drift ahead of the implementation.
