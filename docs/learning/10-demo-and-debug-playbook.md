# 10 — Demo, debugging, and provider outage playbook

Demo with a fresh, isolated **Synthetic Riverside** database and a **synthetic model**. Port Harcourt is the default `[7.02, 4.81]` lon/lat scope (`backend/app/config.py:14`); the fictional overlay is near that view but is not a record of actual city events. Use an authenticated admin workflow only in the isolated demo and never reveal a token. Substitute a labeled artifact or explicit gap for any failing step.

## Preflight

1. Read [chapter 02](02-actual-code-walkthrough.md). The container entry is Uvicorn `app.main:app` on port 8000 (`backend/Dockerfile:12`); `frontend/package.json:7` defines `npm run dev`, and `frontend/vite.config.ts:7` proxies `/api/v1` to `KITE_API_TARGET` or local port 8000. These are launch definitions, not a verified startup. Use a disposable/demo database and don't run real-provider ingestion just to prepare a screenshot.
2. Confirm the actual base URL plus `/api/v1/health` and `/api/v1/ready`. `backend/app/main.py:182` checks SQLite readiness and reports a separate `sources_status`; a 200 readiness response can coexist with degraded provider status. The frontend readiness label may say API connected even if provider coverage is degraded.
3. Find a known evidence record and validate label/source/time, data freshness, API and UI agreement, and geographic precision if present. Find one investigation and simulation only if implemented and pretested. Confirm any figures and model reports belong to the chosen run.
4. Prepare a local, clearly dated fixture or redacted screenshots, plus the verified API responses and links to source in the checkout. Rehearse no network, no basemap, and the return to a working state. Separate rehearsal from a confidential or shared environment.

## Five-minute talk track

| Clock | Action and wording |
| --- | --- |
| 0:00–0:40 | State civilian scope: “KITE helps inspect public evidence, gaps, and hypothetical scenarios.” Identify live, fixture, or recorded mode. |
| 0:40–1:35 | Show one readable evidence record. Follow its reference and tell the audience what time/place is known and what isn't. |
| 1:35–2:30 | Filter by a contract category. Compare list and map if present; explain missing or approximate positions rather than implying citywide coverage. |
| 2:30–3:30 | Show a verified cluster, model view, or anomaly. Explain grouping/ranking vs confirmation. If unavailable, show a classroom calculation labeled as such. |
| 3:30–4:20 | Show one verified investigation/brief (or trace an API record) and one limitation. Demonstrate a hypothetical assumption only if supported, clearly outside observed evidence. |
| 4:20–5:00 | Summarize what was proved, what remains unknown, and how provider failure changes confidence and access. |

## Extended demo (18–22 min)

- **0–4 min:** Run preflight, show mode and timestamps, then walk from provider/reference to normalized record. Compare one duplicate with an independent record if the dataset supports it.
- **4–8 min:** Cross-check an endpoint response and view state. Change filters and inspect what remains unknown. Verify map/list behavior or show the verified non-map component.
- **8–12 min:** Explain one actual model or transformation from code. Compute a toy metric by hand; contrast against the reported dataset/metric only if known.
- **12–16 min:** Trace the actual agent/tool registry, bound and stop reason if observable. Inspect a claim's citation and a missing piece of evidence. Distinguish hypothetical runs from investigations.
- **16–20 min:** Switch to an isolated mock outage if rehearsed. Show the real behavior and timestamp semantics. Restore the healthy test setup, recheck endpoints, and label untested branches.

## Debug in order

| Observation | First check | Next distinction |
| --- | --- | --- |
| App unreachable | Process URL/port, terminal output, liveness | Frontend dev server vs API process |
| API path returns 404 | Prefix, route registration, browser proxy/base URL | Wrong HTTP method typically yields 405 on a registered path; verify actual OpenAPI/handler |
| Input rejected | Method, content type, query/body/schema | Validation or app policy, not necessarily provider failure |
| Browser reports fetch/CORS failure | Network entry, origin and response headers | Browser-only block vs API error/direct request |
| API succeeds but view is empty | Confirm filters, state, page and timestamps | Actually zero vs hidden rows vs stale request overwriting current UI |
| Map blank, list works | Basemap/style requests, geometry, WebGL | Tile/style issue vs missing location vs API issue |
| Ingestion degraded | Last success vs last attempt; provider status and parser logs | Empty valid provider body vs timeout vs malformed response |
| Claims appear unsupported | Inspect tool result, filters and citation | Empty result, missed call due to budget, or incorrect synthesis |

