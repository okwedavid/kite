# Engineering: reliability, testing, and security

## Runtime reliability

| Condition | Observed behavior | Operator check |
| --- | --- | --- |
| API responds, DB unavailable | `/api/v1/health` is liveness only; `/api/v1/ready` checks DB and can return 503. | Separate probes. A ready response can have degraded sources; inspect `/api/v1/sources`. |
| Upstream idle, throttled, invalid or down | Retain old timestamped records; use bounded cache fallback but do not seed fake data. Ingest at startup and between waits only when scheduling is enabled; manual overlap gets 409. | Compare last attempt/success, cached flag and record retrieval time. Investigate provider policy, request scope and upstream failures before raising polling. |
| Ingestion interrupted | Job state is persisted; a subsequent run marks unfinished prior jobs interrupted. Provider commits are independent, so partial progress can survive. | Run only one scheduling/ingestion worker per DB; do not treat job history as a distributed lock. Inspect DB and sources before replaying. |
| Cold start or history cap | Anomaly status can be `insufficient_data` or `truncated`; untrained classifier remains `not_trained`; brief can be `PARTIAL`. | Do not infer unremarkable activity from no usable comparison. Keep fixed-clock test fixtures and fresh demo DBs for repeatable checks. |
| Tiles/WebGL fail | The map page supports a feature list. On invalid/unavailable GeoJSON it can fall back to located signal rows. | Confirm list navigation, provenance, and basemap failure messaging with tiles blocked. |
| Restart/upgrade | File-backed SQLite retains state; model artifacts live separately on disk. Startup `create_all` creates missing tables, not versioned migrations. | Back up SQLite consistently (SQLite backup API or quiesce writers; include WAL semantics) and copy referenced artifacts. Rehearse restore to an isolated instance; do not assume schema compatibility or artifact-path portability. |

The upgraded backend limits request bodies (default 32 KiB) and applies an ASGI body receive timeout; this is not an end-to-end latency budget. DBSCAN and anomaly reads perform bounded computations, and anomaly GET can upsert persisted results. Simulations add a new snapshot on each successful POST; there is no idempotency key. Do not blindly retry mutations after ambiguous timeouts. Reporting deduplication and stable brief IDs do not replace a general idempotency design.

**Proposed operational signals:** per-source retrieval age, duration, retries and cache outcomes; HTTP latency/errors and saturation by route; job failures/interrupted state; SQLite busy/lock events and disk growth; partial traces by tool and analysis truncation; report rejections and rate limiting. Avoid raw reports, tokens or full evidence bodies in metrics/logs. There is no demonstrated telemetry stack, failover, load-tested SLO or retention job for all derived outputs.

## Test strategy and reproduction

Run in PowerShell with the project's locked dependencies (see [backend contract](backend-contract.md) for setup):

```powershell
# From backend/
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy app tests
```

```powershell
# From frontend/
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:e2e
```

Playwright needs its matching browser (`npx.cmd playwright install chromium`) or a configured installed browser; from `frontend/`, `$env:KITE_E2E_CHANNEL='msedge'` selects Edge for the same test command. The browser journey intercepts `/api/v1` and blocks tiles; it is not a browser-to-real-backend smoke test.

| Layer | Coverage in source |
| --- | --- |
| Backend API | [`test_api.py`](../backend/tests/test_api.py): empty/live and synthetic visibility, filters and pagination, reports/dedup/review/rate persistence, analytics, traces and CORS. |
| Source integration | [`test_sources.py`](../backend/tests/test_sources.py): mocked transport, normalized lineage, malformed payloads, throttle/retry and stale fallback, lock contention, and persisted job failure/interruption. |
| Quantitative | [`test_ml_analytics.py`](../backend/tests/test_ml_analytics.py): Haversine/DBSCAN, anomaly guards and positive case, CSV constraints, model/evaluation persistence and demo policy. |
| Upgrade | [`test_upgrade.py`](../backend/tests/test_upgrade.py): Port Harcourt defaults/fixtures, anomaly persistence, citation state, terminal rejection/dependency cleanup and review race, simulation persistence, and body limits/timeouts. |
| Frontend | [`screens.test.tsx`](../frontend/screens.test.tsx) checks browser states with mocks; [`journey.e2e.ts`](../frontend/journey.e2e.ts) covers mobile map list → signal → brief → report. |

**Observed during the audit:** 29 backend tests, Ruff check/format and mypy passed; 12 frontend tests, ESLint and TypeScript passed on the later working-tree snapshot. The mocked browser journey passed on installed Edge during the audit. The backend suite emitted a TestClient deprecation warning. No live source success, deployed UI/API integration, migration, restore or capacity claim follows from these checks.

**Release coverage still required:** run frontend against a real isolated file-backed backend with no upstream credentials/tokens in client builds; restart and verify persisted outputs and demo-off isolation; rehearse migration/restore from representative data; sample provider attribution/freshness and data scope on a low-volume Port Harcourt run; check slow/missing sources, rate limits, pagination boundaries, mobile keyboard accessibility and concurrent mutations. Define rollback and storage policy for run records/artifacts before a shared release.

## Security and privacy boundaries

- Admin ingest/review are disabled without a token. Configured credentials use constant-time comparison; use TLS, keep tokens out of builds/storage/logs, rotate on exposure and restrict admin routes. Browser review sends a manually entered credential; it is not per-user identity or an auditable role system. CORS allowlisting controls browser access, not authentication.
- Report submissions are public and peer-rate-limited with a persisted hashed peer key. Hashing a low-entropy address is not anonymization; treat DB and logs as sensitive. Trust forwarding headers only from known proxies and validate effective peer identity. At public scale add edge quotas/concurrency controls, including for compute-heavy investigation and simulation routes.
- Provider endpoints are fixed; the ingestor does not follow redirects or fetch publisher URLs from payloads. Citation links are untrusted external destinations, not attestations. Keep scheme checks, React text rendering and safe navigation; do not render provider HTML. Restrict egress to providers and alert on unexpected requests.
- Only load trusted Joblib artifacts; protecting the DB alone does not protect the serialized pipeline, and controlling a DB artifact path is also sensitive. Restrict write access to both, retain artifact checksums in a release manifest, and verify dependency locks and scans before shipping.
- Reports, supporting information, and review notes are public; prompts to avoid sensitive details are not moderation. Require takedown/retraction procedures and retention rules for live rows, caches, derived snapshots, backups and logs. A revoked promotion is not full deletion. Gate external sharing, commercial use and attribution via [data engineering](data-engineering.md).
