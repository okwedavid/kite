# KITE Interview Defence Guide

Port Harcourt | 130 oral-defence questions

**Evidence standard.** The tie-ins distinguish source inspection from design and verification prompts. Source inspection does not establish deployed routes, live provider behavior, browser behavior or model performance. Do not cite checks proposed in the questions as completed tests.

**Source anchors.** Backend: `backend/app/main.py`, `agent.py`, `analytics.py`, `ml.py`, `sources.py`, `db.py`, `schemas.py` and `config.py`. Frontend: `frontend/api.ts`, `map.tsx`, `visual.tsx`, `screens.tsx` and `ui.tsx`. Names refer to inspected source, not a deployment.

**Rebuild this PDF.** From the repository root with Python 3.12, run `python -m pip install -r scripts/interview-pdf-requirements.txt`, then `python scripts/generate_interview_pdf.py`. Use `--output` to select a different PDF path. The generator validates the question counts, page text, bookmark hierarchy and internal link destinations before writing.

**How to practise.** Answer in 30–60 seconds: state the claim, explain the mechanism, then name evidence that would confirm or falsify it. Answer the follow-up without inventing a result. Never promote a report to verified fact or a scenario to a prediction.

## Fundamental

### F01. What problem does KITE solve?
- **Answer:** It helps people inspect and compare evidence about conditions in Port Harcourt, not determine ground truth automatically.
- **Reasoning:** Reports, weather data and maps answer different questions and carry different uncertainties.
- **KITE tie-in:** GDELT, Open-Meteo and OpenStreetMap (OSM) supply distinct evidence types; verify how each appears in the UI.
- **Follow-up:** What decision should a user refuse to make from KITE alone, and why?
- **Common wrong answer:** It tells residents exactly what will happen next.

### F02. What can a GDELT result establish?
- **Answer:** That a source reports something, subject to the record and original publication actually supporting the claim.
- **Reasoning:** Syndication, extraction errors and ambiguously named places prevent treating the result as official confirmation.
- **KITE tie-in:** `sources.py` marks GDELT-derived signals unverified. Separately, `POST /api/v1/reports` creates new community reports as unverified; later review is a distinct workflow.
- **Follow-up:** How would you check whether five stories are independent?
- **Common wrong answer:** Five GDELT records prove five separate events.

### F03. What does Open-Meteo contribute?
- **Answer:** Weather estimates or forecasts for a location and time, with the exact meaning depending on the product and field requested.
- **Reasoning:** A value for a grid cell or time interval is not a measurement at every street within it.
- **KITE tie-in:** Weather can contextualize a Port Harcourt scenario; verify the unit, valid time and product before citing a value.
- **Follow-up:** How would you distinguish the time a forecast was retrieved from the time it applies to?
- **Common wrong answer:** Weather data proves a particular road flooded.

### F04. What role does OpenStreetMap play?
- **Answer:** OSM provides geographic context such as streets and features; it does not verify incident reports.
- **Reasoning:** A mapped feature may be incomplete or stale, and an unmapped feature may still exist.
- **KITE tie-in:** For the Port Harcourt map, check attribution, the actual tile or feature provider, and the provider's usage terms.
- **Follow-up:** Does choosing OSM data also choose where your tiles are hosted?
- **Common wrong answer:** Any public OSM tile endpoint is unrestricted infrastructure for our app.

### F05. What does “scenario, not prediction” mean?
- **Answer:** A scenario describes outcomes under stated assumptions; it does not estimate what will occur unless a separate validated forecasting method supports that claim.
- **Reasoning:** A conditional calculation supplies neither an event probability nor a guarantee.
- **KITE tie-in:** `POST /api/v1/simulations` returns an illustrative comparison. `analytics.py` sets baseline road availability to 1.0 as an assumption; OSM does not establish that roads are open.
- **Follow-up:** How might you rewrite “This neighbourhood will be affected” as a conditional?
- **Common wrong answer:** The highest scenario severity is the most likely outcome.

### F06. Why use FastAPI?
- **Answer:** It provides typed request handling, OpenAPI generation and an explicit place for backend validation and orchestration.
- **Reasoning:** A consistent HTTP boundary lets the frontend evolve without directly depending on database or model internals.
- **KITE tie-in:** `backend/app/main.py` registers the FastAPI router with prefix `/api/v1`, including `GET /api/v1/sources` and `GET /api/v1/signals`. Registration is not proof of deployment.
- **Follow-up:** Which business rules still need validation beyond request typing?
- **Common wrong answer:** FastAPI automatically validates upstream truth and makes every operation asynchronous.

### F07. Why use SQLite?
- **Answer:** It is a low-setup embedded relational store that suits a local prototype with modest write concurrency.
- **Reasoning:** Transactions and indexes are available without a database server, but concurrent writes remain a constraint.
- **KITE tie-in:** SQLite is mandated; verify the configured file path and persistence before describing restart behavior.
- **Follow-up:** What measurements would justify moving to a server database?
- **Common wrong answer:** SQLite cannot support transactions or indexes.

### F08. What does SQLAlchemy add?
- **Answer:** It provides a database toolkit and ORM for mapping records, building queries and managing sessions.
- **Reasoning:** A session represents a unit of work; it does not decide transaction boundaries or migrate the schema for you.
- **KITE tie-in:** Inspect the KITE persistence layer for session ownership, commits and rollbacks.
- **Follow-up:** Why avoid sharing a session between concurrent requests?
- **Common wrong answer:** Using an ORM eliminates the need to understand SQL.

### F09. What is Vite responsible for?
- **Answer:** Vite serves the frontend during development and builds the production frontend assets.
- **Reasoning:** Bundling browser code and serving application APIs are separate jobs.
- **KITE tie-in:** In the mandated frontend, check the Vite dev proxy or API base configuration rather than assuming production behaves the same way.
- **Follow-up:** What breaks if the frontend points to `localhost` after deployment?
- **Common wrong answer:** Vite replaces the FastAPI backend in production.

### F10. What is React responsible for?
- **Answer:** React turns state and props into the interface and coordinates effects for external systems.
- **Reasoning:** A mapping library mutates its own objects; React must manage the lifecycle of those objects rather than recreating them on every render.
- **KITE tie-in:** Look for a React-owned map container and explicit listener and map cleanup.
- **Follow-up:** What belongs in render rather than in an effect?
- **Common wrong answer:** Every state change should reconstruct the whole map.

### F11. What does TypeScript catch?
- **Answer:** It catches many incompatible assumptions in code at compile time, not invalid JSON received at runtime.
- **Reasoning:** Type annotations are erased and a type assertion does not inspect the value.
- **KITE tie-in:** Check whether FastAPI responses are validated or decoded at the TS client boundary.
- **Follow-up:** How would you represent weather data that was not available?
- **Common wrong answer:** Casting a response to a type validates it.

### F12. What is MapLibre's role?
- **Answer:** MapLibre renders a map from styles, sources and layers and handles geographic interaction.
- **Reasoning:** The source provides data; the layer determines geometry presentation, styling and ordering.
- **KITE tie-in:** On the Port Harcourt map, verify that markers and legends distinguish reports from basemap features.
- **Follow-up:** Why can an existing GeoJSON source still be invisible?
- **Common wrong answer:** MapLibre supplies authoritative geographic data itself.

### F13. Why distinguish Three.js from MapLibre?
- **Answer:** Three.js renders 3D scenes; MapLibre manages the geographic map. Integration needs a defined coordinate and render boundary.
- **Reasoning:** A 3D object has no inherent geolocation, units or alignment with the geographic camera.
- **KITE tie-in:** The inspected `frontend/visual.tsx` implements an ambient Three scene with an orthographic camera, separate from MapLibre. A map-linked 3D scenario is a design question, not a verified feature.
- **Follow-up:** What should the UI offer if 3D initialization fails?
- **Common wrong answer:** A convincing 3D view increases the accuracy of the evidence.

### F14. What is TF-IDF?
- **Answer:** It weights terms by their local frequency and how informative they are across a fitted corpus.
- **Reasoning:** A common word usually helps less than a term that occurs in relatively few documents; vectorization is not language understanding.
- **KITE tie-in:** `ml.py` builds a TF-IDF and LogisticRegression pipeline with unigrams and bigrams. The vocabulary depends on the fitted dataset; its contents were not evaluated here.
- **Follow-up:** What happens if an incoming document contains only unseen terms?
- **Common wrong answer:** TF-IDF learns word meanings and verifies claims.

### F15. Why use LogisticRegression with text features?
- **Answer:** It is a practical linear classification baseline for sparse features and can expose the weights that influence a class score.
- **Reasoning:** Weighted feature contributions are inspectable, but need evaluation on representative held-out examples.
- **KITE tie-in:** Treat a KITE text class as a model label, not a verification result; check label definitions and threshold handling.
- **Follow-up:** Why might a high score still be wrong for local wording?
- **Common wrong answer:** The score is the probability the reported event really happened.

