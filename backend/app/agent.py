import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from .analytics import (
    ANALYSIS_LIMIT,
    EVENT,
    LOCATED,
    anomaly_windows,
    bounded_signals,
    clusters,
    distance_to_feature,
    record_anomalies,
)
from .db import (
    Brief,
    BriefAnalysis,
    BriefReference,
    ClassificationResult,
    MapFeature,
    Signal,
    published_signal,
)
from .ml import suggest
from .schemas import (
    AnomalyOut,
    BriefAssessment,
    CanonicalTool,
    Citation,
    ClassificationDecision,
    ClassificationOut,
    Evidence,
    Finding,
    ToolName,
    Trace,
    Verification,
    utc,
)
from .sources import stable_id

logger = logging.getLogger(__name__)
SOFT_DEADLINE_SECONDS = 8


@dataclass(frozen=True)
class ToolSpec:
    name: CanonicalTool
    legacy: ToolName
    max_items: int
    semantics: str


REGISTRY = (
    ToolSpec(
        "get_signal_details",
        "signal",
        1,
        "Cite the selected record and preserve its verification state",
    ),
    ToolSpec(
        "search_local_signals",
        "related",
        3,
        "Search same-area and same-category records in the prior 48 hours",
    ),
    ToolSpec(
        "get_weather_context",
        "weather",
        1,
        "Read the latest same-area Open-Meteo estimate in the prior six hours",
    ),
    ToolSpec(
        "get_nearby_critical_facilities",
        "infrastructure",
        3,
        "Match mapped facilities within five kilometers",
    ),
    ToolSpec(
        "find_related_incidents",
        "clusters",
        1,
        "Find a same-lane DBSCAN cluster containing the selected signal",
    ),
    ToolSpec(
        "get_anomaly_analysis",
        "anomalies",
        1,
        "Check historical counts for the selected category and area",
    ),
    ToolSpec(
        "create_intelligence_brief",
        "classification",
        1,
        "Synthesize cited findings and optionally enrich with text classification",
    ),
)


class EvidenceChanged(Exception):
    pass


class ToolSkipped(Exception):
    pass


def cite(signal: Signal, kind: str) -> Evidence:
    role: Literal["origin", "related", "context"] = (
        "origin" if kind == "signal" else "related" if kind == "related_signal" else "context"
    )
    state = Verification(signal.status)
    return Evidence(
        id=signal.id,
        kind=kind,
        title=signal.title,
        source=signal.source,
        source_url=signal.source_url,
        status="synthetic"
        if signal.demo
        else "contextual"
        if signal.source == "open-meteo"
        else "reviewed"
        if state == Verification.VERIFIED
        else "reported",
        citation=Citation(
            record_id=signal.id,
            source=signal.source,
            source_url=signal.source_url,
            observed_at=utc(signal.observed_at),
            retrieved_at=utc(signal.retrieved_at),
            source_family="synthetic"
            if signal.demo
            else "news"
            if signal.source == "gdelt"
            else "community"
            if signal.source == "community"
            else "weather_model"
            if signal.source == "open-meteo"
            else "unknown",
            role=role,
            verification_status=state,
            demo=signal.demo,
            independence="not_applicable"
            if signal.demo or signal.source == "open-meteo"
            else "not_established",
        ),
        details={
            "observed_at": utc(signal.observed_at).isoformat(),
            "location": signal.location,
            "status": state,
            "precision": signal.precision,
            "demo": signal.demo,
        },
    )


def derived(
    identifier: str, kind: str, title: str, source: str, demo: bool, **details: Any
) -> Evidence:
    return Evidence(
        id=identifier,
        kind=kind,
        title=title,
        source=source,
        status="derived",
        citation=Citation(
            record_id=identifier,
            source=source,
            source_family="derived",
            role="derived",
            independence="not_applicable",
            demo=demo,
        ),
        details={"demo": demo, **details},
    )


