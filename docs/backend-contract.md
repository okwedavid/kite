# KITE backend contract

## Start and check

From `C:\Users\DELL\Desktop\kite\backend` (PowerShell):

```powershell
uv sync --locked --python 3.12
uv run uvicorn app.main:app
```

The default live scope is Port Harcourt, centered at `[7.02, 4.81]` (longitude, latitude), with a 6 km Overpass radius. GDELT searches the place name and does not establish a 6 km match. For fictional data near the same map view, set `$env:KITE_DEMO='true'`. Synthetic Riverside fixtures are explicitly labeled, isolated from live analytics, hidden when demo is off, and never used as an upstream fallback. When enabled, startup replaces the old London-area synthetic fixtures and their derived briefs, anomalies and classifications. Relative timestamps are anchored to the initial seed; use a fresh demo DB to reset the windows. Swagger UI is at `/docs`; OpenAPI JSON is at `/openapi.json`.

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy app tests
```

From `backend/`, Docker (requires a running daemon):

```powershell
docker build -t kite-backend .
docker run --rm -p 8000:8000 -v kite-data:/data -e KITE_DEMO=true kite-backend
```

## API (`/api/v1`)

List responses are `{items:[...],total,limit,offset}`. `limit` defaults to 50 (1–100), `offset` to 0 (0–100000). Dates are ISO 8601 UTC in responses. Coordinates are nullable where applicable. Categories: `mobility`, `safety`, `health`, `services`, `logistics`, `other`. Verification states: `UNVERIFIED`, `VERIFIED`, `REJECTED`. Precision: `point`, `area`, `unknown`.

| Method and path | Contract |
| --- | --- |
| `GET /health` | `{status:"ok",demo}`; process liveness. |
| `GET /ready` | `{status:"ready",demo,sources_status:"ok"\|"degraded"}`; 503 if DB unavailable. Not-yet-run sources do not block readiness. |
| `GET /sources` | Page of `{id,title,url,status,last_attempt_at,last_success_at,error,cached,demo}`. Source IDs `gdelt`, `open-meteo`, `osm`, `community`, and opt-in `synthetic`. Statuses are `not_run`, `ok`, `degraded`, `available`. |
| `GET /signals` | Page of signals. `q` matches title/description and `location` matches location (case-insensitive ASCII SQLite substring); `category` matches exactly. `since`/`until` are inclusive ISO dates or datetimes (naive interpreted as UTC). Newest first, then ID. |
| `GET /signals/{id}` | `{id,title,description,category,location,lat,lon,precision,observed_at,retrieved_at,source,source_url,status,demo,provenance}` or 404. `source_url` can be null. GDELT dates are article discovery time, not verified event time; area is a search match, not a geocoded location. Open-Meteo values are model estimates. |
| `GET /reports` | Page of report objects, newest submitted first. Report fields: submitted fields plus `{id,status,created_at,reviewed_at,review_note}`. Public; do not submit personal or sensitive information. |
| `POST /reports` | `{description,category,location,observed_at,supporting_info?,lat?,lon?}`. Date needs a timezone and cannot be more than five minutes ahead. Supply both coordinates or neither. Returns 201 with `UNVERIFIED`, or 200 with the existing record for a duplicate (same normalized description/location/category). Valid attempts including duplicates count against a persistent per-peer limit; 429 includes `Retry-After`. |
| `PATCH /reports/{id}` | Admin-only `{status,review_note?}`. Returns the updated report. Only `VERIFIED` reports are promoted to signals (`report-{id}`). `REJECTED` is terminal (409 on reopen/promotion); a repeat submission does not create a new record. Revoking publication removes the signal, its classification outputs and any briefs tied to it through primary, related or derived evidence. When revoking an existing publication, older live briefs without reference tracking are removed conservatively. The rejected report stays visible in the report ledger, not the signal/map/investigation feeds. |
| `GET /clusters` | Page of `{id,title,category,location,lat,lon,signal_ids,size,demo}`. On-demand DBSCAN over up to 1,000 located non-weather signals per live/demo lane (48h), filtered before the cap: composite Haversine distance, time and category; at least three neighbors including self. |
| `GET /anomalies` | Page of `{id,category,location,window_start,count,historical_windows,historical_mean,score,demo}`. Fixed-seed Isolation Forest scores the latest completed rolling 24h count against up to 30 prior 24h windows for the category/location/lane. Empty windows are treated as unknown coverage, not zero; requires at least 14 populated windows with variation. Weather and records outside the scoring windows are excluded before the 1,000-row cap; lanes exceeding it are not scored. `X-KITE-Analysis-Status-Live` and `X-KITE-Analysis-Status-Demo` expose `ok`, `insufficient_data` or `truncated` per lane (`disabled` for demo when off). The existing `X-KITE-Analysis-Status` keeps its precedence: any `truncated`, else any `ok`, else `insufficient_data`. Positive results are upserted by window/category/area/lane; the listing computes the current window rather than serving archived findings. A result is about observed signal volume, not a verified event. |
| `GET /models/evaluation` | `{status,model,trained_at,demo,train_size,test_size,accuracy,macro_f1,labels,confusion_matrix,classification_report,dataset_sha256,random_state}`. `not_trained` until a permitted model is trained. A live report takes precedence over a synthetic report. |
| `POST /chat` | `{question,signal_id?,brief_id?,simulation_id?}` → `{answer,citations,suggestions}`. Optional context anchors an answer to a visible stored record. Replies use bounded local evidence and deterministic language, with no external LLM calls or writes. |
| `POST /investigations` | `{signal_id}` → brief. 404 for a missing/unpublished signal, 409 if cited signals lose publication during the run. No network or LLM calls. Re-running updates the brief for that signal. |
| `GET /briefs` | Page of saved briefs, newest first. |
| `GET /briefs/{id}` | `{id,signal_id,title,category,area,status,demo,created_at,summary,evidence,trace,limitations,assessment}` or 404. `status`: `COMPLETE` or `PARTIAL`; it does not mean verified. See evidence and registry contracts below. |
| `POST /simulations` | `{signal_volume,rainfall_mm,road_availability,concentration,radius_km,lat,lon}` → `{id,created_at,label,baseline,scenario,delta,limitations,radius_km,lat,lon,baseline_signal_ids,exposure}`. Inputs and outputs are saved under the run ID. Road availability and concentration are fractions 0–1; radius is `(0,100]` km. Each comparison object is `{signal_volume,rainfall_mm,road_availability,concentration,index}`; index is 0–100. Baseline counts nearby located live non-weather signals in 24h and uses nearby gridded interval precipitation when available. It bounds event and weather samples separately by location before applying the exact Haversine radius. Full baseline road availability is assumed. Neither result is a forecast. |
| `GET /map` | GeoJSON `FeatureCollection`; `[longitude,latitude]` coordinate order. Each feature has `properties.kind` (`signal`, `facility`, `road`, `cluster`), `title`, `id`, `precision` and optional source/context fields. Located signals are from the last 7 days; roads are `LineString`s and other features are `Point`s. Unlocated signals are omitted. OSM data attribution: © OpenStreetMap contributors. |
| `POST /ingestion` | Admin-only, no body. Returns `{job_id,trigger,started_at,finished_at,status,signals_added,features_upserted,sources}`. Manual and scheduled jobs are persisted. Upstream failures return `degraded` with any available cached results; an unexpected failure is recorded as `failed`; a prior unfinished run becomes `interrupted` at the next job start. Returns 409 if this worker is already ingesting. |

A valid explicit empty `articles` (GDELT) or `elements` (Overpass) list is a successful fetch. For Overpass it replaces the scoped map snapshot with an empty one; historical GDELT signals are retained. A nonempty list with no usable records within the provider's bounded normalization sample is a failed fetch: it is retried under the normal policy, does not update `last_success_at` or cache, and never replaces the Overpass snapshot. A valid fresh cache avoids the upstream request; a valid stale cache may serve as fallback under the stale TTL without refreshing timestamps. Previously cached unusable payloads are not reused.

Admin requests use `Authorization: Bearer <token>` or `X-Admin-Token`. If unset, admin endpoints are disabled (503); a wrong or missing token returns 401 when configured. Keep the token server-side, not in a public browser bundle. Configure trusted proxy handling or run Uvicorn with `--no-proxy-headers` if directly exposed; report limits use the connection peer seen by the app.

## Brief and seven-tool registry

`assessment` is nullable for legacy briefs. New briefs include `question`, `verification_status`, `confidence`, `independent_source_count`, `source_families`, `findings`, `unknowns`, `recommended_actions`, `stop_reason`, `tool_call_budget`, `tools_attempted`, `evidence_limit` and `classification`. Findings include `statement`, `evidence_ids` and `status` (`attributed` or `context_only`). The agent carries through the primary record’s review status and does not assign numeric confidence, treat different publishers or source families as independent, or promote a signal. `independent_source_count` is zero: the current system cannot establish event-level independence. An admin-reviewed report is not equivalent to independent corroboration.

Evidence keeps `{id,kind,title,source,source_url,details}` and adds `status` (`reported`, `reviewed`, `contextual`, `derived`, `synthetic`, or `unknown` for legacy) and nullable `citation`. A new citation has `{record_id,source,source_url,observed_at,retrieved_at,source_family,role,independence,verification_status,demo}`. Contextual/derived entries do not establish the primary claim. Null timestamps or URLs mean not supplied, not verified by some other means.

| Order / `trace.canonical_tool` | Backward-compatible `trace.tool` | Behavior | Maximum evidence |
| --- | --- | --- | --- |
| 1 `get_signal_details` | `signal` | Cite the selected published record and its existing verification status. | 1 |
| 2 `search_local_signals` | `related` | Query same-area records in the 48h ending at the anchor; cite same-category peers, excluding weather. | 3 |
| 3 `get_weather_context` | `weather` | Cite the most recent stored same-area Open-Meteo estimate in the six hours ending at the anchor. | 1 |
| 4 `get_nearby_critical_facilities` | `infrastructure` | From up to 100 same-area/lane stored facilities, cite those within 5 km of a located signal. Map retrieval can postdate the signal and does not measure availability. | 3 |
| 5 `find_related_incidents` | `clusters` | Cite a DBSCAN cluster containing the selected signal from an independently bounded, same-lane/area/category pool of located non-weather signals in the preceding 48 hours. Clustering suggests related records, not confirmed shared incidents. | 1 |
| 6 `get_anomaly_analysis` | `anomalies` | Check historical volume for the selected area/category using the last completed window at the anchor; persist positive findings. | 1 |
| 7 `create_intelligence_brief` | `classification` | Synthesize attributed findings from the gathered evidence; optionally add a saved classification suggestion or trained-model abstention. | 1 |

The anchor is the earlier of the signal timestamp and request time. Tools run in registry order, once each at most; evidence is capped at 11 and analytical signal queries at 1,000 rows. Each trace includes `{canonical_tool,tool,status,evidence_ids,detail,scope}` with `ok`, `no_data`, `degraded` or `skipped`. Old briefs retain their original short keys with a null `canonical_tool` until regenerated. An eight-second **soft** deadline skips unstarted optional tools and classification enrichment; primary citation and final assembly still run. The deadline cannot interrupt already running Python/SQL/ML operations. `stop_reason` is `registry_complete` or `deadline`.

Agent tests evaluate structure: exact registry, legacy aliases, evidence caps and citation references, deadline fallback, and revocation during assembly. There is no labeled, real-world ground-truth corpus for brief accuracy, claim entailment, or independent corroboration.

## Simulation exposure

`exposure` contains `{status,mapped_facility_count,synthetic_facility_count,nearby_signal_radius_km,facilities}`. It checks up to 1,000 stored facilities per enabled lane with Haversine distance and returns up to 25, real first then nearest. Each hit carries its ID, title, coordinates, distance, `relationship:"inside_input_radius"`, source, retrieval timestamp, demo flag, count of live baseline point/coordinate signals within 1 km, and up to five corresponding IDs (none for fictional facilities). Counts are inventory matches in a bounded sample, not population exposure, facility disruption, affected roads or travel accessibility. No mapped facilities does not mean no facilities exist. Geometry is not an inundation or impact boundary. Exposure does not change either scenario index.

## Runtime configuration

| Environment variable | Default / meaning |
| --- | --- |
| `KITE_DATABASE_URL` | `sqlite:///./kite.db`; use a persistent writable path. Docker uses `/data/kite.db`. |
| `KITE_DEMO` | `false`; seed and show synthetic fixtures only when true. |
| `KITE_ADMIN_TOKEN` | Empty, disables manual ingest and review. |
| `KITE_INGESTION_INTERVAL` | `0`, disables the scheduler; `60–86400` starts ingestion at startup and waits that many seconds between runs. |
| `KITE_AREA`, `KITE_LAT`, `KITE_LON`, `KITE_RADIUS_M` | `Port Harcourt`, `4.81`, `7.02`, `6000`. Configure together; one ingestion area per DB/deployment. |
| `KITE_MAX_BODY_BYTES` | `32768` (range 1024–1048576). Bodies are capped before parsing, including streamed bodies. Oversize requests return JSON 413, malformed length returns 400, and an upload exceeding the 15-second read deadline returns 408. |
| `KITE_CLASSIFICATION_THRESHOLD` | `0.60`, in `(0,1]`. Raw model probability below this value yields `unknown`. A CLI run reports coverage at the threshold in its own environment. |
| `KITE_CACHE_SECONDS`, `KITE_STALE_SECONDS` | `900`, `86400`. Fresh cache avoids network; stale cache is fallback on error. Historical signals and last known map geometry remain available as timestamped records when an upstream degrades. |
| `KITE_REPORT_LIMIT`, `KITE_REPORT_WINDOW_SECONDS` | 5 valid attempts per peer per 3600 seconds. |
| `KITE_CORS_ORIGINS` | Comma-separated allowed browser origins; localhost and 127.0.0.1 on ports 3000 and 5173 by default. |