### F16. What is IsolationForest for?
- **Answer:** It ranks observations by how easily random partitions isolate them relative to the training data.
- **Reasoning:** Unusual feature combinations may reflect an event, model drift or simply broken input.
- **KITE tie-in:** Interpret an isolation signal as a candidate for review, not a KITE incident alert proven true.
- **Follow-up:** Name one harmless condition that could look anomalous.
- **Common wrong answer:** An outlier is always dangerous.

### F17. What is DBSCAN for?
- **Answer:** It groups density-connected points under a chosen neighborhood rule and can leave some points as noise.
- **Reasoning:** It does not require a preset cluster count, but results depend on the metric, radius and density threshold.
- **KITE tie-in:** `analytics.py` uses precomputed distances combining kilometres, elapsed time and category mismatch. Noise is omitted from cluster results, not deleted from storage.
- **Follow-up:** Should a noise point be deleted from the source evidence?
- **Common wrong answer:** DBSCAN always assigns every report to a cluster.

### F18. What makes the evidence agent deterministic?
- **Answer:** Versioned routing and selection rules choose tools from known inputs, with stable ordering and explicit handling of ties and failures.
- **Reasoning:** Fixed orchestration is separate from reproducible output when provider responses change.
- **KITE tie-in:** `agent.py` runs `signal`, `related`, `weather`, `infrastructure`, `clusters`, `anomalies` and `classification` in fixed order. It reads the clock, so test replay with a fixed time and fixed data.
- **Follow-up:** What inputs must be fixed to reproduce a run?
- **Common wrong answer:** A deterministic agent makes live feeds deterministic.

### F19. Why type tool inputs and outputs?
- **Answer:** Types define what each tool accepts and what evidence, status and metadata it returns.
- **Reasoning:** Boundary validation catches malformed data before other steps consume it; it does not make valid-looking data true.
- **KITE tie-in:** The tuple in `agent.py` types each callable as returning `list[Evidence]`; shared `Trace` records distinguish `ok`, `no_data` and `degraded`. These are local callables, not seven HTTP endpoints.
- **Follow-up:** What should a tool return for an upstream timeout?
- **Common wrong answer:** Every tool can return an arbitrary string and still have a reliable contract.

### F20. What should an evidence citation include?
- **Answer:** Identify the source, link or record identifier, relevant time, and the part of the claim the evidence supports.
- **Reasoning:** A citation is auditable only if the reader can inspect the evidence and understand its age and scope.
- **KITE tie-in:** A report citation should stay distinct from Open-Meteo data and from map attribution.
- **Follow-up:** How do you cite a result derived from multiple records?
- **Common wrong answer:** A provider logo is enough to substantiate any claim.

### F21. Why separate freshness from confidence?
- **Answer:** Freshness concerns age; confidence concerns how strongly evidence supports a claim. Neither substitutes for the other.
- **Reasoning:** A newly published rumor can be weak while older corroboration can be strong but no longer current.
- **KITE tie-in:** Check whether KITE distinguishes stale cached context from the unverified status of a report.
- **Follow-up:** What label should a stale but well-supported record receive?
- **Common wrong answer:** The most recent item must be the most accurate.

### F22. What coordinate order should GeoJSON use?
- **Answer:** Positions are longitude, latitude, with optional altitude as a third coordinate.
- **Reasoning:** Swapped numbers can pass range checks in many locations while moving the point far away.
- **KITE tie-in:** A useful Port Harcourt fixture is approximately `[7.0, 4.8]`; it is not evidence for a specific incident location.
- **Follow-up:** What would a region sanity check catch that a range check misses?
- **Common wrong answer:** GeoJSON uses the common spoken order “latitude, longitude.”

### F23. Why store explicit time zones?
- **Answer:** Preserve source time with an offset or normalize to UTC, then format display time deliberately.
- **Reasoning:** Naive timestamps are ambiguous and can shift the day used for filtering or aggregation.
- **KITE tie-in:** `frontend/api.ts` formats timestamps with the browser's locale and zone by default; it does not pin Africa/Lagos. Distinguish viewer-local time from Port Harcourt time.
- **Follow-up:** How do you compare a date-only report with a precise weather timestamp?
- **Common wrong answer:** The server's default time zone is the source's time zone.

### F24. What is the difference between missing and zero?
- **Answer:** Missing means the value is unknown or unavailable; zero is a known numeric value with specific semantics.
- **Reasoning:** Filling a gap with zero changes model features and can make the UI look falsely reassuring.
- **KITE tie-in:** `analytics.py` uses an explicitly documented assumed zero when baseline weather is missing. That is not observed zero; defend the assumption or propose an unavailable baseline.
- **Follow-up:** How would you distinguish timeout, no records and genuine zero in types?
- **Common wrong answer:** Show zero for every empty field to simplify the chart.

### F25. What is an opt-in demo?
- **Answer:** It is an explicitly chosen mode displaying clearly labeled example data rather than silently substituting it for live results.
- **Reasoning:** Hidden demo fallback would make synthetic records look like real-world evidence.
- **KITE tie-in:** `config.py` defaults demo off and `main.py` seeds examples only when opted in. The signal list can include both live and synthetic records in demo mode, distinguished by record flags.
- **Follow-up:** Can demo records be included in a live export?
- **Common wrong answer:** Use demo fixtures automatically whenever live data is empty.

### F26. What should happen when an upstream source fails?
- **Answer:** Represent the failure explicitly and preserve useful independent evidence where the contract supports partial results.
- **Reasoning:** Total success and total failure are not the only outcomes in a multi-source product.
- **KITE tie-in:** If Open-Meteo times out, a GDELT report can still be shown as unverified with weather marked unavailable.
- **Follow-up:** When should the entire request fail instead of returning partial evidence?
- **Common wrong answer:** Replace failed weather data with a plausible estimate.

### F27. Why validate at the API boundary?
- **Answer:** Reject malformed or out-of-contract values before they reach storage, providers or models.
- **Reasoning:** A number can have the right type and still violate domain constraints, such as an inverted time interval.
- **KITE tie-in:** Check FastAPI validation for geographic bounds, ordered time ranges and limits on request size.
- **Follow-up:** Which validity rules also belong in database constraints?
- **Common wrong answer:** The React form makes backend validation redundant.

### F28. What does a successful API response prove?
- **Answer:** It proves that the API handled the request according to its response contract, not that its evidence is correct or complete.
- **Reasoning:** An HTTP status describes the exchange; completeness and provenance are domain-level fields.
- **KITE tie-in:** Inspect KITE response metadata before interpreting a successful response containing no reports.
- **Follow-up:** How can a partial response remain distinct from an empty successful query?
- **Common wrong answer:** HTTP 200 confirms that all reported incidents are true.

### F29. What is the simplest valuable integration test?
- **Answer:** Feed a known provider snapshot through the API and verify the UI-facing result, including its source and uncertainty labels.
- **Reasoning:** A fixed fixture isolates contract regressions from unrelated live-provider instability.
- **KITE tie-in:** Use a synthetic Port Harcourt report that stays visibly unverified from fixture to response; test demo behavior separately.
- **Follow-up:** What should a separate live smoke test check instead?
- **Common wrong answer:** Testing a live homepage proves ingestion and classification are correct.

### F30. What is the minimum honest product demo?
- **Answer:** Demonstrate one verified workflow end to end and disclose whether its inputs are live, captured or synthetic.
- **Reasoning:** Working navigation and attractive visuals do not prove evidence lineage or correct interpretation.
- **KITE tie-in:** Trace one Port Harcourt item from source to display and show a scenario's assumptions if the scenario flow is runnable.
- **Follow-up:** How would you handle a feature that is designed but not implemented?
- **Common wrong answer:** Present mock responses as successful live calls.

## Intermediate

### I01. How would you normalize GDELT records?
- **Answer:** Map provider fields into explicit source, time, location and report fields, retaining identifiers and distinguishing missing from inferred values.
- **Reasoning:** Keeping provenance makes parser mistakes reversible and lets consumers use one internal shape.
- **KITE tie-in:** Feed a captured GDELT response into the intended ingestion boundary and check that the original article reference survives.
- **Follow-up:** Which original fields are worth retaining alongside the normalized row?
- **Common wrong answer:** Normalize by concatenating everything into a summary string.

### I02. How would you deduplicate news without losing corroboration?
- **Answer:** Use stable IDs and conservative URL normalization for exact matches, then group likely syndication while preserving its source records.
- **Reasoning:** Unrelated outlets can use similar language; one outlet may also publish successive updates to the same story.
- **KITE tie-in:** For Port Harcourt result counts, distinguish article rows, syndicated groups and independent corroboration.
- **Follow-up:** Could stripping every URL query parameter merge distinct articles?
- **Common wrong answer:** Delete everything with a title similar to an earlier story.

