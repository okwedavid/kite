import hashlib
import json
import re
import secrets
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from html import unescape
from urllib.parse import parse_qsl, urlsplit

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import Select, select, text, update
from sqlalchemy.orm import Session

from .analytics import EVENT
from .db import Brief, Conversation, ConversationTurn, Signal, SimulationRun, published_signal
from .intelligence_query import Intent, QueryPlan, parse_query
from .intelligence_rules import run_intelligence
from .local_news import LOCAL_NEWS_SOURCES
from .schemas import (
    BriefOut,
    ChatBlock,
    ChatCitation,
    ChatContext,
    ChatIn,
    ChatMessage,
    ChatOut,
    ChatSignalItem,
    ChatSignalsBlock,
    ConversationIn,
    ConversationOut,
    SimulationOut,
    SourceOut,
    utc,
)
from .sources import safe_url

CANDIDATE_LIMIT = 1000
RESULT_LIMIT = 4
CITATION_LIMIT = 6
RECENT_DAYS = 7
RELATED_DAYS = 3
PLACE_ALIASES = {
    "Port Harcourt": ("port harcourt", "portharcourt", "ph city", "phc"),
    "Rivers State": ("rivers state",),
    "Obio-Akpor": ("obio akpor", "obioakpor"),
    "Eleme": ("eleme",),
    "Ikwerre": ("ikwerre",),
    "Oyigbo": ("oyigbo",),
    "Okrika": ("okrika", "okirika"),
    "Bonny": ("bonny island", "bonny lga", "bonny"),
    "Ogoni": ("ogoni",),
    "Omoku": ("omoku",),
    "Ahoada": ("ahoada",),
    "Trans Amadi": ("trans amadi", "transamadi"),
    "Rumuokoro": ("rumuokoro",),
    "Rumuola": ("rumuola",),
    "Woji": ("woji",),
    "Diobu": ("diobu",),
    "Choba": ("choba",),
}
SOURCE_ALIASES = {
    "open-meteo": ("open meteo", "openmeteo"),
    "gdelt": ("gdelt doc", "gdelt"),
    "channels-tv": ("channels television", "channels tv"),
    "premium-times": ("premium times",),
    "nema": ("nema nigeria", "nema"),
    "community": ("community reports", "community report", "community"),
}
TOPIC_ALIASES = {"precipitation": "rain", "rainfall": "rain", "inundation": "flood"}
OVERVIEW_WORDS = {
    "overview",
    "roundup",
    "briefing",
    "summary",
    "summarize",
    "situation",
    "snapshot",
}
COMPARE_WORDS = {"compare", "comparison", "versus", "vs", "corroborate", "corroboration"}
RELATED_WORDS = {"related", "similar"}
MONTHS = (
    "january february march april may june july august september october november december".split()
)
MONTH_PATTERN = "|".join(month if len(month) == 3 else f"{month}|{month[:3]}" for month in MONTHS)
DAY = rf"(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}|(?:{MONTH_PATTERN})\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{MONTH_PATTERN})\s+\d{{4}})"
DAY_RANGE = re.compile(
    rf"\b(?:between\s+|from\s+)?({DAY})\s*(?:and\b|to\b|through\b|until\b|[–—]|(?<=\s)-(?=\s)|\.\.)\s*({DAY})\b",
    re.I,
)
ONE_DAY = re.compile(rf"\b(?:(since|after|before|until|through|on|from)\s+)?({DAY})\b", re.I)
RELATIVE_TIME = re.compile(r"\b(?:last|past)\s+(\d{1,5})\s+(hours?|days?|weeks?)\b", re.I)
CALENDAR_TIME = re.compile(r"\b(today|yesterday|this week|last week|this month|last month)\b", re.I)
DATE_HELP = "Use a valid date (YYYY-MM-DD), a date range, or a window such as ‘last 7 days’."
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
    return TOPIC_ALIASES.get(word, word)


def tokens(value: str) -> set[str]:
    return {root(word) for word in words(value) if word not in STOP}


@dataclass(frozen=True)
class TimeWindow:
    start: datetime | None = None
    end: datetime | None = None
    label: str = ""


def day_start(value: str) -> datetime:
    parts = words(value)
    if parts[0].isdigit() and len(parts[0]) == 4:
        year, month, day = map(int, parts)
    else:
        if parts[0].isdigit():
            parts[0], parts[1] = parts[1], parts[0]
        month = next(i for i, name in enumerate(MONTHS, 1) if name[:3] == parts[0][:3])
        day, year = map(int, parts[1:])
    return datetime(year, month, day, tzinfo=UTC)