Use one Uvicorn worker per database while ingestion is enabled: scheduler mutual exclusion and upstream pacing are process-local. Ingestion uses fixed endpoints, bounded response sizes and item counts, no redirect following, and at most two attempts per source. It does not immediately retry 429 or responses requesting a delayed retry. Source health is scoped to the current provider request; historical live records are not moved or deleted when the area changes. Start a fresh production DB if moving from a different city and you do not want its historical records served.

New audit tables are created additively in existing databases; back up the database before deploying. `anomaly_results`, `simulation_runs`, `ingestion_jobs` and `classification_results` have no public history routes or retention policy. Simulation and anomaly history are point-in-time aggregates; revocation updates future public results, not old private aggregate snapshots. There is no Alembic migration series, multi-worker job leasing, provider independence adjudication, cryptographic citation snapshot, or hard analytical timeout. In production, also enforce body/connection limits at the reverse proxy, monitor storage and source quotas, and use a labeled real dataset before relying on classifier performance.

## Classification experiment

The bundled [synthetic training CSV](../backend/app/synthetic_training.csv) contains 48 invented examples (eight per category). It is copied into Docker with `app/`, loaded by `--demo`, and marked `synthetic=true` so it cannot be trained as live data using `--csv`. It contains no observed Port Harcourt events.