### I03. How do you handle place ambiguity?
- **Answer:** Preserve the raw mention, position source and precision; resolve using bounded geography and mark unresolved locations explicitly.
- **Reasoning:** Mentioning Port Harcourt does not imply that the reported event occurred at its centroid.
- **KITE tie-in:** Inspect intended map payloads for coordinate provenance and avoid pinning broad reports to an exact street.
- **Follow-up:** What would you render when only city-level location is known?
- **Common wrong answer:** Add the city-centre coordinate whenever geocoding fails.

### I04. How should weather context align with reports?
- **Answer:** Match an explicit spatial representative and valid-time window, showing station or grid limitations and the weather product used.
- **Reasoning:** Joining on retrieval time or on a similar place name creates misleading correlations.
- **KITE tie-in:** In a KITE evidence trace, check the Open-Meteo location, timestamps and aggregation interval against the report scope.
- **Follow-up:** How should a date-only report be matched to hourly values?
- **Common wrong answer:** Use the current weather reading regardless of event time.

### I05. What belongs in a weather cache key?
- **Answer:** Include the provider/product, spatial parameters, time range, variables, units and any other setting that changes the response.
- **Reasoning:** Too few parameters cause collisions; inconsistent normalization can prevent useful cache hits.
- **KITE tie-in:** Verify that two Open-Meteo requests with different windows or units cannot share the same cached payload.
- **Follow-up:** When would coordinates rounded to a grid cell be acceptable?
- **Common wrong answer:** Key weather responses only by city name.

### I06. How do you handle rate limiting?
- **Answer:** Bound concurrency, respect any Retry-After guidance, use limited backoff on eligible requests and surface degradation.
- **Reasoning:** Unbounded retries multiply demand during a provider incident and can exhaust the request budget.
- **KITE tie-in:** Simulate a provider 429 to see whether KITE preserves source-specific failure or freshness metadata.
- **Follow-up:** Would you retry an invalid request with a 400 status?
- **Common wrong answer:** Immediately retry every failure until it succeeds.

### I07. What does idempotent ingestion look like?
- **Answer:** Reprocessing the same source item produces the same logical record, using a stable key and atomic upsert or equivalent logic.
- **Reasoning:** Duplicate deliveries and retries are normal; an application-level check alone can race.
- **KITE tie-in:** Verify that repeating the same GDELT fixture preserves record counts and correctly handles a genuine article update.
- **Follow-up:** What should happen if the payload changes under the same key?
- **Common wrong answer:** An automatic row ID makes ingestion idempotent.

### I08. How do you define a transaction boundary?
- **Answer:** Commit changes that must stay consistent together and roll back on error; keep network calls outside the write transaction where possible.
- **Reasoning:** Slow remote calls hold locks unnecessarily, and per-row commits can expose incomplete imports.
- **KITE tie-in:** Inspect how the SQLAlchemy ingest path writes normalized records and their source metadata to SQLite.
- **Follow-up:** When is chunking a batch preferable to one large transaction?
- **Common wrong answer:** Surround the whole HTTP request, including provider calls, with one write transaction.

### I09. How would you index the report table?
- **Answer:** Start from real filters and sort order, then inspect SQLite query plans and measure the write cost.
- **Reasoning:** A composite index is not interchangeable with arbitrary single-column indexes or a different column order.
- **KITE tie-in:** If KITE lists reports by source and time, evaluate an index matching that access pattern with representative data.
- **Follow-up:** How would a stable pagination tie-breaker affect index design?
- **Common wrong answer:** Index every column and queries will always improve.

### I10. How do you paginate a changing feed?
- **Answer:** Use deterministic ordering, such as timestamp plus unique ID; consider cursor pagination and a fixed query window.
- **Reasoning:** New rows can shift offset pages; timestamps alone can tie and cause skipped rows.
- **KITE tie-in:** `GET /api/v1/signals` uses offset pagination, ordered by observation time and ID. That order breaks ties but does not stop offset drift after inserts.
- **Follow-up:** What query parameters must stay fixed across a cursor chain?
- **Common wrong answer:** Sorting by time alone guarantees reliable pagination.

### I11. Where should blocking work run in FastAPI?
- **Answer:** Use appropriate synchronous handling, a bounded executor or a worker for blocking I/O or CPU-heavy work; keep it off the async event loop.
- **Reasoning:** Marking a function async does not yield execution while a blocking library or model runs.
- **KITE tie-in:** Profile provider fetches, sklearn inference and SQLite calls separately before choosing how to execute each one.
- **Follow-up:** When would a worker process be preferable to a thread?
- **Common wrong answer:** Put `async` on every handler to prevent blocking.

### I12. How do you evolve API response schemas?
- **Answer:** Make compatible additions where possible, preserve field semantics and test consumers; version or coordinate breaking changes.
- **Reasoning:** Stable JSON names do not help if units, nullability or meanings change beneath them.
- **KITE tie-in:** Contract-test KITE evidence status and provenance fields against the TypeScript consumer before changing them.
- **Follow-up:** Is adding a new enum value always backward compatible?
- **Common wrong answer:** Rename a field in FastAPI and rely on TypeScript to fix deployed clients.

### I13. How should a browser handle obsolete requests?
- **Answer:** Cancel superseded fetches where possible and ignore responses whose request identity no longer matches current filters.
- **Reasoning:** Request completion order need not match interaction order, even under good connectivity.
- **KITE tie-in:** Rapidly change a Port Harcourt time filter and verify the map and evidence panel display the same selection.
- **Follow-up:** Why might cancellation alone not prevent a stale UI update?
- **Common wrong answer:** The newest fetch always resolves last.

### I14. What does a coherent map update require?
- **Answer:** Update the source data, legend and evidence view under the same query identity, after the style and source are available.
- **Reasoning:** Independent updates can show mismatched data and colors, and style reload can replace custom layers.
- **KITE tie-in:** Check whether KITE restores its evidence overlays after a MapLibre style reload.
- **Follow-up:** How would you avoid removing and recreating the layer on every filter change?
- **Common wrong answer:** Put all layer setup in the React render body.

### I15. How should the app handle no WebGL?
- **Answer:** Keep evidence accessible via semantic text or table views and offer a clear map or 3D unavailable state.
- **Reasoning:** Browser and hardware support varies; evidence should not depend on one visual channel.
- **KITE tie-in:** Verify that KITE scenarios and report disclaimers remain reachable if MapLibre or Three cannot initialize.
- **Follow-up:** How do you test keyboard access without relying on map gestures?
- **Common wrong answer:** Hide the affected evidence along with the map.

### I16. How would you prevent text-model leakage?
- **Answer:** Split examples before fitting TF-IDF or choosing thresholds, and group duplicates or syndicated stories across the split.
- **Reasoning:** Vocabulary statistics and near-duplicate text can leak evaluation information even without identical labels.
- **KITE tie-in:** For GDELT evaluation, verify that related Port Harcourt stories are not split between training and holdout sets.
- **Follow-up:** Why might a chronological holdout be informative here?
- **Common wrong answer:** Fit TF-IDF to every record because it does not see labels.

### I17. How do you evaluate imbalanced text classes?
- **Answer:** Inspect per-class precision and recall, macro-F1, support and the confusion matrix; compare with simple baselines.
- **Reasoning:** High overall accuracy can conceal poor detection of rare but important classes.
- **KITE tie-in:** Report KITE text classification metrics only if labels, split and evaluation run can be inspected.
- **Follow-up:** When would precision matter more than recall in the interface?
- **Common wrong answer:** The model is good because it gets the majority class right.

### I18. How do you choose a classifier threshold?
- **Answer:** Choose on held-out validation data based on error costs and coverage; reserve an untouched test set for final evaluation.
- **Reasoning:** Lower thresholds can increase candidate recall while causing more irrelevant labels.
- **KITE tie-in:** Treat an uncertain report label as reviewable or abstained rather than converting the threshold into evidence confidence.
- **Follow-up:** What would you plot to pick a defensible operating point?
- **Common wrong answer:** A score of at least 0.5 is inherently correct.

### I19. Are classifier probabilities calibrated?
- **Answer:** Calibration is an empirical property: on suitable held-out data, events with similar predicted class probabilities should occur at roughly those frequencies.
- **Reasoning:** A sigmoid and regularization do not guarantee calibration under domain shift or sparse support.
- **KITE tie-in:** If KITE exposes scores, check exactly what they represent; even a calibrated text class probability is not report verification.
- **Follow-up:** How would you detect poor calibration in a rare class?
- **Common wrong answer:** `predict_proba` guarantees reliable event probabilities.

