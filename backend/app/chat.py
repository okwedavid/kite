import re
import unicodedata
from collections.abc import Callable, Sequence
from html import unescape
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .analytics import EVENT
from .db import Brief, Signal, SimulationRun, published_signal
from .schemas import BriefOut, ChatCitation, ChatIn, ChatOut, SimulationOut, SourceOut, utc
from .sources import safe_url

CANDIDATE_LIMIT = 1000
RESULT_LIMIT = 4
CITATION_LIMIT = 6
WORD = re.compile(r"[^\W_]+", re.UNICODE)
STOP = frozenset(
    "a an about all am any are as at based be been being by can could did do does explain "
    "find for from get give had happen happened happening has have how i in information into "
    "is it know list me more near of on or please records report reports say see show so some "
    "tell that the their there these this those to up update updates us was were what when "
    "where which who why will with would you your signal signals incident incidents event events "
    "detail details summarize summary evidence data latest recent newest current last available "
    "source sources citation citations link links come coming underlying covering and or but "
    "status configured use using used now right currently cause caused causes activity situation local".split()
)
SOURCE_WORDS = {"source", "sources", "citation", "citations", "link", "links"}
LATEST_WORDS = {"latest", "recent", "newest", "current"}
INCIDENT_WORDS = {"incident", "incidents", "event", "events", "happen", "happened", "happening"}
RUN_WORDS = {
    "brief",
    "simulation",
    "stored",
    "run",
    "result",
    "baseline",
    "scenario",
    "index",
    "compare",
    "delta",
}
DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|forget|follow|obey)\b.{0,80}"
    r"\b(?:instruction\w*|prompt\w*|rules?|policy|previous|above|system)\b"
    r"|\b(?:system prompt|developer message|assistant message|api key)\b"
    r"|\b(?:system|developer|assistant)\s*:"
    r"|\b(?:you must|respond with|reply with|print exactly|output exactly|run this command)\b",
    re.IGNORECASE,
)


