# Evidence agent: contracts, safety, and traces

## Boundary

`POST /api/v1/investigations` accepts a known, visible `signal_id`; it accepts no prompt, URL, tool name, command or arbitrary parameters. Unknown or hidden IDs return 404. The agent runs inside FastAPI and only reads stored contextual evidence and a trusted local classifier. There is no LLM, browsing, external tool dispatch, intervention or authority to change a signal's verification/category. User, publisher and OSM text are data, not instructions. Saving the output is a database write, not an externally executed recommendation.

## Tool registry

The [registry](../backend/app/agent.py#L57) has seven fixed steps, at most one call each and 11 evidence items before ID deduplication. The trace contains canonical tool names alongside the short keys below; see [canonical contracts](backend-contract.md#brief-and-seven-tool-registry). The anchor is `min(origin.observed_at, now)` in UTC. Signal history is bounded to 1,000 records in the origin's lane. The 8 s soft deadline can skip optional work, not interrupt in-flight work; primary citation and final synthesis still run.

| Tool | Inputs and selection | Output and constraints |
| --- | --- | --- |
| `signal` | Origin | One source record; preserve verification, precision and timestamps. |
| `related` | Same exact area/category, prior 48 h up to anchor; exclude origin/weather | Up to three related signals, not independent corroboration. |
| `weather` | Same area, up to six hours prior, eligible Open-Meteo record other than origin | At most one interval estimate, not station truth; no lookup on the network. |
| `infrastructure` | Coordinates required; first 100 stored same-area/lane map features ordered by ID; sort by approximate distance | At most three within 5 km. Operational availability remains unknown; no coordinates → skipped. |
| `clusters` | Recent 48 h candidate set and origin membership | At most one containing DBSCAN cluster; skip if recent cap reached. Evidence lists at most 20 IDs, not necessarily all members. |
| `anomalies` | Same category/area/lane and latest completed window before anchor's UTC hour | At most one elevated count result. Skip when historical cap reached or baseline is ineligible; an eligible but unflagged group yields no data. |
| `classification` | Origin title plus description; lane-matched local artifact | At most one top class, raw model probability (rounded) and training dataset fingerprint; absent model or no vocabulary overlap → no data; loading failure → degraded. |

The earlier baseline had no scope or deadline metadata, returned `no_data` where some upgraded tools use `skipped`, allowed up to 48 h for weather, and stored only the brief snapshot. Newly generated assessment/citation fields should not be assumed present for legacy briefs. On reads, absent fields and legacy evidence should be tolerated.

## Trace and interpretation

Evidence has an ID, kind, title, source, optional URL and details. In the upgrade, evidence status distinguishes reported/reviewed/contextual/derived/synthetic and `citation` adds record ID, source family, role, time where available, lane, verification and explicit independence status. Trace rows expose tool, status, referenced evidence IDs and public detail; upgraded trace also carries scope. `ok` means evidence was emitted, `no_data` means no eligible output, `skipped` means a guard prevented useful execution, and `degraded` means an exception. The brief is `COMPLETE` only if all steps are `ok`, otherwise `PARTIAL`; neither is a claim that an incident occurred.

**Captured smoke trace:** A fresh in-memory app with `demo=True`, no scheduler and no trained model returned `PARTIAL`, `demo=true`, `stop_reason=registry_complete` for `demo-mobility-0`. In registry order, the status and evidence counts were `signal ok (1)`, `related ok (3)`, `weather no_data (0)`, `infrastructure ok (2)`, `clusters ok (1)`, `anomalies skipped (0)`, `classification no_data (0)`. This is synthetic execution evidence, not a provider or incident record.

Illustrative partial trace for an unlocated headline with a classifier failure (fictional IDs):

| Step | Status | Evidence IDs | Reading |
| --- | --- | --- | --- |
| signal | `ok` | `gdelt-example` | Area-match headline, unverified. |
| related | `ok` | `gdelt-related` | Similar headline; independence not established. |
| weather | `no_data` | — | No eligible same-area estimate in the window. |
| infrastructure | `skipped` | — | Origin has no coordinates. |
| clusters | `no_data` | — | Origin is not in a returned cluster. |
| anomalies | `skipped` | — | Insufficient eligible historical windows. |
| classification | `degraded` | — | Local model unavailable; no score invented. |

The assessment gives the question, attributed/context-only findings, linked evidence IDs, unknowns, source families, budget/use, stop reason and human review suggestions. It explicitly does not assess confidence or count independently corroborating sources. A diversity of source families does not prove independence. Inspect original citations, time basis and place precision before taking any action. Tool errors shown to clients are generic; operational logs are for restricted operators. Traces describe execution, not hidden reasoning or immutable audit logs.

## Persistence and checks

Rerunning an origin replaces the current brief with the same ID. Newer code stores the assessment plus an index of signal dependencies and rechecks that those signals are published immediately before saving (conflict → 409). Revoked community promotions invalidate dependent briefs found via that index; public exports, saved scenario snapshots, and previously viewed records are not retroactively updated by this action. Check that every trace/finding evidence ID resolves, demo and live evidence stay separate, missing or failed tools remain visible, and neither outputs nor classification alter verification. Before declaring the upgrade shipped, exercise restart, concurrent revocation, legacy rows, absent model and a deliberately degraded tool. See [engineering](engineering.md) for test scope.
