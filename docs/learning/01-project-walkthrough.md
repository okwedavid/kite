# 01 — KITE from input to decision

KITE is a civilian public-intelligence project for Port Harcourt. Its job is to help a reader inspect what public sources support, what remains unknown, and what happens under explicitly hypothetical assumptions. It is not an emergency dispatch system or a live guarantee of conditions. A missing report is not an all-clear.

## How to study

| Pass | Work | Evidence of learning |
| --- | --- | --- |
| 1 (~45 min) | Walk through this chapter, then trace one implemented path using chapter 02 | You can follow a field from producer to consumer without guessing |
| 2 (~2 hours) | Work through chapters 03–06 | You can explain transaction boundaries, recompute a metric, check a brief claim, and distinguish empty from unavailable UI |
| 3 (~90 min) | Review architecture, attempt chapter 08 without the answers, rehearse chapter 10, score with chapter 11 | You can reproduce findings and report limitations |

## The project as a loop

1. **Acquire.** Identify a public source; record when content was fetched, when the source says something happened, and whether time or place is ambiguous. An ingestion run and the content it observed are different things.
2. **Normalize.** Convert provider-specific input into a consistent form. Preserve provenance and distinguish ingestion time, publication time, and purported event time. Deduplicate repeated observations without pretending that copies are independent corroboration.
3. **Derive.** Use Python tabular transforms and ML to summarize, group, or rank observations. A cluster proposes relatedness; an anomaly proposes unusualness; neither proves a real-world incident. Reports may describe observations or derived outputs; use actual schemas before asserting their precise role.
4. **Investigate.** A deterministic, bounded seven-tool evidence agent gathers evidence and assembles a defensible brief. A successful lookup with no matches, a failed lookup, and an omitted lookup have different meanings. Read the evidence independently of the brief.
5. **Present.** A React client should communicate freshness, provenance, coverage, ambiguity, and view state. The map is a spatial index into evidence, not an assertion that a geographic area has been surveyed completely. Filters constrain what is visible, not what exists.
6. **Explore a counterfactual.** A simulation changes stated assumptions and produces hypothetical output. It is not a provider record, should not be counted as corroboration, and must not change the observed evidence layer.

[Chapter 02](02-actual-code-walkthrough.md) traces the implementation. The default center is Port Harcourt `[7.02, 4.81]` in `[longitude, latitude]` order (`backend/app/config.py:14`, `frontend/region.ts:1`). Open-Meteo estimates a model grid interval; Overpass queries mapped inventory within the configured 6 km radius; a GDELT query matches the city name and its seen timestamp is not an event time. Fictional Synthetic Riverside is a separately marked overlay near the same view (`backend/app/fixtures.py:12`), not confirmed events or a fallback for an unavailable provider. `/reports` is the public community ledger; only eligible reviewed community submissions enter the signal feed. A saved brief preserves attribution and unknowns without claiming independence.

## The fixed API surface

Read these as paths relative to `/api/v1`; the contract here does not specify methods, payloads, status codes, or authentication. An implementation or its OpenAPI document is needed for those details.

| Path | Study question (not a schema guarantee) |
| --- | --- |
| `/health` | Is the process responsive? |
| `/ready` | Is it prepared to serve its intended traffic, and which dependencies matter? |
| `/sources` | Where could the observations have come from? |
| `/signals` | What discrete observations can I inspect? |
| `/reports` | What statements or summaries can I inspect? |
| `/clusters` | Which items are grouped, by what criterion? |
| `/anomalies` | What was unusual relative to a baseline? |
| `/models/evaluation` | On what data and metric was a model assessed? |
| `/briefs` | What is supported, unsupported, or unexamined? |
| `/map` | What can be positioned geographically, at what precision? |
| `/investigations` | What question and evidence trail can be reconstructed? |
| `/simulations` | What changes if explicit assumptions are changed? |
| `/ingestion` | What happened while retrieving or processing inputs? |

Allowed categories: `mobility`, `safety`, `health`, `services`, `logistics`, `other`. `other` is a category, not a synonym for missing provenance, uncertain location, or provider failure.

## Worked trace: a fictional input, not a Port Harcourt event

In a classroom fixture, a public bulletin says “service scheduled to pause 09:00–10:00” at invented Place A. A mirror republishes it at 10:15. The supported statement is that a bulletin *announced* a schedule; neither the elapsed time nor the mirror proves an interruption occurred. Keep the original as the evidentiary root, distinguish planned times from mirror publication time, and mark actual service status unknown. Grouping the two texts helps reduce clutter, but does not add a vote. If the place is unresolved, retain the text rather than snapping it to a plausible map point. If you model a two-hour pause instead, label it simulation and state the changed assumption.

## Claim review

| UI wording | Evidence test |
| --- | --- |
| “Source A posted a schedule.” | Link the precise source passage and timestamp. |
| “Actual service status: unknown.” | Explain that no confirming observation was found in the checked sources. |
| “No matching items in this view.” | State filters and coverage; avoid “nothing happened.” |
| “Simulation: assuming a two-hour pause …” | Keep inputs and outputs clearly separate from observations. |

**Checkpoint:** Give one example each of a supported source claim, a gap due to lack of coverage, and a counterfactual. Explain why none of the latter two belongs in a live incident count.
