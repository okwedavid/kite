# 03 — Python and backend mastery

This chapter teaches review and implementation patterns for a FastAPI/SQLite modular monolith. Snippets are standalone teaching examples, not KITE symbols or schema guarantees. Consult chapter 02 for actual entry points.

## Python's trust boundary

Python annotations communicate intent to tools; assigning to an annotated local variable does not enforce its type at runtime. Validate external payloads at the adapter/API boundary. In FastAPI, input models can reject malformed data before a handler runs, and response models can keep internal fields out of serialization. Validation must also check meaning: `2026-12-16T09:00:00` lacks a time zone even though it looks like a timestamp; an in-range coordinate may still identify the wrong place.

```python
from datetime import datetime, timezone


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must include an offset")
    return value.astimezone(timezone.utc)
```

`datetime` is the input/return type; `timezone.utc` is a standard-library dependency. The function returns an aware UTC value, not a formatted string. `2026-01-01T09:00:00+01:00` becomes `08:00:00Z`, while `None` or invalid text must be handled at parsing. A missing provider event time should stay missing. Deliberately choosing a fallback for display requires labeling that time as something else.

Review `None`, empty, zero, and invalid separately: `if not latitude:` would incorrectly reject `0.0`; `if value is None:` answers only the missing-value question. Mutable default arguments are shared across calls; use `None` plus initialization or a default factory. Use context managers for resources, and catch errors where you can add context or recover, not with a blanket `except: pass`.

## Layered request walkthrough

- **Transport:** a route decodes path/query/body values and selects HTTP semantics. Confirm the prefix and type constraints in registrations/OpenAPI. Response shapes should be explicit.
- **Service:** business policy decides what to include, how fresh it is, and what to do with incomplete evidence. Keep provider response shape and UI component requirements out of domain policies where practical.
- **Repository:** parameterize value inputs and commit or roll back a coherent unit. If sort columns are dynamic, map an allowlisted token to a fixed SQL fragment; parameter placeholders are for values, not identifiers.
- **Adapters:** network and external parsing are failure-prone. Use deadlines and classify timeouts, invalid payloads, and legitimate empty results separately. Do not keep a write transaction open across provider calls, model fitting, or waiting for clients.

## SQLite and ingestion

Use a stable source-native key where available; a normalized-content hash can help identify repeat delivery, but identical strings do not necessarily identify one event. Distinguish delivery deduplication from cross-source entity resolution. If two workers check then insert, both can see absence; put uniqueness in the database and handle the conflict atomically. To test idempotence, process the same fixture twice and compare evidence rows; run counters may legitimately increment. For partial failure, either roll back the intended atomic unit or deliberately record per-item outcomes; test which policy applies.

Index with actual queries in mind. For a query filtered by category and ordered by event time, `(category, event_time, id)` might help both filtering and stable pagination; verify with `EXPLAIN QUERY PLAN`. An ordering without a unique tie-breaker can duplicate or miss rows across pages. SQLite allows multiple readers but serializes writers; WAL changes reader/writer interaction, not the one-writer limit. Test on a disposable database, not a shared demo database.

## Async and failure semantics

`async def` does not make synchronous pandas, sklearn, SQLite, or HTTP code nonblocking. A blocking call inside an event-loop coroutine delays other tasks; a notebook-sized workload can still cause request stalls. Measure before choosing a thread, separate process, or deferred job; a thread does not bypass all Python CPU constraints. Limit job size and concurrency rather than moving unbounded work elsewhere.

Liveness and readiness solve different problems. A dependency outage should not necessarily restart a responsive process, nor should an endpoint claim readiness for a dependency its workload requires. Decide whether stale-but-usable reads are in the service contract; surface their age and last successful ingestion. Never turn a provider outage into a clean empty list without distinguishing it to consumers.

## Apply this to the current code

Compare `backend/app/schemas.py:91`, which requires a timezone on external report time, with `backend/app/schemas.py:56`, which attaches UTC to naive values under the database/adapter convention. `backend/app/body_limit.py:13` buffers at most the configured HTTP bytes before model parsing, rejects invalid/duplicate length (400), overflow (413) and slow upload (408); this is separate from Pydantic and does not bound analytics. Ingest writes a job at `backend/app/sources.py:341` and commits per provider (line 412); a later failure does not rewind prior commits.

`backend/app/main.py:302` serializes review in a write transaction; rejected is terminal (409 on reopen), and revocation removes published signal, classification and affected briefs. `backend/app/agent.py:548` drops its read transaction, obtains a write transaction and rechecks cited inputs before saving. `backend/tests/test_upgrade.py` exercises the review/investigation race: a stale computation cannot publish evidence after revocation. This is stronger than merely hiding a rejected record in the UI.

## Test ladder

| Scope | Example | Failure it catches |
| --- | --- | --- |
| Pure unit | offset-aware UTC coercion; categories; deterministic sort | subtle validation and ordering errors |
| Repository integration | rollback on failure, replay, concurrent duplicate writes | constraints and transaction mistakes |
| API integration | valid response, invalid input, empty dataset, unavailable dependency | schema/status mismatches |
| Adapter contract | recorded fixture, timeout stub, changed/missing fields | provider assumptions |
| End to end | source to display with timestamp and accessible evidence trail | mismatched assumptions across layers |

**Checkpoint:** Explain why “200 with zero records,” “200 with stale records,” and “dependency unavailable” need distinct observations at the client. Trace which layer should produce each signal in the actual implementation.
