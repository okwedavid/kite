# Rule-based intelligence

## Architecture and data limits

React's full-page and floating assistants share the existing conversation transport. FastAPI routes either a stateless chat request or an isolated bearer-token conversation to `answer_chat` in `backend/app/chat.py`. `intelligence_query.py` normalizes the question, resolves configured aliases, and classifies it into a typed plan. `intelligence_rules.py` retrieves bounded SQLite evidence and applies the selected rule. Markdown, evidence links, notices, and tables use the existing response contract and renderer. Ordinary latest, contextual brief/simulation, and source-health flows retain their existing handlers. There are no new providers, models, dependencies, or credentials.

Signals have a stored location label, category, title, description, status, observed/retrieval times, source, optional URL and source-specific provenance. They don't have adjudicated incident IDs or publisher independence fields. Location rules use known aliases and labels; they do not geocode reports or infer boundaries. Publisher RSS records with explicit `RSS publication date, not incident time` provenance are eligible for publication-time analysis. GDELT discovery time, weather-model time, and a human-submitted observation have different meanings. Source comparisons preserve those differences.

## Rules

| Ask | Operation and scope |
| --- | --- |
| “Show security reports in Rivers State” | Category-filtered retrieval; use published records and the stored category. |
| “Are security reports increasing in Rivers State?” | Compare deduplicated report counts in the latest and prior equal-length seven-day windows. |
| “Compare this week with last week” | Explicit UTC calendar windows. Partial windows and different durations are called out; no causal or anomalous conclusion follows. |
| “Compare Port Harcourt and Obio-Akpor” | Count matching stored location labels independently. No fabricated boundaries or membership. |
| “Top incident types this week in PHC” | Rank deduplicated records by stored category. Location and publication/source rankings use the same bounded evidence workflow. |
| “Which reports are verified?” | Count the recorded verification status without promoting anything. Rejected reports may be counted in aggregate from the community ledger, not re-published or cited. |
| “Which publications report similar incidents?” | Apply bounded source/time/location/category/headline comparisons. Similar wording is not a shared incident ID or independent corroboration. |
| “Are there conflicting accounts?” | Flag only narrow comparable numeric claims (same explicit date, measure and supported site, with source and topic checks). Most prose discrepancies cannot be assessed reliably. |
| “Where will it be safe tomorrow?” | Explain the capability limit; KITE does not forecast safety or dispatch responders. |

UTC windows are half-open. A zero baseline has no percentage change. Same canonical article URLs and sufficiently specific matching titles in the relevant time scope are collapsed conservatively. Distinct records are not distinct incidents. When a batch exceeds its cap, narrow the query rather than reporting exact counts from a sample. Tables cite bounded examples, not every contributing record; use the filtered signals API to inspect records. Topic and coverage results are descriptive, not causal findings or new anomaly flags. Existing anomaly processing remains separate.

## Context and extension

The existing token-scoped conversation persists the normalized plan privately with the corresponding message JSON. Follow-ups can inherit a location, category, or recent scope; a fresh subject is not silently constrained by the last question. Account login and cross-device synchronization are not provided. Demo and live evidence remain isolated; the browser token is not a global search across conversations.

To extend the engine, add a typed intent or alias to `intelligence_query.py`, dispatch the corresponding handler in `run_intelligence`, and construct a response with `reply`, citations and clear limitations. Add parser, retrieval, evidence and end-to-end regressions. Unit fixtures are labeled synthetic; live provider checks only establish current availability, not event accuracy. The engine does not assign new source verification, interpret unknown causes, infer independent corroboration, or use arbitrary natural-language understanding.
