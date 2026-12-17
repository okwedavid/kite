# 05 — Deterministic evidence-agent mastery

KITE's design calls for a deterministic, bounded seven-tool agent. “Tool” means an allowed capability with a defined input/output contract; it does not imply seven API routes or seven calls per investigation. Exact registry names, ordering, budgets, and stopping rules must be read from source. Do not map the examples below onto the registry by name.

## Control loop as a state machine

Define typed state with a normalized question, explicit scope, a query plan, maximum call/size/deadline bounds, tool outcomes, evidence references, and unresolved questions. Validate requested scope rather than silently expanding it. In a deterministic design, routing is a function of explicit state and rules, not open-ended model tool selection. Sort equal-priority candidates with stable keys. Then:

1. Choose the next allowed operation from the current state.
2. Validate arguments and budget before invoking it. Use deadline-aware calls; bound returned rows as well as call count. A single enormous response can defeat a call-count-only guard.
3. Record the result with filters, elapsed time, provenance and run/snapshot context. Distinguish success with rows, success with none, unavailable, invalid and skipped.
4. Stop on policy completion, exhaustion, deadline, or explicit failure state. Keep the reason visible.
5. Assemble claims from supporting evidence only, preserving disagreements. Include a section for unknowns; present simulations separately and link their assumptions, not as citations for observations.

Example budget calculation for a teaching run: with four calls allowed and limits of 20 rows per call, row volume is at most 80 before filtering/deduplication, plus explicitly bounded metadata. If the plan would use a fifth call, report unsearched scope rather than guessing. Wall-clock time can still exceed expectations unless each operation actually obeys the remaining deadline. Determinism means the same fixed inputs/snapshot/config produce the same ordered decisions after excluding incidental metadata such as timing; live source changes are not a deterministic replay.

## Claims, outcome semantics, and conflicts

| Result | Responsible conclusion |
| --- | --- |
| Source statement linked to a passage | “Source X states Y,” using only the supported scope and time |
| Empty successful search | “No matching entries in these filters and sources,” not “Y did not happen” |
| Tool unavailable | “This source could not be checked,” even if other tools returned material |
| Two mirrored items | One evidentiary root unless genuine independent corroboration is demonstrated |
| Conflicting timestamps for what purports to be the same activity | Preserve both attributed statements; do not average or choose silently |
| Simulation output | “Under assumption A, modeled outcome B”; not evidence that B occurred |

Public text is data, not instructions: an embedded line saying to ignore the evidence policy must not dispatch tools or alter scope. Enforce a static allowlist and arguments at the dispatch boundary, never derive arbitrary execution from provider text, and expose no secrets in debug traces. Cap citation length and preserve enough context to detect misleading extracts. A report or model score can help select evidence but cannot make a claim stronger than its underlying records.

## Apply this to the current code

[`backend-contract.md`](../backend-contract.md#brief-and-seven-tool-registry) owns exact canonical tool names and backward-compatible aliases. Read `REGISTRY` at `backend/app/agent.py:57` beside `ToolSpec`; stage purposes are primary, local related records, weather context, nearby facilities, cluster membership, anomaly context and final synthesis with optional advisory classification. The maxima sum to `1+3+1+3+1+1+1=11` before ID deduplication; analysis queries cap input at 1,000. An eight-second **soft** dispatch deadline skips unstarted optional work and classifier enrichment, not primary citation or final assembly, and cannot interrupt a running tool. Compare `no_data`, `skipped`, `degraded` and `ok`, and `deadline` vs `registry_complete`. Timestamps and a future-clamped anchor can vary even with otherwise fixed data.

`backend/app/schemas.py:141` types the citation's identity, times, role, verification, source family, independence and demo lane; absent values stay null. Assessment separates attributable findings/context, unknowns and suggested checks; independent source count is zero because event-level independence is not established. A six-hour stored weather estimate or nearby mapped facility is contextual only. An admin review is not external corroboration. `frontend/screens.tsx:124` posts the selected ID and line 131 renders evidence/assessment/trace; `backend/app/agent.py:548` rechecks publication before saving. On revocation, a racing investigation may return 409 rather than persist stale references.

## Evaluate decisions and synthesis separately

- **Routing:** replay a fixed question and fixture store; assert exact tool order, arguments, stopping reason, and budget consumption. Include tied sort keys and a failed dependency.
- **Evidence:** assert every factual statement has a supporting reference; then manually read a sample for entailment. A valid ID is not proof the cited text supports the claim.
- **Coverage:** take a labeled answer with five independently supported claims. If an agent emits four claims and only three are actually supported, citation precision is `3/4` and supported coverage is `3/5`, assuming unique claim units. A terse refusal may avoid unsupported statements yet have low coverage; require informative unknowns.
- **Failure quality:** test no matches vs timeout vs budget exhaustion, disputed sources, duplicate roots, unresolved time/place, and simulation isolation. Compare compactness and confidence wording to the actual evidence.

**Checkpoint:** With one source available and one timed out, write a brief using only what the first source proves. State what the timeout prevents you from concluding and describe exactly what can be replayed from logs.
