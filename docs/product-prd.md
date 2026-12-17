# KITE product requirements

**Status:** MVP implementation with a Port Harcourt pilot target. A feature described as a requirement is not a release claim. See [architecture](architecture.md) for the audited baseline and upgrade gates.

## Problem and audience

A local analyst, reporter, or civic operator must piece together news mentions, community observations, weather estimates, and map context with different timestamps, geographic precision, and reliability. KITE puts those inputs in one workbench while keeping the distinction between a report, an observed signal, a model output, and an independently confirmed event. Community contributors submit observations; designated reviewers decide which reports are promoted into the signal stream.

**Goal:** Enable a reviewer to go from a visible observation to a citable brief, inspect missing evidence, and explain what the system does not know. Initial geography: Port Harcourt, Nigeria. This is not a promise of comprehensive city coverage, exact locations, or live upstream availability.

## MVP scope and acceptance

| Workflow | Baseline observed in code | Acceptance criterion |
| --- | --- | --- |
| Living Map | GeoJSON signal, road, facility and cluster layers; signal-list fallback and browsable feature list | No marker for unknown coordinates; precision and source remain visible; tile or WebGL failure does not hide the observation list. |
| Signal Stream | Paginated text/category/location/date filters and signal detail | Reader can reach an investigation from a known signal and distinguish observation time, retrieval time, source and review status. |
| Pattern Lab | On-demand clusters, anomaly analysis, classifier evaluation when trained | Communicate insufficient/truncated history separately from no findings; synthetic metrics labeled; density/count patterns never presented as incidents. The upgraded UI distinguishes analysis status; test it against the deployed API. |
| What-If Studio | Bounded inputs and a deterministic baseline/scenario comparison | Show assumptions, baseline evidence and delta; never imply forecast, probability, passability, or recommended route. |
| Intelligence Brief | Fixed evidence tools, saved brief and visible step trace | Each successful step resolves to displayed evidence; missing/failed tools stay visible; repeated runs for the same signal do not create duplicate briefs. |
| Community Pulse | Public report submission/list; token-gated review and promotion | First submission is unverified, duplicates do not create new rows, only approved reports feed analysis, and revocation removes the promotion. Do not invite personal or sensitive details. |

Out of scope: emergency alerts or dispatch, surveillance of people, road routing or capacity claims, automated verification, citywide incident counts, causal inference, forecasting, and multi-tenant case management. The community list is public in the baseline, including supporting information and review notes; this is not a confidential reporting channel.

## Pilot release gates and measurement

1. Smoke-test Port Harcourt on a fresh live-mode DB: verify configured label/coordinates, record one ingestion attempt and source statuses, and inspect attribution, timestamps, and spatial precision. Empty or degraded feeds must stay honest. Repeat in demo mode; fixtures must remain recognizable as fiction and hidden when demo is disabled again.
2. Complete the map → signal → brief journey on desktop and mobile, including simulated upstream failure and missing tools. Create a report, review then revoke it, and check the feed and affected brief references. Record what is actually visible in the UI, not only what the API sends.
3. For richer briefs and persistence, require working API and UI paths, consistent citations and explicit missing-data treatment, restart/revocation tests, and a tested migration or documented fresh-DB constraint. A schema alone is not a shipped workflow.
4. Before public rollout, agree moderation, takedown and retention policies, verify provider usage/attribution, and rehearse backup/restore. No production availability or accuracy SLA is asserted.

**Pilot metrics (proposed, not instrumented):** Task completion and median time to a citable brief; share of sampled evidence links that resolve to their source or internal record; number of attempts where missing/stale/demo data is mistaken for live evidence (target zero in the pilot sample); source retrieval success and age by provider. These measure workflow quality, not city event recall.

See [data rights and provenance](data-engineering.md), [model limitations](ml-methodology.md), [agent contracts](evidence-agent.md), and [release verification](engineering.md).
