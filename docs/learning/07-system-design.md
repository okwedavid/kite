# 07 — System design: boundaries, failure, capacity

The intended architecture is a modular monolith using FastAPI, SQLite, pandas/sklearn, and a Vite frontend, with a bounded evidence agent. The following is a review model, not verification of a deployment or exact package graph.

```text
Public providers -> adapters -> normalization/provenance -> local data
                                                             |     |
                                  analytics/ML <- snapshot --+     |
                                      |                             |
                                  derived outputs -> evidence tools |
                                           |               |        |
                                           +--------- FastAPI ------+
                                                          |
                                                    React views
Separate hypothetical inputs -> simulation -> labeled outputs
```

## Architecture decisions to defend

| Choice | Benefit | Cost / trigger to reconsider |
| --- | --- | --- |
| Modular monolith | Fewer deployment and network boundaries; easy local tracing | Poor module discipline creates hidden coupling; revisit separation if distinct scaling or isolation needs recur |
| SQLite | Small operational footprint, transactions, reproducible local demos | Serialized writers, backup/recovery discipline; reconsider for sustained lock waits or multi-instance writers |
| Batch tabular ML | Easy fixture runs and reproducibility | Peak memory and write pressure; consider incremental/chunked paths when measured |
| Deterministic agent | Finite decision paths, auditable output | Coverage depends on explicit rules/tools; add capabilities only with a testable scope and bounded cost |
| Map plus list | Spatial and textual cross-checking | Map precision can mislead; retain provenance and non-map access |

Define ownership: provider adapters import domain/validation contracts, not UI; use services to orchestrate storage and derivation; keep endpoint handlers focused on transport. Do not turn every table into a public contract. Where one response draws from multiple computations, identify exactly what snapshot those outputs represent. Late-arriving data can revise a historical view: distinguish event time from when KITE first observed it.

## Capacity: a back-of-envelope example

At 1,000 raw records/hour averaging 2 KiB each, raw payloads alone are about `1,000 × 2 × 24 × 30 / 1,024 ≈ 1,406 MiB` over 30 days, before indexes, database/WAL overhead, artifacts and backups. A 40-request burst and a per-request maximum of 7 operations implies up to 280 calls only *if* the budget is seven calls; seven tool definitions do not prove that limit. If one writer can commit about 50 short transactions per second, 100 sustained independent writes/s will build a queue unless batching or another policy reduces transaction count. Measure lock wait, rows scanned, model runtime, memory, and end-to-end tail latency before changing architecture.

## Failure and recovery tabletop

| Fault | Preserve | Verify |
| --- | --- | --- |
| Sources time out | Known evidence, timestamps, last good snapshot if implemented | Bad attempts don't mislabel freshness or imply a quiet day |
| Ingestion replay after restart | Idempotence and run outcomes | Reprocessing doesn't multiply independent evidence |
| SQLite contention/disk-full | Last committed coherent state | No partial batch masquerades as completed; errors observable |
| Model/evaluation unavailable | Evidence and limitation | No invented metrics or scores; unaffected views still work if their dependencies permit |
| Map style or WebGL unavailable | List and source trail if implemented | Data API status and basemap status aren't conflated |
| Snapshot mismatch | Clearly stated incompleteness or coherent retry | Brief and model results are traceable to actual versions |

For recovery, rehearse a restore on a disposable copy and measure the observed recovery time and recovered data horizon. A backup is not proven by file existence. Do not copy a live SQLite database file blindly while WAL contains committed changes; use a consistent snapshot/backup mechanism and verify restored queries. Observe success rate, ingest lag, coverage by source, deduplication outcomes, data/API failures and model artifact version. Logs should summarize, correlate and avoid dumping credentials or unnecessary provider payloads.

## Work a simulation without confusing it for evidence

`backend/app/analytics.py:330` uses a 24-hour capped live, geolocated baseline with a radius filter; excludes weather from event volume, uses latest nearby modeled interval when available, and assumes baseline road availability 1.0. The index at line 348 is `100 × [0.30 × min(volume/50, 1) + 0.25 × min(rainfall/50, 1) + 0.30 × (1−roads) + 0.15 × concentration]`. Fictional `(10, 0, 1, 0.5)` gives `13.5`; `(20, 25, 0.8, 0.35)` gives `29.50`, a delta of `16.00` index points. Missing weather's assumed zero is not observed absence of rain.

`facility_exposure` at line 260 inventories bounded mapped facilities in-radius, with synthetic counts separate and live baseline proximity links within 1 km. Proximity neither changes the index nor implies impact, accessibility, or service status. Simulations persist input/result with a run ID, not new observations. The ledger also records positive anomalies, ingestion jobs, and classifier outcomes. These private audit records have no public history or retention policy; public anomaly reads recompute the current window. The process-local ingest lock is not multi-worker job leasing. Additive tables are not a versioned migration strategy.

## Civilian scope and product integrity

Publish only the detail needed for public understanding; prefer explicit precision bounds and aggregate representation over exposing sensitive personal details. Make retention, provenance, and corrections deliberate. Keep unavailable separate from zero and never portray hypothetical outcomes as reported observations. These are design and validation criteria; check actual product behavior before promising them.

**Checkpoint:** Choose one architectural change you would defer. State the measurement you would collect, a threshold for revisiting it, and how you would roll back without losing provenance.