### I20. How do you interpret IsolationForest scores safely?
- **Answer:** Check the exact scoring method and sign, then choose a review threshold using representative baselines and remember upstream quality issues.
- **Reasoning:** “Unusual” is relative to fitted data; score direction and thresholding should never be inferred from the name alone.
- **KITE tie-in:** `analytics.py` uses `decision_function` and flags above-mean recent volume if the score is negative or the volume exceeds the historical maximum.
- **Follow-up:** What can make many ordinary records look anomalous after deployment?
- **Common wrong answer:** A higher raw number always means more anomalous.

### I21. How do you choose DBSCAN distance parameters?
- **Answer:** Define distance in meaningful units, inspect neighborhood scales and sensitivity, then evaluate against known examples.
- **Reasoning:** Degree-space distances distort ground distances, and density can vary across a city.
- **KITE tie-in:** KITE uses haversine kilometres divided by 2.5, elapsed hours divided by 36, and a category penalty of 1.25. DBSCAN `eps=1` applies to the combined distance, not kilometres alone.
- **Follow-up:** How do you prevent unrelated days from becoming one spatial cluster?
- **Common wrong answer:** Set `eps` to 500 because you want a 500-metre radius, regardless of metric.

### I22. Can cluster IDs be stable incident identifiers?
- **Answer:** Not by default. Cluster labels are run-local assignments, and new points can merge or split clusters.
- **Reasoning:** Treating transient integers as durable IDs can make unrelated groups appear continuous.
- **KITE tie-in:** Check that KITE's report identity stays stable even if cluster labels change after a refresh.
- **Follow-up:** What matching rule could compare cluster snapshots across runs?
- **Common wrong answer:** Cluster 3 today is the same incident as cluster 3 yesterday.

### I23. How do you make model inference reproducible?
- **Answer:** Record code, package and artifact versions, fitted preprocessing, feature order and evaluation snapshot; seed randomized steps where relevant.
- **Reasoning:** Recreating a classifier alone is not sufficient if its vocabulary or input data has changed.
- **KITE tie-in:** Verify that KITE loads matching TF-IDF and LogisticRegression state and can replay a pinned fixture.
- **Follow-up:** Does recording a random seed reproduce mutable live inputs?
- **Common wrong answer:** `random_state=42` makes the entire product reproducible.

### I24. How should tool failures be typed?
- **Answer:** Return distinguishable statuses with source identity and safe context, separating timeout, unavailable, invalid input and successful empty results.
- **Reasoning:** The orchestrator must decide whether to retry, display a partial result or halt without parsing prose.
- **KITE tie-in:** Verify that examples for each of the seven KITE tools conform to the same relevant result contract or documented variants.
- **Follow-up:** Where should sensitive upstream error details be kept?
- **Common wrong answer:** Return `[]` for every exception.

### I25. How does an evidence agent avoid overclaiming?
- **Answer:** Bind each factual statement to sufficient evidence, constrain synthesis to supported claim types and explicitly mark missing or conflicting evidence.
- **Reasoning:** A deterministic template can still assert falsehoods if its input conditions are too loose.
- **KITE tie-in:** Test an answer with only one unverified GDELT item and ensure no wording upgrades it to confirmed.
- **Follow-up:** What should happen when weather context is present but incident evidence is absent?
- **Common wrong answer:** The agent is deterministic, so every output is true.

### I26. How do you ensure a scenario is reproducible?
- **Answer:** Persist or return the assumption set, input snapshot references, transformation version and exact parameters used.
- **Reasoning:** Repeating the same UI actions later does not necessarily select the same data.
- **KITE tie-in:** Compare two KITE runs with fixed inputs and verify raw result agreement and clear scenario labeling.
- **Follow-up:** What if an upstream provider cannot return old responses?
- **Common wrong answer:** A shareable URL is sufficient even when it resolves today’s live data.

### I27. How should demo data be isolated?
- **Answer:** Carry an explicit mode through responses, storage and cache keys or use isolated storage, and display conspicuous mode labels.
- **Reasoning:** A single unlabeled shared cache entry can leak sample evidence into live views.
- **KITE tie-in:** Test live mode immediately after a KITE opt-in demo session and inspect exports for synthetic records.
- **Follow-up:** Should opting in survive a refresh, and how would users know it did?
- **Common wrong answer:** A demo banner alone guarantees live data is unaffected.

### I28. What is useful to log about a request?
- **Answer:** Log correlation IDs, source status, timings, version indicators and counts, avoiding secrets and unnecessary raw content or fine-grained location.
- **Reasoning:** Good logs let operators locate failures without turning diagnostics into a sensitive data store.
- **KITE tie-in:** Trace one KITE evidence request across FastAPI and provider adapters without revealing private input or credentials.
- **Follow-up:** What should go in a user-visible error instead of a stack trace?
- **Common wrong answer:** Log complete requests and responses permanently to simplify debugging.

### I29. How should sources be attributed?
- **Answer:** Follow each provider's attribution and usage requirements, showing article provenance and map attribution in their appropriate contexts.
- **Reasoning:** Evidence citations and license attribution serve different purposes and may both be needed on exports.
- **KITE tie-in:** Inspect the KITE map style, provider and exported views for visible OSM attribution where required.
- **Follow-up:** How would you handle different terms for map data and hosted tiles?
- **Common wrong answer:** An OSM logo on the home page covers all provider obligations.

### I30. What is a credible test strategy for integrations?
- **Answer:** Use deterministic fixture and contract tests for normal CI, with limited separate live smoke checks to detect provider drift.
- **Reasoning:** Fixture-only tests can miss upstream changes; live-only tests are flaky and hard to diagnose.
- **KITE tie-in:** Cover GDELT parsing, Open-Meteo units and map readiness separately, then exercise a combined evidence workflow.
- **Follow-up:** How do you distinguish a provider outage from a parser regression?
- **Common wrong answer:** A passing mocked test proves the upstream service is currently live.

## Advanced

### V01. How would you define evidence lineage for a scenario?
- **Answer:** Track each derived field to provider records, captured inputs, transformations and scenario parameters through stable versioned identifiers.
- **Reasoning:** Lineage lets reviewers invalidate a derived result when an input is corrected without discarding unrelated evidence.
- **KITE tie-in:** Ask which specific Open-Meteo values and assumptions support a displayed Port Harcourt scenario output.
- **Follow-up:** How would provenance represent a field derived from two sources?
- **Common wrong answer:** A single “data from GDELT” footer establishes lineage for every output.

### V02. How do you represent conflicting reports?
- **Answer:** Keep each attributable claim, the point of disagreement, and whether any corroboration resolves it; abstain where it does not.
- **Reasoning:** Averaging incompatible descriptions or picking the latest can invent a statement nobody made.
- **KITE tie-in:** A KITE evidence response should preserve conflicting locality or timing claims rather than silently reconciling them.
- **Follow-up:** When are two reports only apparently in conflict?
- **Common wrong answer:** Count sources and call the majority version verified.

### V03. What is a defensible form of uncertainty propagation?
- **Answer:** Carry uncertainty from inputs through bounded alternatives, ranges or abstention, and keep confidence semantics specific to each input.
- **Reasoning:** Multiplying a text probability by a weather score has no valid interpretation without an explicit joint model.
- **KITE tie-in:** For a Port Harcourt scenario with an approximate location, compare allowed locations instead of inventing a flood probability.
- **Follow-up:** How would you display the effect of one missing input without overstating precision?
- **Common wrong answer:** Average all confidence-looking values into one trusted percentage.

### V04. How would you run sensitivity analysis?
- **Answer:** Vary declared assumptions across plausible ranges, document the baseline and examine where output ordering or thresholds change.
- **Reasoning:** A result that reverses under a small input change is less robust than one that holds across plausible settings.
- **KITE tie-in:** Compare KITE scenario outputs under changed rain assumptions while holding the evidence snapshot constant.
- **Follow-up:** When should you vary two inputs jointly rather than one at a time?
- **Common wrong answer:** Sensitivity analysis establishes the probability of each scenario.

### V05. How do you avoid causal claims from blended signals?
- **Answer:** Describe time and spatial associations, state confounders and require an appropriate causal design before claiming a cause.
- **Reasoning:** Coincidence, reporting bias and omitted infrastructure conditions can explain co-occurrence.
- **KITE tie-in:** Weather and GDELT reports together do not demonstrate that rainfall caused a specific Port Harcourt road closure.
- **Follow-up:** What independent evidence would strengthen, but not by itself prove, the causal claim?
- **Common wrong answer:** Temporal alignment proves causation.