def parse_time(question: str, now: datetime) -> tuple[str, TimeWindow]:
    day = timedelta(days=1)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for pattern in (DAY_RANGE, ONE_DAY, RELATIVE_TIME, CALENDAR_TIME):
        match = pattern.search(question)
        if not match:
            continue
        remaining = question[: match.start()] + " " + question[match.end() :]
        if any(other.search(remaining) for other in (ONE_DAY, RELATIVE_TIME, CALENDAR_TIME)):
            raise ValueError(DATE_HELP)
        parts = match.groups()
        label = match[0].casefold()
        if pattern is DAY_RANGE:
            start, end = map(day_start, parts)
            if start > end:
                raise ValueError(DATE_HELP)
            window = TimeWindow(start, end + day, f"{start:%Y-%m-%d} through {end:%Y-%m-%d} (UTC)")
        elif pattern is ONE_DAY:
            op, value = parts
            start = day_start(value)
            date = f"{start:%Y-%m-%d} (UTC)"
            if re.search(r"\bbetween\s*$", question[: match.start()], re.I) or re.match(
                r"\s*(?:to|and|through|until)\s+\d", question[match.end() :], re.I
            ):
                raise ValueError(DATE_HELP)
            match (op or "").casefold():
                case "since" | "from":
                    window = TimeWindow(start, now, f"since {date}")
                case "after":
                    window = TimeWindow(start + day, now, f"after {date}")
                case "before":
                    window = TimeWindow(end=start, label=f"before {date}")
                case "until" | "through":
                    window = TimeWindow(end=start + day, label=f"through {date}")
                case _:
                    window = TimeWindow(start, start + day, date)
        elif pattern is RELATIVE_TIME:
            unit = parts[1].casefold().rstrip("s")
            hours = int(parts[0]) * {"hour": 1, "day": 24, "week": 168}[unit]
            if not 0 < hours <= 366 * 24:
                raise ValueError("Relative windows must be between 1 hour and 366 days.")
            window = TimeWindow(now - timedelta(hours=hours), now, label)
        else:
            monday = today - timedelta(days=today.weekday())
            month = today.replace(day=1)
            window = {
                "today": TimeWindow(today, now, "today (UTC)"),
                "yesterday": TimeWindow(today - day, today, "yesterday (UTC)"),
                "this week": TimeWindow(monday, now, "this week (UTC)"),
                "last week": TimeWindow(monday - 7 * day, monday, "last week (UTC)"),
                "this month": TimeWindow(month, now, "this month (UTC)"),
                "last month": TimeWindow((month - day).replace(day=1), month, "last month (UTC)"),
            }[label]
        return remaining, window
    return question, TimeWindow()


def split_aliases(text: str, aliases: dict[str, tuple[str, ...]]) -> tuple[str, set[str]]:
    found: set[str] = set()
    for label, names in aliases.items():
        text, count = re.subn(r"\b(?:" + "|".join(names) + r")\b", " ", text)
        if count:
            found.add(label)
    return text, found


def normalize_places(value: str, *, location_field: bool = False) -> str:
    value = re.sub(r"\bPH\b", "Port Harcourt", value)
    value = re.sub(r"\b(in|near|around|across) Rivers\b(?! [Ss]tate)", r"\1 Rivers State", value)
    normalized = " ".join(words(value))
    normalized = re.sub(r"\b(in|near|around|for|across) ph\b", r"\1 port harcourt", normalized)
    if location_field:
        return {"ph": "port harcourt", "rivers": "rivers state"}.get(normalized, normalized)
    return normalized


def places_for(row: Signal) -> set[str]:
    _, found = split_aliases(normalize_places(row.location, location_field=True), PLACE_ALIASES)
    _, mentioned = split_aliases(normalize_places(row.title), PLACE_ALIASES)
    return found | mentioned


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


def signals_block(title: str, rows: Sequence[Signal]) -> ChatSignalsBlock:
    items: list[ChatSignalItem] = []
    for row in rows:
        ref = signal_citation(row)
        item = ChatSignalItem(
            id=row.id,
            title=ref.label,
            observed_at=utc(row.observed_at),
            status=row.status,
            category=row.category,
        )
        if location := excerpt(row.location, 160):
            item["location"] = location
        if source := excerpt(row.source, 50):
            item["source"] = source
        if ref.url:
            item["source_url"] = ref.url
        items.append(item)
    return ChatSignalsBlock(type="signals", title=title, items=items)