def investigate(session: Session, origin: Signal, *, threshold: float) -> Brief:
    deadline = time.perf_counter() + SOFT_DEADLINE_SECONDS
    now = datetime.now(UTC)
    anchor = min(utc(origin.observed_at), now)
    window_end = anchor.replace(minute=0, second=0, microsecond=0)
    references = {origin.id}
    anomaly_results: list[AnomalyOut] = []
    classification: ClassificationOut | None = None
    decision: ClassificationDecision | None = None
    evidence: dict[str, Evidence] = {}
    findings: list[Finding] = []
    summary = "The investigation could not assemble a final brief."
    enrichment_failure = False
    local_filters = (Signal.location == origin.location, Signal.category == origin.category, EVENT)

    def get_signal_details() -> list[Evidence]:
        return [cite(origin, "signal")]

    def search_local_signals() -> list[Evidence]:
        matching = bounded_signals(
            session,
            origin.demo,
            anchor - timedelta(hours=48),
            anchor,
            *local_filters,
            Signal.id != origin.id,
            limit=3,
        )
        entries = [cite(row, "related_signal") for row in matching]
        references.update(row.id for row in matching)
        return entries

    def get_weather_context() -> list[Evidence]:
        matched = session.scalar(
            select(Signal)
            .where(
                Signal.demo == origin.demo,
                Signal.source == "open-meteo",
                Signal.id != origin.id,
                Signal.location == origin.location,
                published_signal(),
                Signal.observed_at >= anchor - timedelta(hours=6),
                Signal.observed_at <= anchor,
            )
            .order_by(Signal.observed_at.desc(), Signal.id)
            .limit(1)
        )
        if not matched:
            return []
        entry = cite(matched, "weather_estimate")
        entry.details["rainfall_mm"] = matched.provenance.get("rainfall_mm")
        references.add(matched.id)
        return [entry]

    def get_nearby_critical_facilities() -> list[Evidence]:
        if origin.lat is None or origin.lon is None:
            raise ToolSkipped("Signal does not have coordinates")
        rows = session.scalars(
            select(MapFeature)
            .where(
                MapFeature.demo == origin.demo,
                MapFeature.location == origin.location,
                MapFeature.kind == "facility",
            )
            .order_by(MapFeature.id)
            .limit(100)
        )
        candidates = [(distance_to_feature(row, origin.lat, origin.lon), row) for row in rows]
        return [
            Evidence(
                id=row.id,
                kind=row.kind,
                title=row.title,
                source=row.source,
                source_url=row.source_url,
                status="synthetic" if row.demo else "contextual",
                citation=Citation(
                    record_id=row.id,
                    source=row.source,
                    source_url=row.source_url,
                    retrieved_at=utc(row.retrieved_at),
                    source_family="synthetic" if row.demo else "map",
                    role="context",
                    independence="not_applicable",
                    demo=row.demo,
                ),
                details={
                    "distance_km": round(dist, 3),
                    "availability": "unknown",
                    "retrieved_at": utc(row.retrieved_at).isoformat(),
                    "demo": row.demo,
                },
            )
            for dist, row in sorted(candidates, key=lambda item: (item[0], item[1].id))[:3]
            if dist <= 5
        ]

    def find_related_incidents() -> list[Evidence]:
        if origin.lat is None or origin.lon is None or origin.source == "open-meteo":
            raise ToolSkipped("Signal is not eligible for spatial clustering")
        recent = bounded_signals(
            session,
            origin.demo,
            anchor - timedelta(hours=48),
            anchor,
            *local_filters,
            *LOCATED,
            limit=ANALYSIS_LIMIT + 1,
        )
        if len(recent) > ANALYSIS_LIMIT:
            raise ToolSkipped("Recent input exceeded the analysis record cap")
        match = next((c for c in clusters(recent) if origin.id in c.signal_ids), None)
        if match is None:
            return []
        references.update(match.signal_ids)
        return [
            derived(
                match.id,
                "cluster",
                match.title,
                "derived:dbscan",
                match.demo,
                signal_ids=match.signal_ids[:20],
                size=match.size,
            )
        ]

    def get_anomaly_analysis() -> list[Evidence]:
        group = bounded_signals(
            session,
            origin.demo,
            window_end - timedelta(days=31),
            window_end,
            *local_filters,
            Signal.observed_at < window_end,
            limit=ANALYSIS_LIMIT + 1,
        )
        if len(group) > ANALYSIS_LIMIT:
            raise ToolSkipped("Historical input exceeded the analysis record cap")
        found, eligible = anomaly_windows(group, window_end)
        if not eligible:
            raise ToolSkipped("Insufficient eligible historical windows")
        if not found:
            return []
        references.update(row.id for row in group)
        anomaly_results.extend(found)
        anomaly = found[0]
        data = anomaly.model_dump(mode="json", exclude={"id", "demo"})
        return [
            derived(
                anomaly.id,
                "anomaly",
                "Elevated observed signal volume",
                "derived:isolation_forest",
                anomaly.demo,
                **data,
            )
        ]

    def create_intelligence_brief() -> list[Evidence]:
        nonlocal classification, decision, summary, enrichment_failure
        additions: list[Evidence] = []
        if time.perf_counter() >= deadline:
            decision = ClassificationDecision(
                category="unknown",
                status="abstained",
                reason="deadline",
                threshold=threshold,
                model_probability=None,
                dataset_sha256=None,
            )
        else:
            try:
                decision = suggest(
                    session, f"{origin.title} {origin.description}", origin.demo, threshold
                )
            except Exception:
                logger.exception("Classification enrichment failed")
                enrichment_failure = True
                decision = ClassificationDecision(
                    category="unknown",
                    status="abstained",
                    reason="model_unavailable",
                    threshold=threshold,
                    model_probability=None,
                    dataset_sha256=None,
                )
        if decision.dataset_sha256 is not None:
            classification = ClassificationOut(
                id=stable_id(
                    "classification", f"{origin.id}:{decision.dataset_sha256}:{threshold}"
                ),
                signal_id=origin.id,
                demo=origin.demo,
                created_at=now,
                **decision.model_dump(),
            )
            additions.append(
                derived(
                    classification.id,
                    "classification",
                    "Model classification: unknown (abstained)"
                    if decision.status == "abstained"
                    else f"Model suggestion: {decision.category}",
                    "derived:tfidf_logistic_regression",
                    origin.demo,
                    **classification.model_dump(mode="json", exclude={"id", "demo"}),
                )
            )
        if origin.id in evidence:
            findings.append(
                Finding(
                    statement=f"The selected record has verification status {origin.status}.",
                    evidence_ids=[origin.id],
                    status="attributed",
                )
            )
        context_ids = [value for value in evidence if value != origin.id] + [
            value.id for value in additions
        ]
        if context_ids:
            findings.append(
                Finding(
                    statement="Context was found; it does not independently confirm the event.",
                    evidence_ids=context_ids,
                    status="context_only",
                )
            )
        summary = f"Signal [{origin.id}] is {origin.status}. Collected {len(context_ids)} contextual evidence item(s); none independently verify the event."
        return additions

    tools: dict[CanonicalTool, Callable[[], list[Evidence]]] = {
        "get_signal_details": get_signal_details,
        "search_local_signals": search_local_signals,
        "get_weather_context": get_weather_context,
        "get_nearby_critical_facilities": get_nearby_critical_facilities,
        "find_related_incidents": find_related_incidents,
        "get_anomaly_analysis": get_anomaly_analysis,
        "create_intelligence_brief": create_intelligence_brief,
    }
    trace: list[Trace] = []
    attempted = 0
    deadline_hit = False
    for spec in REGISTRY:
        scope = {
            "semantics": spec.semantics,
            "signal_id": origin.id,
            "area": origin.location,
            "anchor": anchor.isoformat(),
            "demo": origin.demo,
            "max_items": spec.max_items,
        }
        exceeded = time.perf_counter() >= deadline
        deadline_hit |= exceeded
        if exceeded and spec.name not in ("get_signal_details", "create_intelligence_brief"):
            trace.append(
                Trace(
                    tool=spec.legacy,
                    canonical_tool=spec.name,
                    status="skipped",
                    evidence_ids=[],
                    detail="Soft dispatch deadline reached",
                    scope=scope,
                )
            )
            continue
        attempted += 1
        try:
            entries = tools[spec.name]()[: spec.max_items]
            evidence.update((entry.id, entry) for entry in entries)
            assembled = spec.name == "create_intelligence_brief"
            if assembled and decision:
                scope["classification_status"] = decision.status
                scope["classification_reason"] = decision.reason
                deadline_hit |= decision.reason == "deadline"
            trace.append(
                Trace(
                    tool=spec.legacy,
                    canonical_tool=spec.name,
                    status=("degraded" if enrichment_failure else "ok")
                    if assembled
                    else "ok"
                    if entries
                    else "no_data",
                    evidence_ids=[entry.id for entry in entries],
                    scope=scope,
                    detail="Brief assembled; classification unavailable"
                    if assembled and enrichment_failure
                    else "Brief assembled"
                    if assembled
                    else f"{len(entries)} evidence item(s)"
                    if entries
                    else "No eligible evidence",
                )
            )
        except ToolSkipped as exc:
            trace.append(
                Trace(
                    tool=spec.legacy,
                    canonical_tool=spec.name,
                    status="skipped",
                    evidence_ids=[],
                    detail=str(exc),
                    scope=scope,
                )
            )
        except Exception:
            logger.exception("Investigation tool failed: %s", spec.name)
            trace.append(
                Trace(
                    tool=spec.legacy,
                    canonical_tool=spec.name,
                    status="degraded",
                    evidence_ids=[],
                    detail="Tool unavailable",
                    scope=scope,
                )
            )
    assessment = BriefAssessment(
        question="What do stored records support about the selected signal?",
        verification_status=Verification(origin.status),
        findings=findings,
        source_families=sorted(
            {item.citation.source_family for item in evidence.values() if item.citation}
        ),
        unknowns=[
            "Independent corroboration of the event was not established.",
            *(f"{step.canonical_tool}: {step.detail}" for step in trace if step.status != "ok"),
            *(
                [f"Classification abstained: {decision.reason}."]
                if decision and decision.status == "abstained"
                else []
            ),
        ],
        recommended_actions=[
            "Inspect the original citation and check the claimed time and location with an independent source."
        ],
        stop_reason="deadline" if deadline_hit else "registry_complete",
        tool_call_budget=len(REGISTRY),
        tools_attempted=attempted,
        evidence_limit=sum(spec.max_items for spec in REGISTRY),
        classification=decision,
    )
    identifier = stable_id("brief", origin.id)
    brief = Brief(
        id=identifier,
        signal_id=origin.id,
        title=f"Investigation: {origin.title}",
        category=origin.category,
        area=origin.location,
        demo=origin.demo,
        created_at=now,
        status="COMPLETE" if all(item.status == "ok" for item in trace) else "PARTIAL",
        summary=summary,
        evidence=[entry.model_dump(mode="json") for entry in evidence.values()],
        trace=[item.model_dump(mode="json") for item in trace],
        limitations=[
            "Absence of evidence is not evidence of absence.",
            "Related signals may share sources; context does not establish cause or verification.",
            "Infrastructure proximity does not imply availability. Model outputs are advisory only.",
            *(["Synthetic demonstration; these are not real events."] if origin.demo else []),
        ],
        analysis_record=BriefAnalysis(
            brief_id=identifier, assessment=assessment.model_dump(mode="json")
        ),
    )
    session.rollback()
    session.execute(text("BEGIN IMMEDIATE"))
    ids = sorted(references)
    for start in range(0, len(ids), 400):
        batch = ids[start : start + 400]
        current = set(
            session.scalars(select(Signal.id).where(Signal.id.in_(batch), published_signal()))
        )
        if current != set(batch):
            raise EvidenceChanged
    persisted = session.merge(brief)
    session.flush()
    session.execute(delete(BriefReference).where(BriefReference.brief_id == identifier))
    session.add_all([BriefReference(brief_id=identifier, signal_id=value) for value in ids])
    if classification:
        session.merge(
            ClassificationResult(
                id=classification.id,
                signal_id=classification.signal_id,
                demo=classification.demo,
                created_at=now,
                result=classification.model_dump(mode="json"),
            )
        )
    record_anomalies(session, anomaly_results, now)
    session.commit()
    return persisted