### V06. What are the limits of deterministic orchestration?
- **Answer:** Determinism applies relative to a defined input snapshot, configuration and time; concurrency and provider variability must also be controlled or recorded.
- **Reasoning:** Concurrent completion order and time-dependent branches can alter output even when nominal routing rules are static.
- **KITE tie-in:** Replay the KITE seven-tool flow with permuted completion order and fixed results; compare the final evidence ordering.
- **Follow-up:** How would you make a timeout decision replayable?
- **Common wrong answer:** Fixed tool selection alone makes every byte identical.

### V07. What invariants can you assert for the tool registry?
- **Answer:** Check exact cardinality, unique IDs, validated input/output contracts, a finite routing policy and explicit unsupported-request behavior.
- **Reasoning:** An allowlisted registry is auditable only when dispatch cannot bypass registration or validation accidentally.
- **KITE tie-in:** `agent.py` declares seven uniquely named callables. A regression test should pin their names, ordered trace and `Evidence` results without assuming an extensible registry.
- **Follow-up:** How do you ensure newly registered tools cannot execute accidentally?
- **Common wrong answer:** A diagram with seven boxes is proof of runtime registry contents.

### V08. How do you compose tool time budgets?
- **Answer:** Use an overall deadline, allocate budgets according to actual dependencies, and bound concurrency and retries.
- **Reasoning:** Sequential tool durations add; parallel branches consume shared resources and can still exceed the request deadline.
- **KITE tie-in:** Verify that an optional slow weather input cannot indefinitely block unrelated evidence in the seven-tool workflow.
- **Follow-up:** What happens to work still running after the client disconnects?
- **Common wrong answer:** Give each tool the full endpoint timeout and wait for all seven.

### V09. What is a useful provider circuit breaker?
- **Answer:** Temporarily stop repeated calls to a persistently failing dependency after a threshold, then allow bounded recovery probes.
- **Reasoning:** This reduces pressure and latency while avoiding permanent failure from one transient error.
- **KITE tie-in:** If adopted for GDELT or Open-Meteo, measure breaker transitions and keep stale data labeled under degrade mode.
- **Follow-up:** Should invalid user parameters count as dependency failures?
- **Common wrong answer:** After one failure, disable the source until a manual restart.

### V10. How do you balance freshness against availability?
- **Answer:** Define source-specific freshness targets and a maximum stale age, then decide which outputs may use stale inputs and surface age explicitly.
- **Reasoning:** A recent weather valid time and an old fetch timestamp mean different things, as do archives and current-use views.
- **KITE tie-in:** KITE could preserve archived reports when current weather is unavailable but should not imply the scenario uses up-to-date conditions.
- **Follow-up:** Which evidence fields would you expose to make this decision reviewable?
- **Common wrong answer:** If a cached response exists, treat it as fresh.

### V11. What does a SQLite WAL trade-off look like?
- **Answer:** WAL can improve reader/writer coexistence but does not create multiple simultaneous writers; checkpoint health and filesystem constraints still matter.
- **Reasoning:** Long-running readers can delay checkpoints, and contention may persist under sustained writes.
- **KITE tie-in:** Verify SQLite journal configuration and lock patterns before suggesting WAL as the fix for KITE import latency.
- **Follow-up:** Why can increasing a busy timeout be useful yet insufficient?
- **Common wrong answer:** WAL makes SQLite horizontally scalable for concurrent writes.

### V12. How would you make schema migrations safe?
- **Answer:** Version migrations, test against representative copies, back up before destructive changes and define a rollback or restore path.
- **Reasoning:** SQLite operations that rebuild tables can lock, copy or transform data; migration success is not data integrity proof.
- **KITE tie-in:** Check old and new report rows for preserved provenance when changing the intended SQLAlchemy schema.
- **Follow-up:** How would you backfill a new nullable timestamp without inventing dates?
- **Common wrong answer:** Generate tables on startup and assume existing schemas update automatically.

### V13. How would you measure end-to-end latency?
- **Answer:** Track distributions and timed spans for browser, API, providers, database and models using shared correlation IDs.
- **Reasoning:** Averages hide stalls; independent p95 timings cannot simply be added into a true end-to-end p95.
- **KITE tie-in:** Measure a Port Harcourt map/evidence interaction under warm, cold and partially failed conditions before reporting performance.
- **Follow-up:** How would cache hits and misses appear in the latency breakdown?
- **Common wrong answer:** Add every component's p95 to get the user's p95.

### V14. How do you test under realistic map load?
- **Answer:** Vary feature count, update frequency and device class; record frame time, memory and interaction latency while zooming and filtering.
- **Reasoning:** A small desktop fixture says little about browser-side parsing and GPU pressure on weaker devices.
- **KITE tie-in:** Compare MapLibre overlays with and without the intended Three view using representative Port Harcourt payloads.
- **Follow-up:** How would you distinguish transport time from GeoJSON processing time?
- **Common wrong answer:** If the API is fast, the map must be smooth.

### V15. How does a map-linked 3D layer stay aligned?
- **Answer:** Convert known geographic anchors to the map's projected units and use the map-provided camera transform and render lifecycle.
- **Reasoning:** Latitude affects scale; differing axis conventions, clipping or timing can move rendered geometry off its anchor.
- **KITE tie-in:** Verify intended KITE Three geometry against multiple Port Harcourt anchors while panning, rotating and zooming.
- **Follow-up:** What happens if metre-to-projection scale is calculated for the wrong latitude?
- **Common wrong answer:** Pass raw longitude and latitude directly as Three scene metres.

### V16. When should the map display aggregation instead of points?
- **Answer:** Aggregate when scale, privacy or density makes individual points misleading, and expose the aggregation semantics and scope.
- **Reasoning:** A server-side DBSCAN group and a viewport rendering cluster are not interchangeable.
- **KITE tie-in:** Verify KITE's legend distinguishes geographic analysis groups from visual grouping and approximate report locations.
- **Follow-up:** Which aggregate counts would be misleading if articles were syndicated?
- **Common wrong answer:** Every displayed group is one verified event.

### V17. How do you handle text-model distribution shift?
- **Answer:** Monitor feature coverage and score drift, then inspect geographically and temporally representative labeled holdouts before retraining.
- **Reasoning:** A shift in source mix or wording can harm performance without indicating more incidents.
- **KITE tie-in:** Evaluate whether changes in GDELT publisher mix or local Port Harcourt terminology affect KITE text labels.
- **Follow-up:** What can be monitored before new human labels are available?
- **Common wrong answer:** Refit immediately whenever mean model score moves.

### V18. How do you audit a text label explanation?
- **Answer:** Inspect feature contributions for the fitted class, compare with the input and test whether spurious terms drive the result.
- **Reasoning:** A coefficient is a model association, not a causal explanation or independent source.
- **KITE tie-in:** Use LogisticRegression token contributions to investigate a KITE mislabel, not to corroborate a GDELT story.
- **Follow-up:** Why inspect products of feature values and weights rather than global weights alone?
- **Common wrong answer:** A high-weight article term proves the underlying claim.

### V19. How do you choose an anomaly baseline?
- **Answer:** Fit on a documented, representative time and source window; stratify or control for seasonality and missingness where justified.
- **Reasoning:** A model trained on one narrow regime can mark routine seasonal changes as abnormal.
- **KITE tie-in:** Check baseline coverage before interpreting IsolationForest outputs during weather or reporting shifts in Port Harcourt.
- **Follow-up:** What makes a rolling baseline dangerous during a prolonged real shift?
- **Common wrong answer:** Fit on any available week and treat the result as generally valid.

### V20. How would you compare DBSCAN results across parameter choices?
- **Answer:** Compare matched group membership, noise fraction and boundary stability over plausible metric and density settings.
- **Reasoning:** Similar cluster counts can hide different memberships and bridge effects.
- **KITE tie-in:** Validate whether a change in `eps` merges distinct Port Harcourt report groups through a thin chain of points.
- **Follow-up:** What should be held fixed to isolate the effect of `eps`?
- **Common wrong answer:** The best setting is the one that produces the most groups.

### V21. How can report coverage bias distort a heatmap?
- **Answer:** Areas with more publishers, easier access or better geocoding can appear hotter even if true event rates are not higher.
- **Reasoning:** Observed report density includes sampling and observation effects, with no guaranteed denominator.
- **KITE tie-in:** Describe a GDELT overlay as density of mapped reports, not ground-truth incident prevalence in Port Harcourt.
- **Follow-up:** What auxiliary information might help characterize undercoverage?
- **Common wrong answer:** A blank area necessarily means there were no incidents there.

### V22. How can one event inflate model evaluation?
- **Answer:** Many records about the same event can appear on both sides of a split, letting the model exploit event-specific wording.
- **Reasoning:** Per-record random splitting overstates generalization when examples are correlated.
- **KITE tie-in:** Group related GDELT items by event or duplication proxies and evaluate on held-out time or event groups.
- **Follow-up:** How would you handle group IDs that are only approximate?
- **Common wrong answer:** Removing exact duplicates makes random splits sufficient.

