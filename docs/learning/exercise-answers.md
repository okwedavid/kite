# Exercise answers

These are worked solutions to chapter 08, not claims that KITE implements the suggested policies.

## A. Evidence triage

- Evidence: The original bulletin announced a 09:00 schedule for fictional Facility X. It does not establish that opening occurred.
- Independence: The mirror is a copy, not a second independent source.
- Unknown: Actual opening time remains unknown. The confirmation query could not be completed; it did not return a successful zero-match result.
- Simulation: Under a hypothetical 11:00 opening, modeled opening is two hours later than the original schedule. It has no evidentiary weight.

## B. Route trace

A good answer contains source-line evidence for `entry → registered router → handler → schema/service → data or transform → response → consumer`, or explains exactly where the chain ends. Show both app-level and router-level path prefixes if applicable. A route registration removal likely removes its paths from dispatch and OpenAPI; a schema change can fail validation or serialize differently; removing an imported dependency can prevent module loading. Those are conditional until you establish actual wiring and test the specific change. A missing frontend caller is a valid documented finding, not a cue to invent one.

## C. Ingestion and time

Insert `(P, 7)` with known event time `08:30Z`; its retry must not create a second observation, though attempt metadata can be distinct. Insert `(Q, 7)` as a separate row with unknown event time. Independently retain publication/fetch time if available. Start two workers against a temporary SQLite database and submit the same provider/key concurrently, then assert exactly one evidence row and the expected success/conflict outcomes. Prefer a real uniqueness constraint and atomic conflict policy to app-only pre-checks. Update-on-conflict may revise canonical text or timestamps; require explicit rules about freshness and revisions so retries cannot erase newer information silently.

## D. Metrics and leakage

`P=12/20=0.60`; `R=12/15=0.80`; `F1=24/(24+8+3)=24/35≈0.686`; accuracy `(12+77)/100=0.89`; always-negative accuracy `85/100=0.85`, with no positive recall. For an unseen-future test, predeclare a cutoff, group by duplicate family, and exclude post-cutoff copies of pre-cutoff families from the unseen-family test (report what was excluded). Avoid using future observations in training just to keep groups together. Compare precision for original source types vs reposts, or compare categories with support counts.

## E. Grouping and anomalies

Connected components give `{A,B,C}` through bridging B. Complete linkage will merge either tied close pair first (depending on tie-break), but cannot join all three because their maximum pair distance is `0.50`. Initial `z=(18−10)/4=2`. If eight counts are duplicate deliveries, adjusted count is 10 and `z=0` only if the given baseline is itself appropriate for deduplicated counts. The spike alone establishes neither an incident nor normal reality.

## F. Bounded evidence agent

Plan → call 1 success (one original) → call 2 unavailable → call 3 success (one copy) → stop: call budget exhausted, confirmation lookup skipped. Upper bound `3 × 2 = 6` rows; two returned rows represent one root. State the original's claim with a citation; confirmation and failed provider coverage remain unknown. Replay should assert tool identities/args and sequence, outcomes, no fourth attempt, same evidence root, and same stop reason; do not match wall-clock elapsed time. Treat instruction-like strings as data, not permission or routing rules.

## G. Frontend resilience

Load starts with no empty claim; success with rows → fresh; success with justified zero → empty; failure with a previous usable snapshot → stale, with timestamp; otherwise → unavailable. A new request generation or abort signal prevents late `mobility` results from replacing `services` state. Simulate map style failure independently, keep textual results when supported, and do not fabricate points for missing location. Select an item and open/close evidence using keyboard only. Toggle simulation and assert observed item IDs/count, filters and evidence links remain unchanged. Report unsupported behaviors as failed or not run.

## H. Release lab

`frontend/screens.tsx:124` posts the anchor; `backend/app/main.py:401` starts the investigation; `backend/app/agent.py:548` moves to a write transaction and rechecks publication before saving. `backend/tests/test_upgrade.py:164` races review against assembly; the API rejects changed evidence with 409. Terminal rejection keeps the report ledger row and removes the community signal, its classification rows and verified-reference briefs, with conservative cleanup of untracked older live briefs when revoking publication. Historical private anomaly/simulation aggregates are not retroactively rewritten. `backend/app/body_limit.py:13` rejects oversized streamed payload before schema parsing, not with a normal 422 validation error.

Coverage is `3/12=25%`; selective accuracy is `2/3≈66.7%`. `unknown` is an abstention, while `other` is a trainable supported category. `backend/app/analytics.py:390` saves scenario input and result under a run ID; `facility_exposure` uses bounded stored inventory and straight-line proximity, not affected people, road availability, or facility disruption. See [the contract](../backend-contract.md#brief-and-seven-tool-registry) for exact trace names; require the canonical order plus legacy aliases for new responses, not the mock fixture's display labels.

## I. System design and outage demo

`2,400 × 3 × 60 / 1,024 = 421.875 MiB`; exclude indexes, WAL, SQLite page overhead, model artifacts and backups. Prepare a dated local fixture and isolated server/database, choose a known read path, capture a successful baseline, use a mock provider timeout, then restore and confirm recovery. Save version, mock scenario, redacted logs, endpoints/statuses, timestamped state and provenance references. If cached data exists, mark last successful time and affected coverage; if it doesn't, show unavailable or use a clearly labeled prepared fixture. Neither fallback proves a live condition or that outage handling has passed in production.