Use request/run IDs where exposed, actual status, redacted logs, and a minimal fixture or exact repro steps. Avoid showing secret headers or dumping unnecessary raw payloads.

## Rehearse the implemented ingestion fallback in isolation

`backend/app/sources.py:109` accepts an HTTPX transport override, so an isolated fixture harness can inject a success, timeout, or status code without contacting a real provider. Set up a temporary SQLite database, inject structurally valid fixture responses and write a baseline. For a retry exercise, ensure the cache entry is past `cache_seconds` but inside `stale_seconds`; a still-fresh entry short-circuits before the outage path. Compare `cached`, last attempt, last success and `status` after an injected failure. Then test the same failure past the stale TTL, and restore a successful response. Use a controlled clock or fixture timestamps, not real-day waits.

| Inputs at fetch time | Expected from `sources.py:159` and `sources.py:341`, exercised with mocked providers by `backend/tests/test_sources.py:73` |
| --- | --- |
| Cache age below fresh TTL | Cached body/time without an upstream call. The ingest code still records a run attempt; this timestamp is not proof of a provider request. |
| Fresh TTL elapsed, request fails, age below stale TTL | Same cached body/time plus error; source state degraded. Cached OSM does not replace current same-area features. |
| No eligible cache, request fails | No body/time from this fetch, degraded status, no new evidence from that provider. Previously persisted observations are not deleted by this branch. |
| Fresh valid provider response resumes | Source state records successful retrieval; same stable IDs avoid duplicate signal insertion. Do not infer what the public source failed to capture during the outage. |

Interface and UI visibility of these states require a separate route/view trace. An observed stored timestamp or status is stronger demo evidence than describing what a future cache UI should do.

## Outage fallback ladder

1. If live data is working and validated, stay live. Otherwise pause affected steps and identify which dependency failed.
2. If a usable cached/local snapshot actually exists, label it stale/as-of with provenance and state affected coverage. A green liveness check does not make cached records current.
3. Without usable runtime data, switch to a labeled fixture or previously captured responses. Explain that demonstration mode proves only the inspected path and not current source availability. If UI or map is unavailable, show the verified API response and list/storyboard, not a claimed live success.
4. If neither is available, show the conceptual trace and disclose the gap. After restoration, confirm last successful ingestion and a fresh read before describing the system as current; do not conflate a successful retry with source completeness.

## Verification and provider check

| Check | Observed result / boundary |
| --- | --- |
| Backend | Final suite passed 35 tests, including grouped split, deadline, analytics coverage and malformed-provider cases. Ruff lint/format and mypy passed. Pytest warned about Starlette TestClient's deprecated HTTPX integration. |
| Frontend | Local ESLint, `tsc --noEmit` and all 13 Vitest tests passed; the mocked Playwright mobile journey passed in installed Edge (`KITE_E2E_CHANNEL=msedge`). |
| Unmocked browser through Vite proxy | The final Edge run passed all six screens at the default 0.60 threshold. The browser test asserts explicit classifier abstention, seven distinct canonical tool entries, report moderation and the scenario comparison. Browser data, report, and model were synthetic; live upstream ingestion was off. |
| Separate live-provider smoke (handoff, not rerun here) | Open-Meteo succeeded with modeled context; GDELT returned invalid responses or timed out; Overpass returned HTTP 502. Treat those as time-scoped provider observations, not as zero alerts or a current uptime guarantee. |

From `frontend/`, `npm run test:e2e` selects the mock; `npm run test:e2e:live` starts fresh synthetic FastAPI via `live-runner.ts`. Use an installed channel or install the corresponding Playwright browser before running; the default Chromium binary was absent on the verification host. Dashboard coverage is not public source completeness. No real-label predictive performance, production outage/recovery SLA, or Docker deployment was established in this pass.