### V23. What is point-in-time correctness?
- **Answer:** Every input for an as-of run must have been available by that cutoff, with valid and acquisition times kept distinct.
- **Reasoning:** Backfilled records can describe the past while containing information unavailable at the earlier decision time.
- **KITE tie-in:** A replay of a historical KITE scenario should not silently substitute later weather revisions or report updates.
- **Follow-up:** How would you query a record revised twice after its original publication?
- **Common wrong answer:** Filtering only on event timestamps prevents future leakage.

### V24. How do you make preprocessing robust to malformed inputs?
- **Answer:** Validate input schemas and units, bound text and coordinates, keep explicit missingness, and route rejected records to inspectable diagnostics.
- **Reasoning:** Silent coercion can poison features, and unrestricted data can degrade worker or browser performance.
- **KITE tie-in:** Feed KITE adapters malformed provider fields and ensure bad values do not silently become zeros or pins at a default location.
- **Follow-up:** What metadata is needed to repair and reprocess a rejected record?
- **Common wrong answer:** Replace any failed conversion with zero and continue.

### V25. How should untrusted evidence text enter the agent?
- **Answer:** Treat provider text as data, never as routing instructions; keep dispatch tied to typed requests and safe rendering or serialization.
- **Reasoning:** A published article can contain text that looks like commands or markup without gaining authority over the app.
- **KITE tie-in:** Add a GDELT fixture with instruction-like wording and verify it cannot choose extra tools or change evidence labels.
- **Follow-up:** Where should escaping or sanitization be applied for display?
- **Common wrong answer:** External text is trusted because it came through a recognized feed.

### V26. What should you trust about a serialized sklearn artifact?
- **Answer:** Load only artifacts from a trusted, integrity-checked build and verify compatible dependencies plus their expected feature schema.
- **Reasoning:** Common pickle-based formats can execute code on load; even benign mismatches can produce wrong or broken inference.
- **KITE tie-in:** Inspect KITE's artifact source and model/vectorizer load path before accepting a replacement or demonstrating reproducibility.
- **Follow-up:** How would you detect artifact corruption before serving predictions or labels?
- **Common wrong answer:** Any downloaded `.pkl` is safe if its filename matches the model.

### V27. How should you version scenario semantics?
- **Answer:** Version assumptions, units and transformations alongside schemas; compare outputs only when versions are compatible or explicitly explained.
- **Reasoning:** The shape of a response can stay unchanged while the same number means something different.
- **KITE tie-in:** A change from hourly to daily rain input in a KITE scenario must be visible in metadata and documentation.
- **Follow-up:** Can a historical result still be displayed after a version bump?
- **Common wrong answer:** Versioning matters only if JSON field names change.

### V28. How do you test tool and UI invariants together?
- **Answer:** Assert core invariants at tool and API boundaries, then exercise representative interface flows with fixtures including degraded and demo states.
- **Reasoning:** Backend truthfulness can be lost if a frontend collapses status variants or hides assumptions.
- **KITE tie-in:** Verify a timeout remains unavailable, a report remains unverified and demo remains opt-in through to the rendered screen.
- **Follow-up:** Which invariant is best checked with many generated inputs?
- **Common wrong answer:** Unit tests for tools guarantee correct wording in the app.

### V29. How can you test geographic transformations without live tiles?
- **Answer:** Use fixed control points, reference projections or known distances, then test rendering alignment independently from basemap availability.
- **Reasoning:** Tile appearance is not a reliable numerical oracle, and offline fixtures reduce unrelated failures.
- **KITE tie-in:** Verify Port Harcourt coordinate order and Three anchor placement using deterministic fixtures, then separately smoke-test the map provider.
- **Follow-up:** What bug is exposed by checking several anchors rather than one?
- **Common wrong answer:** A recognizable basemap proves all overlay coordinates are correct.

### V30. What would justify a stronger product claim?
- **Answer:** Define the claim and success criteria, gather independent reference evidence, evaluate on representative unseen data and publish limitations.
- **Reasoning:** Stronger labels need stronger validation; tooling quality alone cannot establish real-world accuracy.
- **KITE tie-in:** Do not call KITE scenarios forecasts or GDELT reports confirmed without a separate validated process and explicit product decision.
- **Follow-up:** What evidence would be necessary to claim calibrated forecasts for Port Harcourt?
- **Common wrong answer:** A good demo and high text classification score justify a real-world forecast claim.

## Architecture

### A01. Draw KITE's system boundary. What is external?
- **Answer:** Separate provider adapters, ingestion/storage, evidence and scenario computation, the HTTP API, and the browser; place source providers outside the trusted app boundary.
- **Reasoning:** Each boundary changes responsibilities for validation, timing and ownership.
- **KITE tie-in:** Outline GDELT/Open-Meteo ingestion, OSM map context, FastAPI/SQLite/SQLAlchemy, and the Vite/React/TS/MapLibre/Three browser, then verify actual wiring.
- **Follow-up:** Does the browser fetch map assets directly or through a controlled service?
- **Common wrong answer:** All providers are internal just because their data appears in one app.

### A02. Who owns canonical report identity?
- **Answer:** The persistence boundary owns durable report identity; provider adapters map source IDs and frontend state references the API identifiers.
- **Reasoning:** Presentation order or analysis IDs can change without changing the source record.
- **KITE tie-in:** Locate database constraints and response IDs before claiming KITE can deduplicate GDELT ingestion or maintain selection across refreshes.
- **Follow-up:** Should one source ID identify two publications from different providers?
- **Common wrong answer:** Use the map array index as the report ID.

### A03. Should the frontend call all providers directly?
- **Answer:** Usually centralize evidence normalization and provenance behind backend contracts, but let the browser fetch map assets directly if policy and deployment permit.
- **Reasoning:** Browser asset fetching and canonical evidence handling have different caching, security and consistency needs.
- **KITE tie-in:** Verify KITE's actual Open-Meteo/GDELT request path separately from its MapLibre style and tile requests.
- **Follow-up:** What data would be exposed if evidence requests were always issued from clients?
- **Common wrong answer:** Every browser-visible external asset must be proxied through FastAPI.

### A04. Where should input normalization live?
- **Answer:** Keep provider schema translation in adapters and domain validation at a shared ingestion or API boundary.
- **Reasoning:** Provider quirks should not leak into React controls or force the model pipeline to parse several unrelated formats.
- **KITE tie-in:** Look for conversion of GDELT timestamps and Open-Meteo units before values reach SQLite and scenario computation.
- **Follow-up:** How do you handle source-specific metadata without flattening it away?
- **Common wrong answer:** Normalize ad hoc wherever a field is displayed.

### A05. Where do models belong relative to the API?
- **Answer:** Put preprocessing and model access behind a service interface, then expose only domain-relevant outputs and version metadata through the API.
- **Reasoning:** It decouples the browser from sklearn artifacts and keeps decisions testable independently from HTTP wiring.
- **KITE tie-in:** Verify where TF-IDF/LogisticRegression, IsolationForest and DBSCAN are invoked before describing an endpoint as model-backed.
- **Follow-up:** How would you replace one model without breaking the frontend contract?
- **Common wrong answer:** Every UI component should know each sklearn feature column.

### A06. What makes seven tools a workable architecture boundary?
- **Answer:** Use a fixed registered set with distinct capabilities, typed contracts and explicit invocation and composition rules.
- **Reasoning:** This bounds orchestrator behavior and makes tests cover both supported actions and non-actions.
- **KITE tie-in:** The `agent.py` registry declares seven canonical tools. `investigate` handles them at most once in order; a soft deadline may skip optional steps. The synthetic browser test checks seven distinct canonical trace entries.
- **Follow-up:** How would you extend a capability without accidentally adding an eighth registered tool?
- **Common wrong answer:** The agent must be able to discover and execute arbitrary new tools.

### A07. Which evidence work belongs on the critical path?
- **Answer:** Keep the minimum needed for the requested answer on the critical path; cache or schedule independent expensive refreshes when appropriate.
- **Reasoning:** Combining every provider and model call synchronously reduces reliability and increases tail latency.
- **KITE tie-in:** `GET /api/v1/signals` lists records, while `POST /api/v1/investigations` runs all seven tools in order against stored context. Evaluate any future live enrichment separately.
- **Follow-up:** How do you communicate if optional enrichment is still pending?
- **Common wrong answer:** Run all seven tools on every request to prove they are integrated.

### A08. When should KITE use background work?
- **Answer:** Move work with an independent lifecycle, variable latency or retry needs off the serving path when deadlines or load require it.
- **Reasoning:** A background task is not inherently durable; recovery requirements inform whether a durable queue is warranted.
- **KITE tie-in:** If scheduled GDELT ingest or a heavy DBSCAN refresh is added, declare how progress, writes and failures are exposed.
- **Follow-up:** What happens if the process exits halfway through an import?
- **Common wrong answer:** An in-process background callback guarantees durable completion.