From `backend/`, use a trusted labeled CSV with `text,category` and optional `group_id` (shared incident or syndication identifier). Include at least two labels, five distinct texts and four split groups per included label. Exact normalized repeats are collapsed; records with the same Unicode case/punctuation-normalized token sequence or the same `group_id` stay together. Seeded stratified group four-fold splitting selects an approximately 25% holdout containing all labels, before fitting the TF-IDF vocabulary. This does not detect all paraphrases or syndicated stories and is not a time-forward validation.

The model evaluation preserves raw argmax accuracy, macro F1, per-class report and confusion matrix. It also reports `ground_truth`, `split_method`, `train_groups`, `test_groups`, `overlapping_groups`, `abstention_threshold`, `accepted_count`, `coverage` and `selective_accuracy` (null if no accepted predictions). Synthetic evaluation checks pipeline behavior, not real performance; user-supplied labels are not independently validated.

Classification appears under `assessment.classification` and, when a model is available, as persisted advisory evidence. It reports `{category,status,reason,threshold,model_probability,dataset_sha256}`. Below threshold, missing vocabulary/model, or exhausted deadline yields `category:"unknown"` and `status:"abstained"`, distinct from the supported label `other`. Above or equal to threshold is `suggested`; scores are not calibrated or used to change the signal's category or verification status.

```powershell
uv run --locked python -m app.ml train --csv .\labeled.csv --artifacts .\artifacts
$env:KITE_DEMO='true'
uv run --locked python -m app.ml experiment --demo --artifacts .\artifacts
```

Train against the same `KITE_DATABASE_URL` as the API. Keep model artifacts and the database write-protected from untrusted parties; Joblib artifacts must be trusted. Demo scores are synthetic and cannot support real-world performance claims.