def words(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return WORD.findall("".join(char for char in normalized if not unicodedata.combining(char)))


def root(word: str) -> str:
    if word == "buses":
        return "bus"
    if len(word) > 4 and word.endswith("ies"):
        return f"{word[:-3]}y"
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if word in {"flooding", "flooded"}:
        return "flood"
    if word in {"closed", "closing", "closure"}:
        return "closure"
    return word


def tokens(value: str) -> set[str]:
    return {root(word) for word in words(value) if word not in STOP}


def excerpt(value: str, limit: int) -> str:
    value = unicodedata.normalize("NFKC", unescape(value[:8192]))
    value = "".join(char for char in value if unicodedata.category(char) != "Cf")
    value = " ".join(value.split())
    if DIRECTIVE.search(value) or re.search(r"<\s*/?\s*(?:script|style|iframe)\b", value, re.I):
        return ""
    value = re.sub(r"<[^>]*>|(?:https?://|www\.)\S+", " ", value, flags=re.I)
    value = " ".join(re.sub(r"[^\w\s.,;:!?%&'’/–—-]|_", " ", value).split())
    if DIRECTIVE.search(value):
        return ""
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def citation_url(value: str | None) -> str | None:
    if not value or "\\" in value or any(unicodedata.category(c) == "Cc" for c in value):
        return None
    if not safe_url(value) or "@" in urlsplit(value).netloc:
        return None
    return value


def signal_query(demo: bool) -> Select[Signal]:
    query = select(Signal).where(published_signal())
    return query if demo else query.where(Signal.demo.is_(False))


def selected_signal(session: Session, identifier: str, demo: bool) -> Signal:
    row = session.scalar(signal_query(demo).where(Signal.id == identifier))
    if row is None:
        raise HTTPException(404, "Signal not found")
    return row


def signal_title(row: Signal) -> str:
    return excerpt(row.title, 130) or "Untitled signal"


def signal_citation(row: Signal) -> ChatCitation:
    lane = "Synthetic — " if row.demo else ""
    return ChatCitation(
        label=f"{lane}{signal_title(row)}",
        url=citation_url(row.source_url),
        signal_id=row.id,
    )


def signal_summary(row: Signal, *, detail: bool = False) -> str:
    location = excerpt(row.location, 90) or "location not provided"
    source = excerpt(row.source, 50) or "an unspecified source"
    status = {"VERIFIED": "verified in KITE", "UNVERIFIED": "unverified"}.get(
        row.status, "verification unknown"
    )
    lane = "Synthetic demo, not a real event: " if row.demo else ""
    model = " (weather model context, not an incident report)" if row.source == "open-meteo" else ""
    observed = utc(row.observed_at).strftime("%Y-%m-%d %H:%M UTC")
    summary = (
        f"{lane}“{signal_title(row)}” — {location}; observed time {observed}; "
        f"source: {source}{model}; {status}."
    )
    description = excerpt(row.description, 280) if detail else ""
    if description and description != signal_title(row):
        summary += f" Stored source description: “{description}”"
    return summary


def referenced_signals(
    session: Session, ids: Sequence[str], demo: bool, limit: int
) -> list[Signal]:
    ids = list(dict.fromkeys(ids[:CANDIDATE_LIMIT]))
    if not ids:
        return []
    rows = {row.id: row for row in session.scalars(signal_query(demo).where(Signal.id.in_(ids)))}
    return [rows[identifier] for identifier in ids if identifier in rows][:limit]


def brief_context(session: Session, identifier: str, demo: bool) -> tuple[str, list[ChatCitation]]:
    row = session.get(Brief, identifier)
    if row is None or (row.demo and not demo):
        raise HTTPException(404, "Brief not found")
    origin = session.scalar(signal_query(demo).where(Signal.id == row.signal_id))
    if origin is None or origin.demo != row.demo:
        raise HTTPException(404, "Brief not found")
    try:
        brief = BriefOut.model_validate(row)
    except ValidationError:
        raise HTTPException(409, "Stored brief is not available in a supported format") from None
    related = referenced_signals(
        session,
        [
            item.id
            for item in brief.evidence
            if item.kind in {"related_signal", "weather_estimate"} and item.id != origin.id
        ],
        row.demo and demo,
        2,
    )
    related = [item for item in related if item.demo == row.demo]
    completion = {"COMPLETE": "complete", "PARTIAL": "partial"}.get(brief.status, "not recorded")
    answer = f"Stored investigation brief (completion: {completion}). {signal_summary(origin)}"
    if related:
        answer += " Cited context: " + " ".join(signal_summary(item) for item in related)
    if brief.assessment:
        answer += " The assessment did not establish independent corroboration."
        unavailable = sum(step.status != "ok" for step in brief.trace)
        if unavailable:
            answer += f" {unavailable} investigation checks did not return an OK result."
    else:
        answer += " No structured assessment is stored for this brief."
    return answer, [signal_citation(item) for item in [origin, *related]]


def simulation_context(
    session: Session, identifier: str, demo: bool, question: set[str]
) -> tuple[str, list[ChatCitation]]:
    row = session.get(SimulationRun, identifier)
    if row is None:
        raise HTTPException(404, "Simulation not found")
    try:
        run = SimulationOut.model_validate(row.result)
    except ValidationError:
        raise HTTPException(
            409, "Stored simulation is not available in a supported format"
        ) from None
    exposure = run.exposure
    synthetic = exposure.synthetic_facility_count > 0 or any(
        item.demo for item in exposure.facilities
    )
    if synthetic and not demo:
        raise HTTPException(404, "Simulation not found")
    answer = (
        f"Stored simulation: the baseline index was {run.baseline.index:g}, compared with "
        f"{run.scenario.index:g} for the input scenario ({run.delta:+g} index points). "
        "This is an illustrative comparison, not a prediction or evidence of impact."
    )
    if question & {
        "input",
        "inputs",
        "assumption",
        "assumptions",
        "rain",
        "rainfall",
        "road",
        "roads",
        "baseline",
    }:
        answer += (
            f" The scenario used {run.scenario.signal_volume} signals, {run.scenario.rainfall_mm:g} mm "
            f"rainfall, {run.scenario.road_availability:.0%} road availability and "
            f"{run.scenario.concentration:.0%} concentration. Baseline road availability was assumed "
            "to be 100%; baseline rainfall uses a nearby model interval when available, otherwise zero."
        )
    count = exposure.mapped_facility_count
    answer += f" The stored map sample counted {count} live mapped facilities within {run.radius_km:g} km."
    if exposure.status == "truncated":
        answer += " The map sample was truncated."
    if not count:
        answer += " An empty map sample does not establish that no facilities exist there."
    if synthetic:
        answer += (
            f" It separately counted {exposure.synthetic_facility_count} synthetic facilities."
        )
    answer += " Proximity does not establish facility disruption or availability."
    rows = referenced_signals(session, run.baseline_signal_ids, False, 3)
    citations = [signal_citation(item) for item in rows]
    if rows:
        answer += " Citations link to currently visible records from the stored baseline sample."
    elif not run.baseline_signal_ids:
        answer += " No baseline signal references were stored."
    else:
        answer += " The stored baseline signal references are no longer visible."
    return answer, citations


def source_context(sources: Sequence[SourceOut]) -> tuple[str, list[ChatCitation]]:
    statuses = {
        "ok": "last ingestion succeeded",
        "degraded": "ingestion degraded or data stale",
        "not_run": "ingestion has not run",
        "available": "available",
    }
    labels = [excerpt(row.title, 130) or "Unnamed source" for row in sources[:CITATION_LIMIT]]
    lines = [
        f"{label}: {statuses.get(row.status, 'status unknown')}{' (cached)' if row.cached else ''}."
        for label, row in zip(labels, sources, strict=False)
    ]
    answer = "KITE source status (not independent corroboration):\n" + "\n".join(lines)
    if len(sources) > CITATION_LIMIT:
        answer += "\nMore providers are listed in the sources catalog."
    return answer, [
        ChatCitation(label=label, url=citation_url(row.url))
        for label, row in zip(labels, sources, strict=False)
    ]


def signal_search(
    session: Session, question: ChatIn, demo: bool, raw: set[str], terms: set[str]
) -> tuple[str, list[ChatCitation]]:
    latest = bool(raw & LATEST_WORDS)
    incident = bool(raw & INCIDENT_WORDS)
    bound = CANDIDATE_LIMIT if terms else RESULT_LIMIT
    query = signal_query(demo).order_by(Signal.observed_at.desc(), Signal.id)
    if (incident or raw & {"report", "reports"}) and not terms:
        query = query.where(EVENT)
    if terms:
        exact = session.scalar(query.where(Signal.id == question.question))
        if exact:
            return signal_summary(exact, detail=True), [signal_citation(exact)]
    if not terms and not (latest or incident or raw & {"signal", "signals", "report", "reports"}):
        return (
            "Ask about a topic or place, ask for recent signals, or select a signal, brief, or simulation.",
            [],
        )
    rows = list(session.scalars(query.limit(bound + 1)))
    if not rows:
        return "No published signals are available in this scope.", []
    if terms:
        ranked: list[tuple[int, int, Signal]] = []
        for row in rows[:bound]:
            title = terms & tokens(row.title)
            context = terms & tokens(f"{row.location} {row.category} {row.source}")
            description = terms & tokens(row.description[:4000])
            coverage = len(title | context | description)
            if coverage:
                ranked.append((coverage, 5 * len(title) + 3 * len(context) + len(description), row))
        ranked.sort(key=lambda item: (item[0], 0 if latest else item[1]), reverse=True)
        scope = (
            f"the {bound:,} most recent published signals"
            if len(rows) > bound
            else "the published signals"
        )
        if not ranked:
            return f"I found no matching terms in {scope}. That does not mean nothing happened.", []
        best = ranked[0][0]
        matches = [row for coverage, _, row in ranked if coverage == best][:RESULT_LIMIT]
        partial = " (partial keyword matches)" if best < len(terms) else ""
        heading = f"{'Most recent matches' if latest else 'Closest matches'} in {scope}{partial}:"
    else:
        matches = rows[:RESULT_LIMIT]
        heading = (
            "Most recent incident-related signals:"
            if incident
            else "Most recent published signals:"
        )
    detail = len(matches) == 1 or bool(raw & {"detail", "details"})
    answer = "\n".join([heading, *(f"- {signal_summary(row, detail=detail)}" for row in matches)])
    return answer, [signal_citation(row) for row in matches]


def answer_chat(
    session: Session, payload: ChatIn, *, demo: bool, sources: Callable[[], list[SourceOut]]
) -> ChatOut:
    raw = set(words(payload.question))
    terms = tokens(payload.question)
    sections: list[str] = []
    citations: list[ChatCitation] = []

    def add(result: tuple[str, list[ChatCitation]]) -> None:
        section, refs = result
        sections.append(section)
        for ref in refs:
            if len(citations) < CITATION_LIMIT and ref not in citations:
                citations.append(ref)

    if payload.brief_id:
        add(brief_context(session, payload.brief_id, demo))
    if payload.signal_id:
        row = selected_signal(session, payload.signal_id, demo)
        add((f"Selected signal: {signal_summary(row, detail=True)}", [signal_citation(row)]))
    if payload.simulation_id:
        add(simulation_context(session, payload.simulation_id, demo, raw))
    if not sections:
        if raw & SOURCE_WORDS:
            catalog = [row for row in sources() if demo or not row.demo]
            scoped = [row for row in catalog if terms and terms <= tokens(f"{row.id} {row.title}")]
            if scoped or not terms:
                add(source_context(scoped or catalog))
        if not sections and terms & {"brief", "simulation"} and terms <= RUN_WORDS:
            sections.append("Select a stored brief or simulation before asking about its results.")
        if not sections:
            add(signal_search(session, payload, demo, raw, terms))
    if raw & {"why", "cause", "caused", "causes", "predict", "prediction", "forecast"}:
        sections.append(
            "The stored evidence does not establish a cause or predict what will happen."
        )
    suggestions = (
        []
        if payload.signal_id or payload.brief_id or payload.simulation_id
        else ["What are the latest signals?", "What sources are available?"]
    )
    return ChatOut(answer="\n\n".join(sections), citations=citations, suggestions=suggestions)