def signal_summary(row: Signal, *, detail: bool = False, source_time: bool = False) -> str:
    location = excerpt(row.location, 90) or "location not provided"
    source = excerpt(row.source, 50) or "an unspecified source"
    status = {"VERIFIED": "verified in KITE", "UNVERIFIED": "unverified"}.get(
        row.status, "verification unknown"
    )
    lane = "Synthetic demo, not a real event: " if row.demo else ""
    model = " (weather model context, not an incident report)" if row.source == "open-meteo" else ""
    observed = utc(row.observed_at).strftime("%Y-%m-%d %H:%M UTC")
    time_label = "observed time"
    if source_time:
        time_label = {
            "gdelt": "headline seen",
            "open-meteo": "model time",
            **dict.fromkeys(LOCAL_NEWS_SOURCES, "published"),
        }.get(row.source, "stored time")
    summary = (
        f"{lane}“{signal_title(row)}” — {location}; {time_label} {observed}; "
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


def source_host(row: Signal) -> str:
    url = citation_url(row.source_url)
    return (urlsplit(url).hostname or "").removeprefix("www.") if url else ""


def source_key(row: Signal) -> tuple[bool, str]:
    host = source_host(row) if row.source == "gdelt" or row.source in LOCAL_NEWS_SOURCES else ""
    return row.demo, host or row.source


def story_key(row: Signal) -> tuple[str, str, tuple[tuple[str, str], ...]] | None:
    url = citation_url(row.source_url)
    if not url or row.source == "open-meteo":
        return None
    parsed = urlsplit(url)
    params = tuple(
        sorted(
            (key, value)
            for key, value in parse_qsl(parsed.query)
            if not key.casefold().startswith("utm_") and key.casefold() not in {"fbclid", "gclid"}
        )
    )
    return parsed.netloc.casefold().removeprefix("www."), parsed.path.rstrip("/"), params


def duplicate_story(row: Signal, other: Signal) -> bool:
    if row.id == other.id:
        return True
    if row.demo != other.demo:
        return False
    if (key := story_key(row)) and key == story_key(other):
        return True
    if {row.source, other.source} & {"open-meteo", "community", "synthetic"}:
        return False
    title = words(excerpt(row.title, 300))
    return (
        len(tokens(row.title)) >= 3
        and title == words(excerpt(other.title, 300))
        and abs(utc(row.observed_at) - utc(other.observed_at)) <= timedelta(days=2)
        and (
            bool(places_for(row) & places_for(other))
            or words(row.location) == words(other.location)
        )
    )


PLACE_TERMS = frozenset(
    token for names in PLACE_ALIASES.values() for name in names for token in tokens(name)
)


def headline_topics(row: Signal) -> set[str]:
    return tokens(excerpt(row.title, 300)) - PLACE_TERMS


def display_rows(rows: Sequence[Signal], *, compare: bool = False) -> list[Signal]:
    distinct: list[Signal] = []
    repeated: list[Signal] = []
    seen: set[tuple[bool, str]] = set()
    for row in rows:
        if any(duplicate_story(row, other) for other in (*distinct, *repeated)):
            continue
        key = source_key(row)
        if compare and key in seen:
            if len(repeated) < RESULT_LIMIT:
                repeated.append(row)
        else:
            distinct.append(row)
            seen.add(key)
            if len(distinct) == RESULT_LIMIT:
                break
    return (distinct + repeated)[:RESULT_LIMIT]


def evidence_label(row: Signal) -> str:
    if row.demo:
        return "synthetic demo record"
    if row.source == "open-meteo":
        return "weather model estimate"
    if row.source == "community":
        return "reviewed community submission"
    if row.source == "nema":
        return "agency publication"
    if row.source == "gdelt":
        return "news headline indexed by GDELT"
    if row.source in LOCAL_NEWS_SOURCES:
        return "publisher report"
    return "stored signal"


def weather_value(row: Signal) -> str:
    rain = row.provenance.get("rainfall_mm")
    if (
        row.demo
        or row.source != "open-meteo"
        or not isinstance(rain, (int, float))
        or isinstance(rain, bool)
        or not 0 <= rain < float("inf")
    ):
        return ""
    interval = row.provenance.get("interval_seconds")
    period = (
        f"{interval}-second model interval"
        if type(interval) is int and interval > 0
        else "stored model interval"
    )
    return f" Estimated precipitation: {rain:g} mm for the {period}."


def evidence_notices(rows: Sequence[Signal]) -> list[str]:
    live = {row.source for row in rows if not row.demo}
    notices: list[str] = []
    if "open-meteo" in live:
        notices.append(
            "Open-Meteo is model context, not a station measurement or evidence of flooding or disruption."
        )
    if "gdelt" in live:
        notices.append(
            "GDELT records when a headline was seen; its area query does not verify the event’s time or location."
        )
    if live & LOCAL_NEWS_SOURCES.keys():
        notices.append(
            "Feed timestamps are publication times, and area mentions do not geolocate an incident."
        )
    if "nema" in live:
        notices.append("A stored NEMA publication is not necessarily a live alert.")
    if "community" in live:
        notices.append("KITE review is not independent corroboration of a community submission.")
    if any(row.demo for row in rows):
        notices.append(
            "Synthetic demo records are fictional and do not support claims about live conditions."
        )
    return notices


NEWS_METADATA = {
    "news headline matched the area query; event location and time are not verified.",
    "official agency publication matched the monitoring area; this is not a live alert.",
    "publisher report matched the monitoring area; the reported event is unverified.",
}
LATEST_THEMES = {
    "flooding and drainage": tokens("flood drainage rain erosion waterlogging"),
    "transport and road access": tokens("road traffic bridge bus transit rail highway"),
    "public safety": tokens("police fire explosion arrest kidnapping rescue security"),
    "health": tokens("hospital clinic cholera vaccination malaria health"),
    "public services": tokens("electricity outage power water sanitation school"),
    "government and elections": tokens("governor election assembly cabinet council court budget"),
    "trade and logistics": tokens("cargo shipping customs logistics terminal refinery"),
}


def stored_excerpt(row: Signal) -> str:
    description = excerpt(row.description, 160)
    if description.casefold() in NEWS_METADATA or words(description) == words(
        excerpt(row.title, 160)
    ):
        return ""
    return description


def latest_source_label(row: Signal) -> str:
    if row.source in LOCAL_NEWS_SOURCES:
        return LOCAL_NEWS_SOURCES[row.source][0]
    if row.source == "gdelt":
        host = excerpt(source_host(row), 60)
        return f"{host} via GDELT" if host else "GDELT"
    if row.source == "community":
        return "reviewed community submission"
    return excerpt(row.source, 50) or "unspecified source"


def latest_summary(rows: Sequence[Signal]) -> str:
    live = [row for row in rows if not row.demo]
    if not live:
        return (
            "**Summary:** Only synthetic records are shown; they say nothing about live conditions."
        )

    reports = [row for row in live if row.source != "open-meteo"]
    themes: dict[str, dict[tuple[bool, str], str]] = {}
    details: list[str] = []
    for row in reports:
        description = stored_excerpt(row)
        label = latest_source_label(row)
        terms = headline_topics(row) | tokens(description)
        for theme, keywords in LATEST_THEMES.items():
            if terms & keywords:
                themes.setdefault(theme, {}).setdefault(source_key(row), label)
        if description and len(details) < 2:
            details.append(f"{label}: “{description}”")

    parts: list[str] = []
    if themes:
        ranked_themes = sorted(themes, key=lambda theme: -len(themes[theme]))[:3]
        mentions = "; ".join(
            f"{theme} ({', '.join(themes[theme].values())})" for theme in ranked_themes
        )
        parts.append(f"Reported topics include {mentions}.")
    elif reports:
        parts.append("The stored reports do not show a clear theme to summarize.")
    if model := next((row for row in live if row.source == "open-meteo"), None):
        prefix = "Separately, " if reports else ""
        parts.append(f"{prefix}Open-Meteo provides weather model context.{weather_value(model)}")
    if reports:
        unverified = sum(row.status == "UNVERIFIED" for row in reports)
        if unverified == len(reports):
            parts.append("The reports shown are unverified.")
        elif unverified:
            parts.append(f"KITE marks {unverified} of the {len(reports)} reports as unverified.")
        if any(row.source == "gdelt" or row.source in LOCAL_NEWS_SOURCES for row in reports):
            parts.append(
                "News and agency coverage here uses stored headlines and any available excerpts, not full articles."
            )
        if len({source_key(row) for row in reports}) > 1:
            parts.append("These records do not independently confirm a shared incident.")
    if details:
        parts.append(f"Stored excerpts: {'; '.join(details)}")
    return "**Summary:** " + " ".join(parts)


@dataclass
class SearchResult:
    text: str
    rows: list[Signal] = field(default_factory=list)
    title: str = "Matching signals"
    notices: list[str] = field(default_factory=list)
    narrative: bool = False
    summary: str = ""

    def answer(self) -> str:
        return "\n\n".join(part for part in [self.text, self.summary, *self.notices] if part)

    def blocks(self) -> list[ChatBlock]:
        blocks: list[ChatBlock] = []
        if self.narrative or (self.notices and not self.rows):
            blocks.append({"type": "markdown", "text": self.text})
        if self.rows:
            blocks.append(signals_block(self.title, self.rows))
        if self.summary:
            blocks.append({"type": "markdown", "text": self.summary})
        blocks.extend({"type": "notice", "text": notice} for notice in self.notices)
        return blocks


def evidence_result(
    rows: list[Signal], title: str, *, scope: str = "", compare: bool = False
) -> SearchResult:
    if not rows:
        where = f" {scope}" if scope else " in the referenced evidence"
        return SearchResult(
            f"No matching published signals{where}. Missing records are not an all-clear.",
            title=title,
            narrative=True,
        )
    live = [row for row in rows if not row.demo]
    lead = next((row for row in live if row.source != "open-meteo"), rows[0])
    if compare:
        kinds = {source_key(row) for row in live}
        opening = (
            f"The records shown include {len(kinds)} distinct live source groups. "
            "They do not establish agreement, contradiction, or independent corroboration."
            if len(kinds) > 1
            else "There are not enough distinct live source groups shown for a cross-source comparison."
        )
        if scope:
            opening += f" Search scope: {scope}."
        shared = set().union(
            *(
                headline_topics(row) & headline_topics(other)
                for index, row in enumerate(live)
                for other in live[:index]
                if source_key(row) != source_key(other)
                and row.source != "open-meteo"
                and other.source != "open-meteo"
            )
        )
        if shared:
            terms = ", ".join(sorted(shared)[:5])
            opening += f" Headlines from different source groups share these search terms: {terms}. Wording overlap does not show they describe the same incident."
        if any(row.source == "open-meteo" for row in live) and any(
            row.source != "open-meteo" for row in live
        ):
            opening += " The weather estimate describes a model interval; other records do not validate that estimate or tie it to reported impacts."
    else:
        opening = (
            f"{scope[:1].upper() + scope[1:] + ', KITE' if scope else 'KITE'} shows {len(rows)} matching "
            f"{'record' if len(rows) == 1 else 'records'} ({len(live)} live, {len(rows) - len(live)} synthetic). "
            f"The lead item is a {evidence_label(lead)}: “{signal_title(lead)}”. "
            "These are stored records, not a count of incidents or a live assessment."
        )
    lines = [
        f"- **{evidence_label(row).capitalize()}** — {signal_summary(row, detail=True)}{weather_value(row)}"
        for row in rows
    ]
    notices = evidence_notices(rows)
    notices.append(
        "Coverage can be incomplete or delayed; check KITE’s source status before drawing conclusions."
    )
    return SearchResult("\n\n".join([opening, "\n".join(lines)]), rows, title, notices, True)


def signal_search(session: Session, question: str, demo: bool, raw: set[str]) -> SearchResult:
    latest = bool(raw & LATEST_WORDS)
    overview_phrase = r"\bwhat (?:is|s) (?:happening|going on)\b"
    overview = bool(raw & OVERVIEW_WORDS) or bool(
        re.search(overview_phrase, " ".join(words(question)))
    )
    compare = bool(raw & COMPARE_WORDS)
    incident = bool(raw & INCIDENT_WORDS)
    query = signal_query(demo).order_by(Signal.observed_at.desc(), Signal.id)
    if len(question) <= 80 and (exact := session.scalar(query.where(Signal.id == question))):
        return SearchResult(signal_summary(exact, detail=True), [exact], "Matching signals")
    now = datetime.now(UTC)
    try:
        remaining, window = parse_time(question, now)
    except (ValueError, OverflowError) as exc:
        message = str(exc)
        return SearchResult(
            message if message.startswith("Relative windows") else DATE_HELP, narrative=True
        )
    remaining = re.sub(overview_phrase, " ", normalize_places(remaining))
    remaining, places = split_aliases(remaining, PLACE_ALIASES)
    remaining, providers = split_aliases(remaining, SOURCE_ALIASES)
    terms = tokens(remaining) - (
        OVERVIEW_WORDS
        | COMPARE_WORDS
        | RELATED_WORDS
        | {
            "s",
            "across",
            "against",
            "between",
            "today",
            "happening",
            "compare",
            "comparison",
            "there",
            "area",
            "predict",
            "prediction",
            "forecast",
        }
    )
    if compare:
        terms -= {
            "different",
            "multiple",
            "distinct",
            "independent",
            "separate",
            "publisher",
            "publication",
        }
    if not (terms or places or providers or window.label or latest or overview):
        if compare or raw & RELATED_WORDS:
            return SearchResult(
                "Select a signal or name a topic, place, or time window to find comparable records."
            )
    if (latest or overview) and not window.label:
        window = TimeWindow(now - timedelta(days=RECENT_DAYS), now, f"the last {RECENT_DAYS} days")
    if window.start is not None:
        query = query.where(Signal.observed_at >= window.start)
    if window.end is not None:
        query = query.where(Signal.observed_at < window.end)
    if providers:
        query = query.where(Signal.source.in_(providers))
    elif (
        not terms
        and not compare
        and ((incident and not overview) or raw & {"incident", "incidents", "report", "reports"})
    ):
        query = query.where(EVENT)
    title = (
        "Source comparison"
        if compare
        else "Overview signals"
        if overview
        else "Latest published signals"
        if latest
        else "Matching signals"
    )
    if not (
        terms
        or places
        or providers
        or window.label
        or compare
        or incident
        or raw & {"signal", "signals", "report", "reports"}
    ):
        return SearchResult(
            "Ask about a topic or place, ask for recent signals, or select a signal, brief, or simulation."
        )
    candidates = list(session.scalars(query.limit(CANDIDATE_LIMIT + 1)))
    scope = f"for {' or '.join(sorted(places))}" if places else ""
    if window.label:
        scope = f"{scope} ({window.label}, UTC)".strip() if scope else f"for {window.label} (UTC)"
    bound_notice = (
        f"Only the {CANDIDATE_LIMIT:,} newest candidates in the search window were checked."
    )
    notices = [bound_notice] if len(candidates) > CANDIDATE_LIMIT else []
    ranked: list[tuple[int, int, Signal]] = []
    for row in candidates[:CANDIDATE_LIMIT]:
        row_places = places_for(row) if places else set()
        if places and not (places & row_places or ("Rivers State" in places and row_places)):
            continue
        in_title = terms & tokens(excerpt(row.title, 300))
        in_context = terms & tokens(f"{excerpt(row.location, 160)} {row.category} {row.source}")
        in_description = terms & tokens(excerpt(row.description, 4000))
        coverage = len(in_title | in_context | in_description)
        if coverage or not terms:
            ranked.append(
                (coverage, 5 * len(in_title) + 3 * len(in_context) + len(in_description), row)
            )
    ranked.sort(key=lambda item: (item[0], 0 if latest else item[1]), reverse=True)
    if not ranked:
        message = (
            "I found no matching terms"
            if candidates and terms
            else "No published signals are available"
        )
        return SearchResult(
            f"{message} {scope or 'in this scope'}. That does not mean nothing happened.",
            notices=notices,
            narrative=overview or compare,
        )
    best = ranked[0][0]
    matches = [
        row for coverage, _, row in ranked if coverage == best or (compare and len(providers) > 1)
    ]
    diversify = latest and not overview and not terms and not providers
    rows = display_rows(matches, compare=compare or diversify)
    if diversify and not compare:
        shown = {row.id for row in rows}
        rows = [row for row in matches if row.id in shown]
    perfect_ids = {row.id for coverage, _, row in ranked if coverage == len(terms)}
    if any(row.id not in perfect_ids for row in rows):
        notices.append("These results match only some of your search terms.")
    if compare or overview:
        result = evidence_result(rows, title, scope=scope, compare=compare)
        result.notices[:0] = notices
        return result
    detail = not latest and (len(rows) == 1 or bool(raw & {"detail", "details"}))
    heading = (
        "Most recent incident-related signals"
        if incident and not terms and not providers
        else title
    )
    heading += (
        (f" {scope}" if scope else "")
        + (" (partial keyword matches)" if best < len(terms) else "")
        + ":"
    )
    lines = [
        f"- {signal_summary(row, detail=detail, source_time=bool(window.label))}" for row in rows
    ]
    if latest:
        notices.extend(evidence_notices(rows))
    return SearchResult(
        "\n".join([heading, *lines]),
        rows,
        title,
        notices,
        summary=latest_summary(rows) if latest else "",
    )


def related_signals(session: Session, anchor: Signal, demo: bool) -> list[Signal]:
    observed = utc(anchor.observed_at)
    window = timedelta(days=RELATED_DAYS)
    candidates = session.scalars(
        signal_query(demo)
        .where(
            Signal.demo == anchor.demo,
            Signal.id != anchor.id,
            Signal.observed_at >= observed - window,
            Signal.observed_at <= observed + window,
        )
        .order_by(Signal.observed_at.desc(), Signal.id)
        .limit(CANDIDATE_LIMIT)
    )
    title = headline_topics(anchor)
    places = places_for(anchor)
    ranked: list[tuple[int, timedelta, Signal]] = []
    for row in candidates:
        same_place = bool(places & places_for(row)) or (
            bool(words(anchor.location)) and words(anchor.location) == words(row.location)
        )
        if not same_place or duplicate_story(anchor, row):
            continue
        overlap = title & headline_topics(row)
        distance = abs(utc(row.observed_at) - observed)
        if len(overlap) >= 2 or (
            overlap and row.category == anchor.category and anchor.category != "other"
        ):
            ranked.append((len(overlap), distance, row))
        elif (
            row.source == "open-meteo"
            and title & {"flood", "rain"}
            and distance <= timedelta(hours=24)
        ):
            ranked.append((0, distance, row))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [row for _, _, row in ranked]


def answer_chat(
    session: Session,
    payload: ChatIn,
    *,
    demo: bool,
    sources: Callable[[], list[SourceOut]],
    prior_signal_ids: Sequence[str] = (),
    search_question: str | None = None,
    plan: QueryPlan | None = None,
    now: datetime | None = None,
) -> ChatOut:
    now = now or datetime.now(UTC)
    question = search_question or payload.question
    if not (chat_context(payload) or prior_signal_ids):
        if len(question) <= 80 and re.fullmatch(r"[\w.-]+", question):
            direct = session.scalar(signal_query(demo).where(Signal.id == question))
            if direct is not None:
                return ChatOut(
                    answer=signal_summary(direct, detail=True),
                    citations=[signal_citation(direct)],
                    blocks=[signals_block("Matching signal", [direct])],
                    suggestions=["Find related signals", "Compare sources for this signal"],
                )
        query_plan = plan or parse_query(question, now)
        analytical = run_intelligence(session, query_plan, demo=demo, now=now)
        if analytical is not None:
            return analytical
    raw = set(words(question))
    terms = tokens(question)
    sections: list[str] = []
    citations: list[ChatCitation] = []
    blocks: list[ChatBlock] = []
    matched: list[Signal] = []

    def add(result: tuple[str, list[ChatCitation]]) -> None:
        section, refs = result
        sections.append(section)
        for ref in refs:
            if len(citations) < CITATION_LIMIT and ref not in citations:
                citations.append(ref)

    def add_search(result: SearchResult) -> None:
        nonlocal matched
        matched = result.rows
        add((result.answer(), [signal_citation(row) for row in matched]))
        blocks.extend(result.blocks())

    compare = bool(raw & COMPARE_WORDS)
    related = bool(raw & RELATED_WORDS)
    limitations = bool(raw & {"limitations", "caveats"})
    if payload.brief_id:
        add(brief_context(session, payload.brief_id, demo))
    if payload.signal_id:
        row = selected_signal(session, payload.signal_id, demo)
        if (
            not payload.brief_id
            and not payload.simulation_id
            and (compare or related or limitations)
        ):
            neighbors = related_signals(session, row, demo) if compare or related else []
            title = (
                "Source comparison"
                if compare
                else "Related signals"
                if related
                else "Evidence limitations"
            )
            result = evidence_result(
                display_rows([row, *neighbors], compare=compare), title, compare=compare
            )
            if compare or related:
                result.notices.insert(
                    0,
                    "Related records are selected by place labels, topic overlap and stored timestamps. Proximity in time or place does not establish a shared incident.",
                )
                if not neighbors:
                    result.notices.insert(
                        0,
                        "No additional related records were found in the bounded search around this signal.",
                    )
            add_search(result)
        else:
            add((f"Selected signal: {signal_summary(row, detail=True)}", [signal_citation(row)]))
    if payload.simulation_id:
        add(simulation_context(session, payload.simulation_id, demo, raw))
    if not sections and prior_signal_ids:
        rows = referenced_signals(session, prior_signal_ids, demo, RESULT_LIMIT)
        title = (
            "Source comparison"
            if compare
            else "Evidence limitations"
            if limitations
            else "Previous evidence"
        )
        result = evidence_result(rows, title, compare=compare)
        if related:
            result.notices.insert(0, "Select one signal to look for related records around it.")
        add_search(result)
    if not sections:
        latest_records = bool(
            raw & LATEST_WORDS
            and raw & (INCIDENT_WORDS | {"signal", "signals", "report", "reports"})
        )
        if raw & SOURCE_WORDS and not (compare or related or limitations or latest_records):
            catalog = [row for row in sources() if demo or not row.demo]
            remainder, aliases = split_aliases(" ".join(words(question)), SOURCE_ALIASES)
            scoped = [
                row
                for row in catalog
                if terms
                and (
                    terms <= tokens(f"{row.id} {row.title}")
                    or (row.id in aliases and not tokens(remainder))
                )
            ]
            if scoped or not terms:
                add(source_context(scoped or catalog))
        if not sections and terms & {"brief", "simulation"} and terms <= RUN_WORDS:
            sections.append("Select a stored brief or simulation before asking about its results.")
        if not sections:
            add_search(signal_search(session, question, demo, raw))
    if raw & {"why", "cause", "caused", "causes", "predict", "prediction", "forecast"}:
        caveat = "The stored evidence does not establish a cause or predict what will happen."
        sections.append(caveat)
        if blocks:
            blocks.append({"type": "notice", "text": caveat})
    if payload.brief_id or payload.simulation_id:
        suggestions: list[str] = []
    elif payload.signal_id or len(matched) == 1:
        suggestions = [
            "Find related signals",
            "Compare sources for this signal",
            "What are the evidence limitations?",
        ]
    elif matched:
        suggestions = [
            "Compare these sources",
            "Tell me more about these signals",
            "What are the evidence limitations?",
        ]
    else:
        suggestions = ["What are the latest signals?", "What sources are available?"]
    return ChatOut(
        answer="\n\n".join(sections), citations=citations, suggestions=suggestions, blocks=blocks
    )


HISTORY_LIMIT = 40
DELTA_SIZE = 120
FOLLOW_UP = re.compile(
    r"(?:(?:please )?(?:tell me more|(?:more )?details|explain)"
    r"(?: (?:about )?(?:this|that|it|the signal|the brief|the simulation))?"
    r"|(?:what|which) (?:is|are|was|were) (?:its|the) "
    r"(?:source|sources|status|location|evidence|assumptions|inputs)"
    r"|(?:what happened|what caused this|what does (?:this|that|it) mean)"
    r"|(?:find|show|list) (?:me )?related (?:signals|reports)"
    r"|compare (?:these sources|(?:the )?sources(?: for this signal)?)"
    r"|(?:tell me more about|details (?:on|about)) (?:these|those) (?:signals|reports)"
    r"|what are (?:the )?(?:evidence limitations|limitations of (?:this|that|the) evidence))"
)


def conversation_key(authorization: str | None, admin_token: str) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if (
        scheme.lower() != "bearer"
        or not re.fullmatch(r"[0-9a-f]{64}", token)
        or secrets.compare_digest(token.encode(), admin_token.encode())
    ):
        raise HTTPException(
            401, "Invalid conversation credentials", headers={"WWW-Authenticate": "Bearer"}
        )
    return hashlib.sha256(bytes.fromhex(token)).hexdigest()


def history_query(key: str, demo: bool) -> Select[ConversationTurn]:
    query = select(ConversationTurn).where(
        ConversationTurn.token_hash == key, ConversationTurn.message.is_not(None)
    )
    if not demo:
        query = query.where(ConversationTurn.demo.is_(False))
    return query.order_by(ConversationTurn.sequence.desc())


def conversation_history(session: Session, key: str, *, demo: bool) -> ConversationOut:
    rows = list(session.scalars(history_query(key, demo).limit(HISTORY_LIMIT)))
    return ConversationOut(
        messages=[ChatMessage.model_validate(row.message) for row in reversed(rows)]
    )


def chat_context(payload: ChatIn) -> ChatContext:
    context = ChatContext()
    if payload.signal_id:
        context["signal_id"] = payload.signal_id
    if payload.brief_id:
        context["brief_id"] = payload.brief_id
    if payload.simulation_id:
        context["simulation_id"] = payload.simulation_id
    return context


def chat_message(identifier: str, payload: ChatIn, reply: ChatOut) -> ChatMessage:
    return ChatMessage(
        id=identifier,
        question=payload.question,
        reply=reply,
        created_at=datetime.now(UTC),
        context=chat_context(payload),
    )


def inherited_context(
    session: Session, key: str, question: str, demo: bool
) -> tuple[ChatContext, list[str], str | None]:
    follow_up = bool(FOLLOW_UP.fullmatch(" ".join(words(question))))
    now = datetime.now(UTC)
    try:
        remainder, window = parse_time(question, now)
    except (ValueError, OverflowError):
        remainder, window = question, TimeWindow()
    temporal = bool(window.label) and " ".join(words(remainder)) in {
        "",
        "what about",
        "how about",
        "and",
    }
    if not (follow_up or temporal):
        return ChatContext(), [], None
    previous = session.scalar(history_query(key, demo).limit(1))
    if previous is None:
        return ChatContext(), [], None
    message = ChatMessage.model_validate(previous.message)
    ids = list(dict.fromkeys(ref.signal_id for ref in message.reply.citations if ref.signal_id))
    if temporal:
        if (
            ids
            and not message.context
            and not FOLLOW_UP.fullmatch(" ".join(words(message.question)))
            and message.question not in ids
        ):
            try:
                topic, _ = parse_time(message.question, now)
            except (ValueError, OverflowError):
                return ChatContext(), [], None
            return ChatContext(), [], f"{topic} {question}"
        return ChatContext(), [], None
    if message.context:
        return message.context, [], None
    if len(ids) == 1:
        return ChatContext(signal_id=ids[0]), [], None
    return ChatContext(), ids, None


def persist_conversation_turn(
    session: Session,
    key: str,
    payload: ConversationIn,
    *,
    demo: bool,
    sources: Callable[[], list[SourceOut]],
) -> ChatMessage:
    signature = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
    session.execute(text("BEGIN IMMEDIATE"))
    existing = session.scalar(
        select(ConversationTurn).where(
            ConversationTurn.token_hash == key, ConversationTurn.client_id == payload.id
        )
    )
    if existing is not None:
        if (
            existing.demo
            and not demo
            or existing.request_hash != signature
            or existing.message is None
        ):
            raise HTTPException(409, "Message ID is already used and cannot be replayed")
        return ChatMessage.model_validate(existing.message)

    requested = ChatIn(question=payload.question, **chat_context(payload))
    now = datetime.now(UTC)
    previous_plan = None
    previous = session.scalar(history_query(key, demo).limit(1))
    if previous is not None and isinstance(previous.message, dict):
        stored_plan = previous.message.get("_intelligence")
        if isinstance(stored_plan, dict):
            try:
                previous_plan = QueryPlan.from_dict(stored_plan)
            except (TypeError, ValueError, OverflowError):
                pass
    plan = parse_query(requested.question, now, previous_plan)
    effective = requested
    prior_signal_ids: list[str] = []
    search_question = None
    if not chat_context(requested):
        context, prior_signal_ids, search_question = inherited_context(
            session, key, requested.question, demo
        )
        if (
            plan.intent not in {Intent.SEARCH, Intent.RELATED, Intent.CONFLICT}
            or plan.category
            or plan.status
        ):
            context, prior_signal_ids, search_question = ChatContext(), [], None
        if context:
            effective = ChatIn(question=requested.question, **context)
    try:
        reply = answer_chat(
            session,
            effective,
            demo=demo,
            sources=sources,
            prior_signal_ids=prior_signal_ids,
            search_question=search_question,
            plan=plan if not search_question else None,
            now=now,
        )
    except HTTPException as exc:
        if effective is requested or exc.status_code not in {404, 409}:
            raise
        effective = requested
        reply = answer_chat(session, effective, demo=demo, sources=sources)

    message = chat_message(payload.id, effective, reply)
    if session.get(Conversation, key) is None:
        session.add(Conversation(token_hash=key))
        session.flush()
    session.add(
        ConversationTurn(
            token_hash=key,
            client_id=payload.id,
            request_hash=signature,
            demo=demo,
            message={**message.model_dump(mode="json"), "_intelligence": plan.to_dict()},
        )
    )
    session.flush()
    retained = history_query(key, True).with_only_columns(ConversationTurn.sequence)
    expired = retained.limit(-1).offset(HISTORY_LIMIT)
    session.execute(
        update(ConversationTurn)
        .where(ConversationTurn.sequence.in_(expired))
        .values(message=None, request_hash=None)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return message


def chat_stream(
    *, message: ChatMessage | None = None, error: str = "Chat is unavailable"
) -> StreamingResponse:
    def events() -> Iterator[str]:
        if message is None:
            yield json.dumps({"type": "error", "message": error}) + "\n"
            return
        answer = message.reply.answer
        for offset in range(0, len(answer), DELTA_SIZE):
            yield json.dumps({"type": "delta", "text": answer[offset : offset + DELTA_SIZE]}) + "\n"
        yield json.dumps({"type": "complete", "message": message.model_dump(mode="json")}) + "\n"

    return StreamingResponse(
        events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )
