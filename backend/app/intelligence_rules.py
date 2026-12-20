import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import combinations
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Report, Signal, published_signal
from .intelligence_query import Intent, Period, QueryPlan
from .local_news import LOCAL_NEWS_SOURCES
from .schemas import ChatBlock, ChatCitation, ChatOut, utc
from .sources import safe_url

CANDIDATE_LIMIT = 1000
PAIR_CANDIDATE_LIMIT = 150
GROUP_LIMIT = 12
CITATION_LIMIT = 6
DEFAULT_WINDOW = timedelta(days=7)
NEARBY = timedelta(days=2)
NEWS = frozenset(LOCAL_NEWS_SOURCES) | {"gdelt"}
PUBLICATION_BASIS = "RSS publication date, not incident time"
REPORT_NOTICE = (
    "Counts describe stored records after conservative deduplication, not unique incidents, "
    "coverage rates, or live conditions. No matching records does not mean nothing happened."
)
TIME_NOTICE = (
    "Uses the stored signal timestamp, which can be a feed publication date, a headline seen "
    "date, a submitted observation, or a model time—not necessarily the time of an event. "
    "Locations are stored area labels, not verified incident locations."
)
PUBLICATION_NOTICE = (
    "Uses only local-feed records with known publication-time provenance. Other sources are "
    "not counted on this basis; publication date and stored area do not verify event time or location."
)
SYNTHETIC_NOTICE = (
    "Synthetic demo records are fictional and are counted separately from live-source records."
)
PLACES = {
    "ph": "Port Harcourt",
    "phc": "Port Harcourt",
    "ph city": "Port Harcourt",
    "portharcourt": "Port Harcourt",
    "port harcourt": "Port Harcourt",
    "rivers": "Rivers State",
    "rivers state": "Rivers State",
    "obioakpor": "Obio-Akpor",
    "obio akpor": "Obio-Akpor",
    "bonny": "Bonny",
    "bonny island": "Bonny",
    "bonny lga": "Bonny",
    "okirika": "Okrika",
    "transamadi": "Trans Amadi",
    **{
        name.lower(): name
        for name in (
            "Okrika",
            "Eleme",
            "Ikwerre",
            "Oyigbo",
            "Ogoni",
            "Omoku",
            "Ahoada",
            "Trans Amadi",
            "Rumuokoro",
            "Rumuola",
            "Woji",
            "Diobu",
            "Choba",
        )
    },
}
WORD = re.compile(r"[^\W_]+")
COMMON = frozenset(
    (
        "a an after and are as at be been by during for from had has have in into is it of on or "
        "over since than that the their this to under was were will with says said report reports "
        "reported reporting update updates news latest area state local today yesterday more new "
        "road roads service services safety health incident incidents governor government"
    ).split()
) | frozenset(word for alias in PLACES for word in alias.split())
CLAIM = re.compile(
    r"(?:on )?(?P<date>\d{4}-\d{2}-\d{2})[:,]? "
    r"(?P<value>0|[1-9][0-9]{0,5}) "
    r"(?P<measure>lanes? (?:were |was )?closed|schools? (?:were |was )?closed|"
    r"households? (?:were |was )?displaced|people (?:were )?displaced) "
    r"(?:at|in) (?P<site>[^\W\d_][\w -]{2,90})\.?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Scope:
    start: datetime
    end: datetime
    label: str
    publication: bool

    @classmethod
    def make(cls, period: Period | None, now: datetime, publication: bool) -> "Scope":
        if period is None:
            return cls(now - DEFAULT_WINDOW, now, "last 7 days (UTC)", publication)
        return cls(utc(period.start), utc(period.end), period.label, publication)

    def valid(self) -> bool:
        return self.start < self.end

    def duration(self) -> timedelta:
        return self.end - self.start


@dataclass(frozen=True)
class CandidateSet:
    rows: list[Signal]
    capped: bool


@dataclass(frozen=True)
class Evidence:
    row: Signal
    place: str
    headline: tuple[str, ...]
    host: str
    story: tuple[str, str, tuple[tuple[str, str], ...]] | None
    link: str | None


@dataclass(frozen=True)
class Claim:
    event_date: date
    measure: str
    site: str
    value: int


def words(value: str) -> tuple[str, ...]:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return tuple(
        WORD.findall("".join(char for char in normalized if not unicodedata.combining(char)))
    )


def plain(value: str, limit: int) -> str:
    value = re.sub(r"<[^>]*>|https?://\S+", " ", value[:8192], flags=re.I)
    return " ".join(re.sub(r"[^\w\s.,:;!?%'’/()–—-]|_", " ", value).split())[:limit].strip()


def place_name(value: str) -> str:
    key = " ".join(words(value))
    key = key.removesuffix(" nigeria").removesuffix(" lga")
    return PLACES.get(key, key)


def term_key(word: str) -> str:
    if word in {"flooding", "flooded", "inundation"}:
        return "flood"
    if word in {"closure", "closures", "closed", "closing"}:
        return "close"
    if word in {"rainfall", "precipitation"}:
        return "rain"
    if len(word) > 4 and word.endswith("ies"):
        return f"{word[:-3]}y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def terms(value: str) -> set[str]:
    return {term_key(word) for word in words(value)}


def retrieve(
    session: Session, plan: QueryPlan, scope: Scope, *, demo: bool, limit: int
) -> CandidateSet:
    query = select(Signal).where(published_signal(), Signal.observed_at < scope.end)
    if not demo:
        query = query.where(Signal.demo.is_(False))
    query = query.where(Signal.observed_at >= scope.start)
    if plan.category:
        query = query.where(Signal.category == plan.category)
    if plan.status:
        query = query.where(Signal.status == plan.status.upper())
    if plan.source:
        query = query.where(Signal.source == plan.source.casefold())
    elif plan.intent not in {Intent.SOURCE_RANK, Intent.VERIFICATION}:
        query = query.where(Signal.source != "open-meteo")
    if scope.publication:
        query = query.where(
            Signal.demo.is_(False),
            Signal.source.in_(tuple(LOCAL_NEWS_SOURCES)),
            Signal.provenance["time_basis"].as_string() == PUBLICATION_BASIS,
        )
    rows = list(
        session.scalars(query.order_by(Signal.observed_at.desc(), Signal.id).limit(limit + 1))
    )
    if len(rows) > limit:
        return CandidateSet([], True)
    places = {place_name(place) for place in plan.locations}
    wanted = {key for term in plan.terms for key in terms(term)}
    return CandidateSet(
        [
            row
            for row in rows
            if (not places or place_name(row.location) in places)
            and (not wanted or wanted <= terms(f"{row.title} {row.description[:8192]}"))
        ],
        False,
    )


def rejected_count(session: Session, plan: QueryPlan, scope: Scope) -> int | None:
    query = select(Report.location if plan.locations else Report.status).where(
        Report.status == "REJECTED", Report.observed_at < scope.end
    )
    query = query.where(Report.observed_at >= scope.start)
    if plan.category:
        query = query.where(Report.category == plan.category)
    entries = list(
        session.scalars(
            query.order_by(Report.observed_at.desc(), Report.id).limit(CANDIDATE_LIMIT + 1)
        )
    )
    if len(entries) > CANDIDATE_LIMIT:
        return None
    if not plan.locations:
        return len(entries)
    places = {place_name(place) for place in plan.locations}
    return sum(place_name(place) in places for place in entries)


def evidence(row: Signal) -> Evidence:
    host = ""
    story = None
    link = row.source_url
    if link and (
        len(link) > 8192
        or "\\" in link
        or any(unicodedata.category(char) == "Cc" for char in link)
        or not safe_url(link)
    ):
        link = None
    if link:
        url = urlsplit(link)
        if url.username is not None or url.password is not None:
            link = None
        else:
            host = (url.hostname or "").removeprefix("www.")
            path = url.path.rstrip("/")
            query = tuple(
                sorted(
                    (key, value)
                    for key, value in parse_qsl(url.query, keep_blank_values=True)
                    if not key.casefold().startswith("utm_")
                    and key.casefold() not in {"fbclid", "gclid"}
                )
            )
            if row.source in NEWS and host and (path or query):
                story = (host, path, query)
    return Evidence(row, place_name(row.location), words(row.title), host, story, link)


def distinct(items: Iterable[Evidence]) -> list[Evidence]:
    seen_urls = set()
    seen_headlines: dict[tuple[bool, str, str, tuple[str, ...]], datetime] = {}
    result: list[Evidence] = []
    for item in items:
        row = item.row
        when = utc(row.observed_at)
        duplicate = False
        if item.story is not None:
            key = (row.demo, item.story)
            duplicate = key in seen_urls
            seen_urls.add(key)
        if not row.demo and row.source in NEWS and len(set(item.headline) - COMMON) >= 4:
            title_key = (row.demo, row.category, item.place, item.headline)
            previous = seen_headlines.get(title_key)
            if previous is not None and abs(when - previous) <= NEARBY:
                duplicate = True
            if not duplicate:
                seen_headlines[title_key] = when
        if not duplicate:
            result.append(item)
    return result


def preferred_samples(groups: Iterable[Sequence[Evidence]]) -> list[Evidence]:
    groups = [group for group in groups if group]
    result: list[Evidence] = []
    for group in groups:
        if len(result) == CITATION_LIMIT:
            break
        if group[0].row.id not in {item.row.id for item in result}:
            result.append(group[0])
    for group in groups:
        for item in group:
            if len(result) == CITATION_LIMIT:
                return result
            if item.row.id not in {sample.row.id for sample in result}:
                result.append(item)
    return result


def reply(
    text: str,
    *,
    blocks: Sequence[ChatBlock] = (),
    notices: Sequence[str] = (),
    examples: Sequence[Evidence] = (),
) -> ChatOut:
    citations = [
        ChatCitation(
            label=("Synthetic — " if item.row.demo else "")
            + (plain(item.row.title, 145) or "Stored signal"),
            url=item.link,
            signal_id=item.row.id,
        )
        for item in examples[:CITATION_LIMIT]
    ]
    intro: ChatBlock = {"type": "markdown", "text": text}
    callouts: list[ChatBlock] = [{"type": "notice", "text": notice} for notice in notices]
    return ChatOut(
        answer="\n\n".join((text, *notices)),
        citations=citations,
        blocks=[intro, *blocks, *callouts],
    )


def table(title: str, headers: list[str], rows: list[list[str]]) -> ChatBlock:
    return {"type": "table", "title": title, "headers": headers, "rows": rows}


def lane_groups(items: Sequence[Evidence], demo: bool) -> list[tuple[str, list[Evidence]]]:
    groups = [("Live-source", [item for item in items if not item.row.demo])]
    synthetic = [item for item in items if item.row.demo]
    if demo and synthetic:
        groups.append(("Synthetic demo", synthetic))
    return groups


def gap(focus: int, baseline: int, equal: bool) -> str:
    if not equal:
        return "The windows have unequal durations; no trend or percentage is inferred."
    delta = focus - baseline
    if baseline == 0:
        return f"Count difference: {delta:+d}; percentage change is undefined with a zero baseline."
    return f"Count difference: {delta:+d} ({delta / baseline:+.1%} relative to the baseline)."


def period_comparison(
    items: list[Evidence],
    prior: list[Evidence],
    scope: Scope,
    baseline: Scope,
    *,
    demo: bool,
    notices: list[str],
) -> ChatOut:
    rows: list[list[str]] = []
    lines: list[str] = []
    samples: list[list[Evidence]] = []
    equal = scope.duration() == baseline.duration()
    for synthetic, lane in ((False, "Live-source"), (True, "Synthetic demo")):
        current = distinct(item for item in items if item.row.demo == synthetic)
        previous = distinct(item for item in prior if item.row.demo == synthetic)
        if synthetic and (not demo or not (current or previous)):
            continue
        samples.extend((current, previous))
        rows.append([lane, str(len(current)), str(len(previous))])
        lines.append(
            f"{lane}: {scope.label}: {len(current)}; {baseline.label}: {len(previous)}. {gap(len(current), len(previous), equal)}"
        )
    return reply(
        "Period comparison — " + " ".join(lines),
        blocks=[table("Records by period", ["Scope", scope.label, baseline.label], rows)],
        notices=notices,
        examples=preferred_samples(samples),
    )


def grouped_counts(
    items: list[Evidence], plan: QueryPlan, scope: Scope, *, demo: bool, notices: list[str]
) -> ChatOut:
    is_location = plan.intent in {Intent.LOCATION_COMPARE, Intent.LOCATION_RANK}
    is_compare = plan.intent == Intent.LOCATION_COMPARE
    heading = (
        "Location"
        if is_location
        else "Category"
        if plan.intent == Intent.CATEGORY_RANK
        else "Headline topic"
        if plan.intent == Intent.TOPIC_RANK
        else "Source"
    )
    rows: list[list[str]] = []
    lines: list[str] = []
    samples: list[list[Evidence]] = []
    requested = {place_name(value): value for value in plan.locations}
    for lane, lane_items in lane_groups(items, demo):
        groups: dict[str, list[Evidence]] = defaultdict(list)
        for item in lane_items:
            if plan.intent == Intent.TOPIC_RANK:
                for topic in {
                    term_key(word)
                    for word in item.headline
                    if len(word) >= 4 and word.isalpha() and word not in COMMON
                }:
                    groups[topic].append(item)
                continue
            key = (
                item.place
                if is_location
                else item.row.category
                if plan.intent == Intent.CATEGORY_RANK
                else item.row.source
            )
            groups[key].append(item)
        for location in requested if is_location else ():
            groups.setdefault(location, [])
        totals = {group: distinct(members) for group, members in groups.items()}
        ordered = (
            list(requested)
            if is_compare
            else sorted(totals, key=lambda key: (-len(totals[key]), key.casefold()))
        )
        detail = []
        for group in ordered[:GROUP_LIMIT]:
            group_rows = totals[group]
            label = plain(requested.get(group, group), 90) or "Unknown"
            rows.append([lane, label, str(len(group_rows))])
            detail.append(f"{label}: {len(group_rows)}")
            samples.append(group_rows)
        if len(ordered) > GROUP_LIMIT:
            detail.append(f"showing {GROUP_LIMIT} of {len(ordered)} groups")
        lines.append(f"{lane}: {'; '.join(detail) if detail else 'no matching records'}.")
    title = f"{heading} {'comparison' if is_compare else 'ranking'}"
    return reply(
        f"{title} ({scope.label}). " + " ".join(lines),
        blocks=[table(title, ["Scope", heading, "Records"], rows)],
        notices=[
            *notices,
            "Groups are counted separately and can overlap in coverage; do not sum them as incidents.",
        ],
        examples=preferred_samples(samples),
    )


def verification(
    items: list[Evidence],
    plan: QueryPlan,
    scope: Scope,
    rejected: int | None,
    *,
    demo: bool,
    notices: list[str],
) -> ChatOut:
    rows: list[list[str]] = []
    lines: list[str] = []
    samples: list[list[Evidence]] = []
    for lane, lane_items in lane_groups(items, demo):
        statuses: dict[str, list[Evidence]] = defaultdict(list)
        for item in lane_items:
            statuses[item.row.status].append(item)
        parts = []
        for status in ("VERIFIED", "UNVERIFIED"):
            if plan.status is not None and plan.status.upper() != status:
                continue
            group = distinct(statuses[status])
            samples.append(group)
            rows.append([lane, status, str(len(group))])
            parts.append(f"{len(group)} {status.lower()}")
        if parts:
            lines.append(f"{lane} published records: {', '.join(parts)}.")
    if rejected is not None:
        rows.append(["Community report ledger", "REJECTED", str(rejected)])
        lines.append(
            f"Community report ledger: {rejected} rejected. This is a ledger count only; no rejected signal was examined or is available to link."
        )
    elif plan.status and plan.status.upper() == "REJECTED":
        lines.append(
            "A rejected ledger count is not available for this scope; no rejected signal was examined or is available to link."
        )
    notices = [
        *notices,
        "Verification is KITE's current recorded status, not an independent finding. Status groups are counted separately.",
    ]
    return reply(
        f"Verification ({scope.label}). " + " ".join(lines),
        blocks=[table("Verification counts", ["Scope", "Status", "Records"], rows)],
        notices=notices,
        examples=preferred_samples(samples),
    )


def domain_group(host: str) -> tuple[str, ...]:
    labels = host.rstrip(".").split(".")
    size = (
        3
        if len(labels) >= 3
        and len(labels[-1]) == 2
        and labels[-2] in {"ac", "co", "com", "edu", "gov", "net", "org"}
        else 2
    )
    return tuple(labels[-size:])


def comparable(a: Evidence, b: Evidence) -> bool:
    return (
        not a.row.demo
        and not b.row.demo
        and a.row.source in NEWS
        and b.row.source in NEWS
        and a.story is not None
        and b.story is not None
        and a.story != b.story
        and bool(a.place)
        and a.place == b.place
        and a.row.category == b.row.category
        and domain_group(a.host) != domain_group(b.host)
        and (a.row.source != b.row.source or a.row.source == "gdelt")
        and abs(utc(a.row.observed_at) - utc(b.row.observed_at)) <= NEARBY
    )


def related_topics(a: Evidence, b: Evidence) -> set[str]:
    first = {term_key(word) for word in a.headline if word not in COMMON and word.isalpha()}
    second = {term_key(word) for word in b.headline if word not in COMMON and word.isalpha()}
    overlap = first & second
    return overlap if len(overlap) >= 3 and 5 * len(overlap) >= 2 * len(first | second) else set()


def claim(item: Evidence) -> Claim | None:
    match = CLAIM.fullmatch(" ".join(item.row.title.split()))
    if not match:
        return None
    try:
        day = date.fromisoformat(match["date"])
    except ValueError:
        return None
    if day > utc(item.row.observed_at).date():
        return None
    site = place_name(match["site"])
    if (
        site != item.place
        or site not in PLACES.values()
        or site in {"Rivers State", "Port Harcourt"}
    ):
        return None
    head, *rest = match["measure"].casefold().split()
    measure = " ".join((term_key(head), *(word for word in rest if word not in {"were", "was"})))
    return Claim(day, measure, site, int(match["value"]))


def relations(items: list[Evidence], plan: QueryPlan, scope: Scope, notices: list[str]) -> ChatOut:
    conflict = plan.intent == Intent.CONFLICT
    candidates = distinct(item for item in items if not item.row.demo)
    claims = {item.row.id: claim(item) for item in candidates} if conflict else {}
    findings: list[list[str]] = []
    samples: dict[str, Evidence] = {}
    for a, b in combinations(candidates, 2):
        if not comparable(a, b):
            continue
        if conflict:
            first, second = claims[a.row.id], claims[b.row.id]
            if (
                first is None
                or second is None
                or first.value == second.value
                or (first.event_date, first.measure, first.site)
                != (second.event_date, second.measure, second.site)
            ):
                continue
            finding = f"{first.site}, {first.event_date}: {a.host} reports {first.value}; {b.host} reports {second.value} ({first.measure})."
        else:
            overlap = related_topics(a, b)
            if not overlap:
                continue
            finding = (
                f"{plain(a.place, 90)}: shared headline topics — {', '.join(sorted(overlap)[:6])}."
            )
        additional = {item.row.id: item for item in (a, b) if item.row.id not in samples}
        if len(samples) + len(additional) > CITATION_LIMIT:
            continue
        samples.update(additional)
        findings.append(
            [plain(a.row.title, 110) or a.host, plain(b.row.title, 110) or b.host, finding]
        )
        if len(findings) == 3:
            break
    name = "Potential discrepancies" if conflict else "Potentially related reporting"
    if not findings:
        text = (
            "Not enough comparable evidence to establish a material discrepancy. Different wording, dates, "
            "or missing details do not establish a contradiction."
            if conflict
            else "Not enough matching cross-source evidence to show potentially related reporting. "
            "Lack of a match does not rule out a relationship."
        )
        return reply(f"{name} ({scope.label}). {text}", notices=notices)
    qualifier = (
        "These stored claims differ, but the records do not establish which value is correct or whether either report was revised."
        if conflict
        else "Overlap does not establish the same incident, agreement, or independent corroboration."
    )
    text = " ".join(row[2] for row in findings)
    return reply(
        f"{name} ({scope.label}; up to 3 examples). {text} {qualifier}",
        blocks=[table(name, ["First record", "Second record", "Reason"], findings)],
        notices=notices,
        examples=list(samples.values()),
    )


def incomplete(limit: int) -> ChatOut:
    text = f"Incomplete results: the query exceeded the {limit:,}-candidate limit. Narrow the date range, category, or source. No counts, ranks, or comparisons are reported from a truncated set."
    return reply(text, notices=["No estimate was extrapolated from the available records."])


def run_intelligence(
    session: Session, plan: QueryPlan, *, demo: bool, now: datetime
) -> ChatOut | None:
    publication = plan.time_basis == "publication"
    rejected_search = plan.intent == Intent.SEARCH and (plan.status or "").upper() == "REJECTED"
    if plan.intent == Intent.SEARCH and not (publication or plan.status or plan.category):
        return None
    if plan.intent in {Intent.CLARIFY, Intent.UNSUPPORTED}:
        return reply(
            plan.clarification
            or "Name a place or topic and the time period to analyze using stored signals."
        )
    current_time = utc(now)
    scope = Scope.make(plan.window, current_time, publication)
    if not scope.valid():
        return reply("Choose a time window whose start is before its end.")
    paired = plan.intent in {Intent.RELATED, Intent.CONFLICT}
    limit = PAIR_CANDIDATE_LIMIT if paired else CANDIDATE_LIMIT
    notices = [PUBLICATION_NOTICE if publication else TIME_NOTICE]
    if not paired:
        notices.insert(0, REPORT_NOTICE)
        if plan.source is None and plan.intent not in {Intent.SOURCE_RANK, Intent.VERIFICATION}:
            notices.append("Weather-model context is excluded from report counts.")
    if plan.source == "open-meteo" or plan.intent in {Intent.SOURCE_RANK, Intent.VERIFICATION}:
        notices.append(
            "Where included, Open-Meteo records are model context, not incident reports."
        )
    if (
        plan.intent == Intent.LOCATION_COMPARE
        and len({place_name(place) for place in plan.locations}) < 2
    ):
        return reply("Name at least two distinct stored locations to compare.")
    if plan.intent == Intent.LOCATION_COMPARE and len(plan.locations) > GROUP_LIMIT:
        return reply(f"Name no more than {GROUP_LIMIT} locations for a single comparison.")
    baseline = None
    if plan.intent == Intent.PERIOD_COMPARE:
        if plan.baseline is not None:
            baseline = Scope.make(plan.baseline, current_time, publication)
        else:
            try:
                baseline = Scope(
                    scope.start - scope.duration(),
                    scope.start,
                    "preceding equal-length period",
                    publication,
                )
            except OverflowError:
                return reply("Choose a later start date or specify a baseline period.")
        if not baseline.valid():
            return reply("Choose a baseline whose start is before its end.")
        if baseline.end > scope.start and scope.end > baseline.start:
            return reply("Choose two non-overlapping periods for a trend comparison.")
    found = retrieve(session, plan, scope, demo=demo and not paired, limit=limit)
    if found.capped:
        return incomplete(limit)
    items = [evidence(row) for row in found.rows]
    if baseline is not None:
        prior = retrieve(session, plan, baseline, demo=demo, limit=limit)
        if prior.capped:
            return incomplete(limit)
        previous = [evidence(row) for row in prior.rows]
        if any(item.row.demo for item in (*items, *previous)):
            notices.append(SYNTHETIC_NOTICE)
        return period_comparison(items, previous, scope, baseline, demo=demo, notices=notices)
    if any(item.row.demo for item in items):
        notices.append(SYNTHETIC_NOTICE)
    if paired:
        return relations(items, plan, scope, notices)
    if plan.intent == Intent.VERIFICATION or rejected_search:
        rejected = None
        if (
            not publication
            and not plan.terms
            and plan.source in {None, "community"}
            and (not plan.status or plan.status.upper() == "REJECTED")
        ):
            rejected = rejected_count(session, plan, scope)
            if rejected is None:
                return incomplete(CANDIDATE_LIMIT)
        return verification(items, plan, scope, rejected, demo=demo, notices=notices)
    if plan.intent in {
        Intent.LOCATION_COMPARE,
        Intent.LOCATION_RANK,
        Intent.CATEGORY_RANK,
        Intent.TOPIC_RANK,
        Intent.SOURCE_RANK,
    }:
        return grouped_counts(items, plan, scope, demo=demo, notices=notices)
    if plan.intent == Intent.SEARCH:
        groups = lane_groups(items, demo)
        counts = [(name, distinct(group)) for name, group in groups]
        examples = preferred_samples(group for _, group in counts)
        label = "Publication search" if publication else "Matching reports"
        count_text = "; ".join(f"{name}: {len(group)}" for name, group in counts)
        text = f"{label} ({scope.label}): {count_text}."
        if examples:
            labels = "; ".join(plain(item.row.title, 110) or "Stored signal" for item in examples)
            text += f" Showing {len(examples)}: {labels}."
        blocks = (
            [
                table(
                    "Matching publications" if publication else "Evidence sample",
                    ["Title", "Publication date" if publication else "Stored time", "Source"],
                    [
                        [
                            plain(item.row.title, 110) or "Stored signal",
                            f"{utc(item.row.observed_at):%Y-%m-%d %H:%M UTC}",
                            item.row.source,
                        ]
                        for item in examples
                    ],
                )
            ]
            if examples
            else []
        )
        return reply(text, blocks=blocks, notices=notices, examples=examples)
    return None