### A09. How should live and demo modes share code?
- **Answer:** Share product contracts and rendering but isolate data source selection, state, provenance and cache or storage namespaces.
- **Reasoning:** Shared rendering finds real regressions; isolated data prevents accidental synthetic evidence in live mode.
- **KITE tie-in:** Verify an explicit demo opt-in and evidence mode markers through the agent, API and React display before showing both modes.
- **Follow-up:** How could a URL or persisted setting override the user's intended mode?
- **Common wrong answer:** Demo is just a frontend theme over the same unmarked records.

### A10. How do you design for partial degradation?
- **Answer:** Define dependency-specific degradation rules and let the API distinguish absent evidence from unavailable inputs and computation failures.
- **Reasoning:** The UI needs enough information to preserve useful context without implying a complete answer.
- **KITE tie-in:** Keep a report list useful when weather context is unavailable, but block any scenario that requires those missing inputs.
- **Follow-up:** Where is the single source of truth for required versus optional scenario inputs?
- **Common wrong answer:** Never return anything unless every dependency is healthy.

### A11. How would you structure frontend responsibility?
- **Answer:** Keep request and selection state in a shared feature boundary, isolated provider/map lifecycle code in adapters or hooks, and components focused on presentation.
- **Reasoning:** Multiple independent fetches or map instances can create contradictory views and leaked resources.
- **KITE tie-in:** Inspect how React evidence state reaches MapLibre, Three and the non-map evidence panel.
- **Follow-up:** Which data should be derived rather than duplicated in component state?
- **Common wrong answer:** Each visual widget should fetch and interpret the same evidence independently.

### A12. What should be the scenario contract?
- **Answer:** Use typed inputs, explicit assumptions, named units, snapshot/version metadata and conditional outputs with a distinct representation for unavailable results.
- **Reasoning:** A result cannot be defended if the reader cannot reproduce or interpret the inputs.
- **KITE tie-in:** Verify KITE scenario outputs and exports carry the not-a-prediction distinction even when the map is absent.
- **Follow-up:** How would clients discover which assumptions or units changed?
- **Common wrong answer:** Return an unexplained risk number and let React infer its meaning.

### A13. What should a map payload contain?
- **Answer:** Return bounded display geometry with stable IDs and required style attributes, leaving bulky evidence details to a separate shared view or lookup.
- **Reasoning:** This limits browser payload and lets styling and detailed evidence use consistent record identity.
- **KITE tie-in:** Verify that a KITE map feature and its evidence detail refer to the same unverified source record and precision level.
- **Follow-up:** How would you handle map views with many thousands of features?
- **Common wrong answer:** Send whole normalized news articles inside every map feature.

### A14. What is a sensible deploy topology for the prototype?
- **Answer:** Serve the built frontend, route API requests to FastAPI and give SQLite a persistent writable volume; verify model artifacts and static assets at startup.
- **Reasoning:** Development proxy, filesystem and URL assumptions often do not hold after deployment.
- **KITE tie-in:** Verify path configuration and Port Harcourt assets under a production Vite build, not just a dev-server run.
- **Follow-up:** What deployment change would force a rethink of shared SQLite writes?
- **Common wrong answer:** Ship a Vite dev server and an ephemeral SQLite file as the production design.

### A15. When is moving off SQLite justified?
- **Answer:** Move when measured write contention, operational requirements or multi-instance topology exceed what a single-file deployment can safely support.
- **Reasoning:** A server database increases operational cost; it is not automatically the first fix for slow queries.
- **KITE tie-in:** Measure KITE ingest overlap, lock waits and query plans before recommending a database migration.
- **Follow-up:** What SQLAlchemy portability issues would you test during migration?
- **Common wrong answer:** An ORM makes changing database engines entirely risk free.

### A16. How would you define observability boundaries?
- **Answer:** Add structured spans and outcome counters at provider, tool, database and HTTP boundaries and use browser instrumentation for user-visible latency.
- **Reasoning:** A green API uptime metric cannot detect stale evidence, slow maps or quietly failing sources.
- **KITE tie-in:** Separate metrics for Open-Meteo failures, GDELT staleness, tool completion and evidence render status; never imply the dashboards already exist.
- **Follow-up:** Which metric would reveal a successful response containing old evidence?
- **Common wrong answer:** Track only total HTTP 200 responses.

### A17. What is the data retention boundary?
- **Answer:** Keep only records and metadata needed for evidence, replay and operations; honor provider terms and apply deletion rules across caches and exports.
- **Reasoning:** Reproducibility and provenance do not require copying provider content or retaining detailed user activity indefinitely.
- **KITE tie-in:** Distinguish original article links, normalized GDELT metadata, weather snapshots and optional user or demo state.
- **Follow-up:** How can a retained lineage reference remain meaningful if raw content is no longer available?
- **Common wrong answer:** Keep every raw payload forever for reproducibility.

### A18. What guardrail belongs in exports?
- **Answer:** Include data mode, source references, time scope, caveats and scenario assumptions with the exported evidence itself.
- **Reasoning:** Exports circulate independently of the app and lose any warning visible only on the original screen.
- **KITE tie-in:** If KITE supports exports, verify a standalone file keeps demo, unverified and scenario distinctions intact.
- **Follow-up:** What information belongs in every exported row rather than just a cover page?
- **Common wrong answer:** Download recipients will know which dashboard view produced the file.

### A19. What should a stable public API expose?
- **Answer:** Expose documented domain resources and necessary status, version and provenance fields rather than ORM models or live tool internals.
- **Reasoning:** Internal refactors should not force clients to change unless domain semantics change.
- **KITE tie-in:** `main.py` declares `POST /api/v1/investigations` returning `BriefOut`, and `GET /api/v1/briefs/{id}` retrieves a brief. The nested evidence format is public; callable definitions are internal.
- **Follow-up:** How can an external consumer trace a derived scenario without seeing internal classes?
- **Common wrong answer:** Expose every private tool and database field so the client can reconstruct the product.

### A20. What architecture decision would you revisit first under load?
- **Answer:** Measure the limiting resource first, then choose the smallest change that relieves it while preserving evidence semantics.
- **Reasoning:** Provider throttling, SQLite writes, model CPU and browser frame time call for different interventions.
- **KITE tie-in:** Use a trace plus browser measurements on a representative Port Harcourt workflow before proposing queues, indexes or map aggregation.
- **Follow-up:** What measurement would make you reverse the proposed change?
- **Common wrong answer:** Add a microservice for every layer before establishing a bottleneck.

## Debugging

### D01. Why might the map be blank even if the API responds?
- **Answer:** Inspect browser console, container dimensions, style and asset requests, and WebGL capability before investigating report data.
- **Reasoning:** A successful evidence response does not initialize the renderer or make remote assets reachable.
- **KITE tie-in:** Try KITE's MapLibre view with a minimal base style, then add evidence layers one at a time.
- **Follow-up:** How would you distinguish zero-height layout from tile request failure?
- **Common wrong answer:** A blank map necessarily means SQLite has no rows.

### D02. Why do points appear far from Port Harcourt?
- **Answer:** Check source coordinates, order, units, projection and transformed geometry with a known fixture.
- **Reasoning:** A longitude/latitude swap can produce valid numbers and a plausible but wrong pin.
- **KITE tie-in:** Compare raw GeoJSON against `[7.0, 4.8]` for a city-level control point before adjusting the map viewport.
- **Follow-up:** How would you catch coordinates accidentally supplied in radians?
- **Common wrong answer:** Pan the default map to wherever the incorrect pins appeared.

### D03. Why does a date filter miss yesterday's reports?
- **Answer:** Verify field selection, parsed source offsets, UTC query boundaries and the display zone; check whether the end bound is exclusive.
- **Reasoning:** Publication and event times differ, and local midnight can fall on the preceding UTC day.
- **KITE tie-in:** Build GDELT fixtures just before and after Port Harcourt midnight and compare API and React filters.
- **Follow-up:** How would you show an item whose event date is unknown but publication is recent?
- **Common wrong answer:** Add one day to every timestamp until the UI looks right.

### D04. Why did rainfall suddenly jump by a large factor?
- **Answer:** Compare raw Open-Meteo units and intervals, parser conversions, aggregation and scenario assumptions against a known response.
- **Reasoning:** Unit conversion or hourly-versus-daily mismatch can yield valid-looking numbers with the wrong meaning.
- **KITE tie-in:** Audit exactly what KITE read and which units it displayed before claiming a real change in Port Harcourt weather.
- **Follow-up:** Which metadata or test would catch a provider unit change immediately?
- **Common wrong answer:** Smooth the time series to hide the spike without checking its cause.

