# 08 — Practical exercises

Use a disposable database/fixture where execution is possible. All invented records are classroom examples, not Port Harcourt events. If a source feature isn't implemented, submit a reasoned prediction labeled `not run`, then list the file or interface you'd need. Attempt first, then compare with [exercise answers](exercise-answers.md).

## A. Evidence triage (10 min)

A public bulletin announced “Facility X is scheduled to open at 09:00” on a fictional day. A mirror copies it. An unrelated query for confirmations fails. A simulation asks what happens if opening moves to 11:00. Write four brief lines: evidence, independence, unknown, simulation. Explain why a failed query must not be reported as an empty successful search.

## B. Trace a route across layers (20 min)

Choose one implemented API endpoint from the contract. Find actual entry, router prefix, path/method, handler, inputs/defaults and output schema/status, dependencies, repository/transform, and actual consumer or lack thereof. Walk one field from input to response. Record `path:line` for each hop. Identify what probably breaks if one import, registration or field is removed; don't remove it from shared code.

## C. Ingestion and time (20 min)

In a disposable fixture, provider P delivers source key `7` with purported time `2026-01-03T09:30:00+01:00` and delivers it again on retry. Provider Q publishes different text with source key `7` and no occurrence timestamp. Describe the rows and times after each delivery under a uniqueness policy of `(provider, source_key)`. Propose a database-level test that catches check-then-insert races. Explain which outcomes would differ under an explicit update-on-conflict policy.

## D. Metrics and leakage (20 min)

A positive label yields `TP=12`, `FP=8`, `FN=3`, `TN=77`. Calculate precision, recall, F1, accuracy and always-negative accuracy. If duplicate reposts straddle a temporal cutoff, describe a predeclared split policy. Give one error slice more informative than overall accuracy.

## E. Grouping and anomalies (15 min)

On a toy three-record dataset, `d(A,B)=0.25`, `d(B,C)=0.25`, `d(A,C)=0.50`. With threshold `0.30`, compare connected components and complete-link clustering. A bucket count of 18 follows a mean of 10 with standard deviation 4; calculate z. If the last 8 records are retry duplicates, explain what changes and what can't be inferred.

## F. Bounded evidence agent (25 min)

On paper use a teaching policy of max three calls, each returning at most two rows. First call yields an original bulletin; second times out; third yields a mirror. An optional fourth would check confirmations. Specify state transitions, stop reason, upper bound on rows, deduplicated evidence, and resulting unknown. Write replay assertions independent of elapsed milliseconds. Describe how result text containing instruction-like language should be handled.

## G. Frontend resilience (25 min)

Draw a view state machine for fresh, empty, stale, and unavailable with initial loading too. Plan a test where a slow request for `mobility` finishes after a faster `services` request. Add map style failure, no location, keyboard navigation, and simulation overlay checks. For any steps you actually run, record fixture/version and observable result.

## H. Release lab: publication, abstention, and persistence (30 min)

Trace `frontend/screens.tsx` brief submission through the API to typed citation and `assessment`, then find the test that races rejection against an investigation. What stays in SQLite and what disappears from the public feeds? Name the guard that rejects a streamed over-limit body before JSON validation. In Pattern Lab, compute selective accuracy and coverage for 12 test examples, three accepted, two accepted correct; explain why an abstained category is `unknown`, not `other`. Finally follow a scenario write to its audit row and contrast facility proximity with observed impact.

## I. System design and outage demo (30 min)

Assume 2,400 records/day at 3 KiB each for 60 days. Estimate raw disk size in MiB and state what's excluded. Outline a reversible provider-outage exercise in a disposable environment. List the artifacts needed to replay a failure, what an audience should see if stale data exists, and what the presenter must not imply if no fallback exists. Rehearse the five-minute version from chapter 10 and self-score using chapter 11.
