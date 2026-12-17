# KITE architecture

## Scope and implementation status

This is a source audit during the Port Harcourt upgrade, not a deployment inventory. The original baseline already had ingest/cache, report review, analytics, model artifacts and saved briefs. The later source snapshot adds Port Harcourt defaults (`4.81, 7.02`, 6 km Overpass radius), structured investigation assessments/citations, facility proximity context and accumulated operational/analysis records. These now have runtime code paths, not merely schemas; do not infer a live deployment, migration, retention policy, history UI or coverage from their presence. For exact request/response shapes use the running API's OpenAPI and the separately owned [backend contract](backend-contract.md), checking that both describe the same build.

```mermaid
flowchart LR
    User[Reader or contributor] --> Web[React workbench]
    Reviewer[Authorized reviewer] --> Web
    Web -->|same-origin API| Proxy[Vite dev proxy or Nginx]
    Proxy --> API[FastAPI and Pydantic]
    Web -->|viewport tiles| Tiles[OSMF raster tiles]
    API --> Review[Report submission and review]
    API --> Query[Signal stream and GeoJSON]
    API --> Compute[Clusters, anomalies and scenarios]
    API --> Agent[Fixed evidence tool registry]
    API -->|authorized manual run| Ingest[Ingestor and cache]
    Schedule[Optional in-process scheduler] --> Ingest
    Ingest -->|bounded fixed-endpoint requests| Providers[GDELT, Open-Meteo, Overpass]
    Ingest --> Store[(SQLite)]
    Review --> Store
    Query --> Store
    Compute --> Store
    Agent --> Store
    Agent --> Artifacts[(Trusted Joblib artifact files)]
    Train[Offline labeled CSV or synthetic training] --> Artifacts
    Train --> Store
```

### Data and control flow

- **Collect:** Ingestion applies configured area/center/radius, validates and normalizes provider JSON, and independently commits each provider's cache, health and records. Provider failure can leave last-known records intact. Administration and scheduling belong to the backend, not browser refresh.
- **Moderate:** Submit → deduplicate and rate limit → `UNVERIFIED`. Review can promote a `VERIFIED` community signal. The upgraded review handler removes that promotion and indexed dependent briefs/classification records when revoked. `REJECTED` reports cannot be reopened by the upgraded handler. Public reports and historical snapshots are distinct from published signals.
- **Inspect:** Query filters and pagination precede rendering. Unlocated observations stay in the stream; map and computations consume bounded subsets. Tiles and overlays fail independently. Demo mode exposes separately flagged synthetic evidence; it does not make public report submissions synthetic.
- **Investigate:** One published origin in one lane → fixed bounded tools → evidence, trace and structured assessment → one current saved brief per origin. The writer rechecks publication of referenced signals and can return a conflict. It is not a background autonomous service.
- **Compare:** Scenario inputs produce an illustrative index and proximity context. The backend stores a run snapshot; persisted inputs/outputs do not imply a supported replay/history API or reproducibility from changing live inputs.

## Entity relationships

Representative columns only. Dashed relationships below are logical/inferred (not SQL foreign keys); solid relationships are upgrade FKs with delete cascade from `BRIEFS`. Isolated entities are stored independently; JSON contains evidence and snapshots, not enforced references.

```mermaid
erDiagram
    REPORTS |o..o| SIGNALS : "promotes via report ID"
    SIGNALS ||..o| BRIEFS : "selected origin"
    BRIEFS ||--o| BRIEF_ANALYSES : "has assessment"
    BRIEFS ||--o{ BRIEF_SIGNAL_REFERENCES : "indexes dependencies"
    SIGNALS ||..o{ BRIEF_SIGNAL_REFERENCES : "referenced record"
    SIGNALS ||..o{ CLASSIFICATION_RESULTS : "advisory suggestions"
    REPORTS {
        string id PK
        string fingerprint UK
        string status
    }
    SIGNALS {
        string id PK
        string source
        datetime observed_at
        boolean demo
        json provenance
    }
    BRIEFS {
        string id PK
        string signal_id
        json evidence
        json trace
    }
    BRIEF_ANALYSES {
        string brief_id PK, FK
        json assessment
    }
    BRIEF_SIGNAL_REFERENCES {
        string brief_id PK, FK
        string signal_id PK
    }
    CLASSIFICATION_RESULTS {
        string id PK
        string signal_id
        json result
    }
    MAP_FEATURES {
        string id PK
        json geometry
        datetime retrieved_at
    }
    SOURCE_STATE {
        string id PK
        string status
        datetime last_success_at
    }
    SOURCE_CACHE {
        string key PK
        json body
        datetime retrieved_at
    }
    REPORT_RATE_LIMITS {
        string key PK
        datetime expires_at
        int count
    }
    MODEL_EVALUATIONS {
        string id PK
        json report
        string artifact
    }
    ANOMALY_RESULTS {
        string id PK
        datetime window_start
        json result
    }
    SIMULATION_RUNS {
        string id PK
        datetime created_at
        json inputs
        json result
    }
    INGESTION_JOBS {
        string id PK
        string status
        datetime started_at
        json result
    }
```

## Decision records

| Decision | Rationale and costs | Revisit when |
| --- | --- | --- |
| SQLite + SQLAlchemy, not distributed DB/queue | Simple persistent pilot; WAL and per-request sessions. Serialized writes, host filesystem dependency and process-local ingest lock. `create_all` is not a migration runner. | Need concurrency across replicas, tested migrations, geospatial indexes or centralized jobs. |
| Persist provenance and snapshots; compute patterns near read time | Current windows reflect published evidence. Aggregates are bounded and not exhaustively materialized; anomaly reads in the upgrade also write results. Snapshot retraction and retention require explicit policy. | Need time-travel reproducibility, read-only replicas, or audited historical replay. |
| Fixed evidence registry rather than LLM planner | No arbitrary tools, prompts, outbound actions or undisclosed reasoning; structured abstentions. Cannot answer open-ended investigations or establish independent corroboration. | A benchmark and bounded threat model justify something more flexible. |
| One configured ingestion area; distinct live/synthetic analytical lanes | Easier provenance, rollout and testability; no tenancy or comprehensive geographic coverage. | Need multiple regions with correctly scoped health, geometry, data rights and retention. |
| Provider adapters and basemap separated | Provider degradation does not fabricate data; map background can fail independently. Public vendors are best effort and have different terms. | Production load or availability demands alternate providers or hosting. |

Primary implementation: [`main.py`](../backend/app/main.py), [`db.py`](../backend/app/db.py), [`analytics.py`](../backend/app/analytics.py), [`agent.py`](../backend/app/agent.py) and [`api.ts`](../frontend/api.ts). See [engineering](engineering.md) for release gates.