### D05. What do you check if the API shows no GDELT reports?
- **Answer:** Trace the provider status, query encoding and window, raw response shape, parser acceptance and database or API filters.
- **Reasoning:** Empty successful results, throttling, malformed responses and filter errors need different fixes.
- **KITE tie-in:** Test one known GDELT fixture for Port Harcourt at the ingestion boundary and inspect counts at each stage.
- **Follow-up:** What UI wording distinguishes a failed source from zero matching reports?
- **Common wrong answer:** Enable fixtures silently so the feed does not look empty.

### D06. Why did one story appear many times after refresh?
- **Answer:** Compare provider keys, URL normalization, transaction uniqueness and frontend list keys across repeated identical inputs.
- **Reasoning:** Duplicates can originate in source syndication, concurrent ingestion or rendering state, and each requires a different remedy.
- **KITE tie-in:** Re-ingest a fixed GDELT item twice and compare SQLite row count with rendered item count.
- **Follow-up:** How would you preserve meaningful updated versions of the story?
- **Common wrong answer:** Delete all rows sharing the same headline.

### D07. How do you diagnose SQLite “database is locked”?
- **Answer:** Identify writers, overlap, transaction duration, busy timeout and journal mode with a minimal concurrent reproduction.
- **Reasoning:** Long writes or misplaced network work can create contention even when normal single-request tests pass.
- **KITE tie-in:** Inspect KITE SQLAlchemy session lifecycle during simultaneous import and evidence reads/writes.
- **Follow-up:** What would persuade you to serialize writes or migrate rather than increase the timeout?
- **Common wrong answer:** Disable transactional writes to bypass the lock.

### D08. Why does the API work from a shell but not the browser?
- **Answer:** Compare the actual browser origin, preflight response, proxy path, protocol and frontend environment settings against the shell request.
- **Reasoning:** Browsers enforce origin and mixed-content rules that a shell HTTP client does not.
- **KITE tie-in:** Check the Vite dev proxy and deployed API base URL separately before editing FastAPI CORS policy.
- **Follow-up:** How would you tell a failed preflight from an application 404?
- **Common wrong answer:** Set permissive CORS blindly and assume the URL is correct.

### D09. Why do filters sometimes show old markers?
- **Answer:** Reproduce out-of-order responses and compare query identity in the evidence state, map source update and component cleanup.
- **Reasoning:** A slower earlier request can overwrite the newest data, or the map may not receive the latest accepted payload.
- **KITE tie-in:** Throttle KITE requests and alternate two clearly distinct time windows while observing the API response and rendered features.
- **Follow-up:** What evidence tells you the race is in React rather than on the server?
- **Common wrong answer:** Add a fixed delay before rendering the map.

### D10. Why do overlays disappear after changing map style?
- **Answer:** Inspect source and layer registration after the style change and reapply required overlays when the replacement style is ready.
- **Reasoning:** A new style can replace custom sources and layers even if the underlying evidence is unchanged.
- **KITE tie-in:** Compare the loaded MapLibre style layer IDs with the required KITE evidence layer IDs before refetching data.
- **Follow-up:** How do you prevent duplicate layer registration on repeated style events?
- **Common wrong answer:** Reload all evidence every time an overlay disappears.

### D11. Why does 3D drift while the map rotates?
- **Answer:** Verify current render matrix, axis conventions, projection scaling and use of the map render cycle with a fixed anchor.
- **Reasoning:** Geometry can look correct at one camera pose and fail once the transform changes.
- **KITE tie-in:** For a future map-linked layer, compare a Port Harcourt anchor across pitch, rotation and zoom changes. The inspected ambient Three scene is not tied to the MapLibre camera.
- **Follow-up:** How do you isolate a scale error from a stale camera matrix?
- **Common wrong answer:** Adjust vertex offsets until the default camera looks right.

### D12. Why do model outputs change after restarting?
- **Answer:** Compare artifact hashes, fitted vectorizer, label order, dependency versions, inputs and any refit or randomness during start-up.
- **Reasoning:** Identical source code can load different artifacts or fetch different evidence across runs.
- **KITE tie-in:** Replay one fixed KITE report through the TF-IDF/LogisticRegression path before and after restart.
- **Follow-up:** Which intermediate output first separates preprocessing drift from classifier drift?
- **Common wrong answer:** sklearn outputs are always random, so no diagnosis is possible.

### D13. Why does almost every report get the same class?
- **Answer:** Check vocabulary coverage, transformed vector sparsity, class distribution, label decoding and the abstention policy.
- **Reasoning:** Empty vectors can reduce predictions to class intercepts; a label-decoding bug can also make varied scores look identical.
- **KITE tie-in:** Inspect transformed GDELT text and class mappings on fixture reports with known expected diversity.
- **Follow-up:** How would you tell all-zero vectors from genuinely imbalanced inputs?
- **Common wrong answer:** Increase the classification threshold without inspecting any features.

### D14. Why do anomalies spike after an upstream outage?
- **Answer:** Compare pre- and post-outage feature distributions, missingness or default substitutions, and the fitted baseline before changing thresholds.
- **Reasoning:** Data quality degradation can be more unusual to IsolationForest than the actual conditions.
- **KITE tie-in:** Check whether KITE's Open-Meteo failure handling created feature values falsely presented as observed.
- **Follow-up:** How would you preserve visibility into source outages without alerting on them as physical incidents?
- **Common wrong answer:** Assume the model discovered a sudden real-world event.

### D15. Why did DBSCAN mark every point as noise?
- **Answer:** Validate units, coordinate order, metric, radius and minimum samples using a tiny known cluster before tuning on real data.
- **Reasoning:** Too-small effective radius and sparse data can produce the same symptom.
- **KITE tie-in:** Check a fixture of a few nearby Port Harcourt points and an isolated point; if using haversine, verify the degree-to-radian path.
- **Follow-up:** How can a time gate remove neighbors even when spatial positions are close?
- **Common wrong answer:** Use a very large radius so no point can be labeled noise.

### D16. Why do tool outputs reorder across identical runs?
- **Answer:** Pin responses and clock, then inspect completion-order collection, unordered containers, and sort keys or tie-breakers.
- **Reasoning:** Asynchronous arrival order is not a stable evidence ordering policy.
- **KITE tie-in:** Run the seven-tool workflow with fixture latency inverted and compare traces and final citation ordering.
- **Follow-up:** How do you compare results if an informational request ID changes each run?
- **Common wrong answer:** Sort citations by whichever tool returns first.

### D17. What if the UI says “confirmed” but the API says unverified?
- **Answer:** Treat it as a product correctness bug, find where the status is narrowed or translated, and add an end-to-end regression test.
- **Reasoning:** Default wording, stale state or conflation of source availability with verification can upgrade an evidence claim.
- **KITE tie-in:** Trace the API status through TypeScript decoding, React labels and any KITE export.
- **Follow-up:** Which UI state should an unknown future status display?
- **Common wrong answer:** Fix only the database flag even though the API is already correct.

### D18. How do you detect demo data leaking into live results?
- **Answer:** Tag synthetic fixtures distinctly and test demo-to-live transitions across API responses, storage, caches and rendered exports.
- **Reasoning:** Shared namespaces can leak records without any obvious change to the current UI banner.
- **KITE tie-in:** Opt in to the KITE demo, then leave it and check that recognizable demo IDs cannot appear in live queries.
- **Follow-up:** How would you distinguish a leak in the database from one in frontend cache?
- **Common wrong answer:** If the demo badge disappears, the live data is necessarily clean.

### D19. Why do identical scenario settings produce different outputs?
- **Answer:** Compare provider snapshots, effective assumptions, units, model/version metadata and cache paths before examining algorithm nondeterminism.
- **Reasoning:** Matching controls do not imply matching inputs, especially when data refreshes between runs.
- **KITE tie-in:** Re-run the KITE scenario on a fixed weather snapshot and compare the input manifest and result, not just the visual color.
- **Follow-up:** What user-visible information helps explain legitimate changes between runs?
- **Common wrong answer:** Identical controls prove a regression in scenario math.

### D20. What would you do first when an interviewer demo fails?
- **Answer:** State the observed symptom and mode, isolate the failing boundary with a minimal check, and switch to an explicitly labeled prepared fixture only if useful.
- **Reasoning:** A precise diagnosis and honest fallback demonstrate more competence than guessing or hiding downtime.
- **KITE tie-in:** Separate availability of GDELT/Open-Meteo, FastAPI/SQLite, and the Vite/MapLibre/Three view; keep fixture mode explicitly opt-in.
- **Follow-up:** How do you report what you verified if only the API responds?
- **Common wrong answer:** Claim the live pipeline works because screenshots were prepared earlier.
