import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Literal, Self

from .schemas import Category, Verification, utc


class Intent(StrEnum):
    SEARCH = "search"
    PERIOD_COMPARE = "period_compare"
    LOCATION_COMPARE = "location_compare"
    LOCATION_RANK = "location_rank"
    CATEGORY_RANK = "category_rank"
    TOPIC_RANK = "topic_rank"
    SOURCE_RANK = "source_rank"
    VERIFICATION = "verification"
    RELATED = "related"
    CONFLICT = "conflict"
    CLARIFY = "clarify"
    UNSUPPORTED = "unsupported"


TimeBasis = Literal["observed", "publication"]


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime
    label: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "start", utc(self.start))
        object.__setattr__(self, "end", utc(self.end))
        if self.end < self.start:
            raise ValueError("Period ends before it starts")

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat(), "label": self.label}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Self:
        start, end, label = data.get("start"), data.get("end"), data.get("label")
        if not isinstance(start, str) or not isinstance(end, str) or not isinstance(label, str):
            raise ValueError("Invalid period")
        return cls(datetime.fromisoformat(start), datetime.fromisoformat(end), label)


@dataclass(frozen=True)
class QueryPlan:
    intent: Intent = Intent.SEARCH
    locations: tuple[str, ...] = ()
    category: str | None = None
    status: str | None = None
    window: Period | None = None
    baseline: Period | None = None
    source: str | None = None
    terms: tuple[str, ...] = ()
    explicit: bool = False
    clarification: str | None = None
    time_basis: TimeBasis = "observed"

    def to_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent.value,
            "locations": list(self.locations),
            "category": self.category,
            "status": self.status,
            "window": self.window.to_dict() if self.window else None,
            "baseline": self.baseline.to_dict() if self.baseline else None,
            "source": self.source,
            "terms": list(self.terms),
            "explicit": self.explicit,
            "clarification": self.clarification,
            "time_basis": self.time_basis,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Self:
        def text(key: str) -> str | None:
            value = data.get(key)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"Invalid {key}")
            return value

        def items(key: str) -> tuple[str, ...]:
            value = data.get(key, [])
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"Invalid {key}")
            return tuple(str(item) for item in value)

        def period(key: str) -> Period | None:
            value = data.get(key)
            if value is None:
                return None
            if not isinstance(value, dict):
                raise ValueError(f"Invalid {key}")
            return Period.from_dict(value)

        explicit = data.get("explicit", False)
        basis = text("time_basis") or "observed"
        intent = text("intent")
        category, status = text("category"), text("status")
        if (
            intent is None
            or not isinstance(explicit, bool)
            or basis not in ("observed", "publication")
        ):
            raise ValueError("Invalid query plan")
        return cls(
            intent=Intent(intent),
            locations=items("locations"),
            category=Category(category).value if category is not None else None,
            status=Verification(status).value if status is not None else None,
            window=period("window"),
            baseline=period("baseline"),
            source=text("source"),
            terms=items("terms"),
            explicit=explicit,
            clarification=text("clarification"),
            time_basis="publication" if basis == "publication" else "observed",
        )


_PLACES = {
    "Port Harcourt": ("port harcourt city", "port harcourt", "portharcourt", "ph city", "phc"),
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
_SOURCES = {
    "open-meteo": ("open meteo", "openmeteo"),
    "gdelt": ("gdelt doc", "gdelt"),
    "channels-tv": ("channels television", "channels tv", "channelstv"),
    "premium-times": ("premium times",),
    "nema": ("nema nigeria", "nema"),
    "community": ("community reports", "community report", "community submissions"),
}
_CATEGORIES = {
    "mobility": ("mobility", "transport", "transportation", "traffic"),
    "safety": ("public safety", "public security", "safety", "security", "crime"),
    "health": ("public health", "health services", "health", "healthcare", "health care"),
    "services": ("public services", "services", "utilities"),
    "logistics": ("logistics", "supply chain", "freight"),
    "other": (
        "other category",
        "other incidents",
        "other signals",
        "other reports",
        "miscellaneous",
    ),
}
_STATUSES = {
    "VERIFIED": ("verified", "confirmed"),
    "UNVERIFIED": ("not verified", "not confirmed", "unverified", "unconfirmed", "pending review"),
    "REJECTED": ("rejected",),
}
_DAY = timedelta(days=1)
_DATE_HELP = "Use a valid date (YYYY-MM-DD), a date range, or a window such as ‘last 7 days’."
_MONTHS = (
    "january february march april may june july august september october november december".split()
)
_MONTH = "|".join(dict.fromkeys(name for month in _MONTHS for name in (month, month[:3])))
_ISO = r"\d{4}-\d{1,2}-\d{1,2}"
_DATE = rf"(?:{_ISO}|(?:{_MONTH})\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{_MONTH})\s+\d{{4}})"
_DATES = re.compile(
    rf"\b(?:between\s+(?P<between>{_DATE})\s+and\s+(?P<and>{_DATE})"
    rf"|(?:from\s+)?(?P<first>{_DATE})\s*(?:to\b|through\b|until\b|[/–—]|\.\.|\s-\s)\s*(?P<last>{_DATE})"
    rf"|(?:(?P<op>since|after|before|until|through|on|from)\s+)?(?P<date>{_DATE}))\b"
)
_RELATIVE = re.compile(r"\b(?:last|past|previous)\s+(\d+)\s+(hours?|days?|weeks?)\b")
_CALENDAR = re.compile(
    r"\b(today|yesterday|(?:this|current|last|previous)\s+(?:week|month)|previous\s+day)\b"
)
_PRIOR = re.compile(r"\b(?:the\s+)?(?:previous|prior|preceding)\s+(?:period|window)\b|\bprevious$")
_COMPARISON = re.compile(
    r"\b(?:compare|comparison|compared (?:with|to|against)|versus|vs|relative to|"
    r"more than|fewer than|less than|than (?:last|previous|yesterday)|change (?:from|since)|"
    r"difference between)\b"
)
_RANK = re.compile(
    r"\b(?:rank|ranking|ranked by|top(?!\s+(?:stories|signals?|reports?|incidents?)\b"
    r"(?!\s+(?:types?|categor(?:y|ies)|kinds?)\b))|"
    r"most(?!\s+(?:recent|current)\b)|least|highest|lowest|leading|dominant|recurring|busiest|hotspots)\b"
)
_RANK_AXES = {
    Intent.LOCATION_RANK: r"\b(?:locations?|areas?|neighbou?rhoods?|places?|lgas?|communities|hotspots|where)\b",
    Intent.CATEGORY_RANK: r"\b(?:categor(?:y|ies)|types?|kinds?)\b",
    Intent.TOPIC_RANK: r"\b(?:themes?|topics?|subjects?)\b",
    Intent.SOURCE_RANK: r"\b(?:sources?|publishers?|providers?|outlets?|feeds?)\b",
}
_CONFLICT = re.compile(
    r"\b(?:conflicting|contradictory|inconsistent)\s+(?:accounts?|claims?|reports?|sources?|evidence)\b"
    r"|\b(?:sources?|reports?|accounts?)\s+(?:disagree|contradict|conflict)\b"
    r"|\b(?:do|did|which)\s+(?:(?:the|these|those)\s+)?(?:sources?|reports?|accounts?)\b.{0,35}"
    r"\b(?:disagree|agree|contradict|conflict with)\b"
    r"|\b(?:disagreement|conflicts?|contradictions?|discrepancies)\s+(?:between|across|in)\s+"
    r"(?:the\s+)?(?:sources?|reports?|accounts?|evidence)\b"
)
_RELATED = re.compile(
    r"\b(?:related|similar|matching|corroborating)\s+(?:incidents?|reports?|signals?|events?|evidence|stories)\b"
    r"|\b(?:related|similar)\s+to\s+(?:this|that|these|it)\b"
)
_VERIFY = re.compile(
    r"\b(?:verification status|verification breakdown|status breakdown|"
    r"what is verified|what has been verified|what do we know for sure|"
    r"how reliable (?:is|are) (?:(?:the|this|these|those) )?(?:sources?|reports?|evidence)|"
    r"has (?:it|this|that) been (?:verified|confirmed)|"
    r"is (?:it|this|that)(?: (?:report|signal|incident|claim))? (?:verified|confirmed)|"
    r"which (?:reports?|signals?|incidents?) (?:are|were) (?:verified|confirmed))\b"
    r"|^(?:please\s+)?(?:verify|fact check|corroborate)\b"
    r"|^(?:how many|count)\b.*\b(?:verified|confirmed|unverified|unconfirmed|rejected)\b"
)
_PUBLICATION = re.compile(r"\b(?:published|publication (?:date|time)|by publication|posted)\b")
_OBSERVED = re.compile(
    r"\b(?:observed|occurred|happened|observation (?:date|time)|event (?:date|time))\b"
)
_FOLLOW = re.compile(
    r"^(?:what about|how about|and\b|same\b|instead\b|now\b|(?:only|just)\b|"
    r"(?:vs|versus)\b|compare (?:it|this|that|these|those|with|to|against)\b)"
)
_REFERENCE = re.compile(r"\b(?:it|this (?:signal|report|incident|period)|that|these|those)\b")
_UNSUPPORTED = re.compile(
    r"^(?:please\s+)?(?:can (?:you|kite)\s+)?(?:predict|forecast(?! (?:reports?|articles?|models?)\b)|"
    r"dispatch(?! (?:reports?|logs?)\b)|alert me|notify me|call the police|prove (?:that|what))\b"
    r"|^(?:what|where|when|which)\b.{0,90}\b(?:will happen|will be safe|is safest)\b"
    r"|^is it safe to\b|^is .{1,60} safe (?:right now|to (?:visit|travel|drive))\b"
    r"|^(?:can you |please )?(?:make|generate|give me|show me) (?:a |an )?(?:prediction|forecast)"
    r"\b(?! (?:reports?|articles?|models?)\b)"
)
_STOP = frozenset(
    "a about across act after all am an and any are around as at based be been before between by can "
    "change compare compared comparison count date did difference do does during each event events "
    "find for from fewer give had happen happened happening has have high highest how i in incident "
    "incidents instead is it last least list low lowest many me more most near new news now of on only "
    "or our over overview past please previous prior recent recently rank ranked ranking related "
    "report reports reporting said same see show signal signals similar since snapshot so some source "
    "sources status tell than that the their these this those through time to today top total trends "
    "under until update updates us versus volume vs was were what when where which who why will with "
    "within would yesterday you your latest current observed occurred published publication posted "
    "category categories type types kind kinds place places location locations area areas lga lgas "
    "neighborhoods neighbourhoods communities hotspots publisher publishers provider providers "
    "themes theme topics topic subjects subject dominant recurring developments development "
    "outlet outlets feed feeds conflict conflicting contradictory contradict inconsistent disagree "
    "disagreement verification verify fact check evidence corroborate corroborating accounts claims "
    "stories happened situation local level breakdown numbers contributed provided produced busiest "
    "leading window period instead just summary summarize roundup briefing whether ahead against "
    "agree across available changed decreased decline disagreed increase increased fewer "
    "other reported rose went fell down up reliable same types doing during number better worse "
    "anyone somebody based per brought posted has have".split()
)
_TERM_ALIASES = {
    "flooding": "flood",
    "flooded": "flood",
    "floods": "flood",
    "inundation": "flood",
    "rainfall": "rain",
    "precipitation": "rain",
    "roads": "road",
    "buses": "bus",
    "closed": "closure",
    "closing": "closure",
    "closures": "closure",
}


def _aliases(text: str, aliases: Mapping[str, tuple[str, ...]]) -> tuple[str, tuple[str, ...]]:
    labels = {alias: label for label, names in aliases.items() for alias in names}
    options = "|".join(re.escape(alias) for alias in sorted(labels, key=len, reverse=True))
    found: dict[str, None] = {}

    def take(match: re.Match[str]) -> str:
        found[labels[match[0]]] = None
        return " "

    return re.sub(rf"\b(?:{options})\b", take, text), tuple(found)


def _day(value: str) -> datetime:
    if re.fullmatch(_ISO, value):
        year, month, day = map(int, value.split("-"))
    else:
        first, second, year_text = value.replace(",", "").split()
        name, number = (second, first) if first.isdigit() else (first, second)
        year, day = int(year_text), int(number)
        month = next(i for i, word in enumerate(_MONTHS, 1) if word.startswith(name))
    return datetime(year, month, day, tzinfo=UTC)


def _calendar(label: str, now: datetime) -> Period:
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - today.weekday() * _DAY
    month = today.replace(day=1)
    label = label.replace("previous ", "last ").replace("current ", "this ")
    if label == "last day":
        label = "yesterday"
    start, end = {
        "today": (today, now),
        "yesterday": (today - _DAY, today),
        "this week": (monday, now),
        "last week": (monday - 7 * _DAY, monday),
        "this month": (month, now),
        "last month": ((month - _DAY).replace(day=1), month),
    }[label]
    return Period(start, end, f"{label} (UTC)")


def _periods(text: str, now: datetime) -> tuple[str, tuple[Period | None, ...]]:
    matches = sorted(
        (
            (match.start(), kind, match)
            for kind, pattern in enumerate((_DATES, _RELATIVE, _CALENDAR, _PRIOR))
            for match in pattern.finditer(text)
        ),
        key=lambda entry: entry[0],
    )
    end = 0
    remaining = []
    periods: list[Period | None] = []
    for start, kind, match in matches:
        remaining.append(text[end:start])
        end = match.end()
        if kind == 0:
            if first := match["between"] or match["first"]:
                left, right = _day(first), _day(match["and"] or match["last"])
                if right < left:
                    raise ValueError(_DATE_HELP)
                period = Period(
                    left, right + _DAY, f"{left:%Y-%m-%d} through {right:%Y-%m-%d} (UTC)"
                )
            else:
                day = _day(match["date"])
                label = f"{day:%Y-%m-%d} (UTC)"
                match match["op"]:
                    case "before" | "through" | "until" as op:
                        cutoff = day if op == "before" else day + _DAY
                        period = Period(datetime.min.replace(tzinfo=UTC), cutoff, f"{op} {label}")
                    case "since" | "after" | "from" as op:
                        period = Period(day + _DAY if op == "after" else day, now, f"{op} {label}")
                    case _:
                        period = Period(day, day + _DAY, label)
        elif kind == 1:
            amount, unit = int(match[1]), match[2].rstrip("s")
            hours = amount * {"hour": 1, "day": 24, "week": 168}[unit]
            if not 0 < hours <= 366 * 24:
                raise ValueError("Use a relative window between 1 hour and 366 days.")
            period = Period(now - timedelta(hours=hours), now, f"{match[0]} (UTC)")
        elif kind == 2:
            period = _calendar(match[0], now)
        else:
            periods.append(None)
            continue
        periods.append(period)
    remaining.append(text[end:])
    return " ".join(remaining), tuple(periods)


def _prior(window: Period) -> Period:
    start = window.start
    if window.label in {"this month (UTC)", "last month (UTC)"}:
        left = (start - _DAY).replace(day=1)
    elif window.label in {"this week (UTC)", "last week (UTC)"}:
        left = start - 7 * _DAY
    elif window.label in {"today (UTC)", "yesterday (UTC)"}:
        left = start - _DAY
    else:
        left = start - (window.end - start)
    return Period(left, start, "previous period (UTC)")


def _clarify(message: str, plan: QueryPlan | None = None) -> QueryPlan:
    return replace(plan or QueryPlan(), intent=Intent.CLARIFY, explicit=True, clarification=message)


def parse_query(question: str, now: datetime, previous: QueryPlan | None = None) -> QueryPlan:
    text = "".join(
        c for c in unicodedata.normalize("NFKD", question) if not unicodedata.combining(c)
    )
    text = " ".join(text.split()).strip(" ?!.")
    text = re.sub(
        r"\b(?:(?P<prefix>(?i:in|near|around|for|across)\s+)(?i:ph)|PH)\b"
        r"(?!\s*-?\s*(?:(?i:levels?|balance|scale|values?|tests?)\b|\d))",
        lambda match: f"{match['prefix'] or ''}Port Harcourt",
        text,
    )
    text = re.sub(
        r"\b(in|near|around|across)\s+rivers\b(?=\s*(?:[,;?!]|$)|\s+(?:today|yesterday|this|last|previous|versus|vs)\b)",
        r"\1 Rivers State",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"\bRivers\b(?! state\b)(?=\s*(?:[,;?!]|$)|\s+(?:today|yesterday|this|last|prev|versus|vs)\b)",
        "Rivers State",
        text,
    )
    text = text.casefold()
    if _UNSUPPORTED.search(text):
        return QueryPlan(
            intent=Intent.UNSUPPORTED,
            explicit=True,
            clarification="I can summarize recorded signals, but not predict events, guarantee safety, or take action.",
        )

    now = utc(now)
    try:
        remaining, periods = _periods(text, now)
    except (ValueError, OverflowError) as error:
        message = str(error)
        return _clarify(message if message.startswith("Use ") else _DATE_HELP)

    remaining = " ".join(re.findall(r"[^\W_]+", remaining))
    trend = bool(
        re.search(r"\b(?:increas\w*|decreas\w*|rising|falling|trends?|change[ds]?)\b", text)
    )
    comparison = bool(_COMPARISON.search(text)) or trend
    conflict = bool(_CONFLICT.search(remaining))
    related = bool(_RELATED.search(remaining))
    verification = bool(_VERIFY.search(remaining))
    reference = bool(_REFERENCE.search(remaining))
    follows = bool(
        _FOLLOW.search(remaining)
        or ((comparison or conflict or related or verification) and reference)
        or (periods and not remaining)
    )
    prior = (
        previous
        if follows
        and previous is not None
        and previous.intent not in {Intent.CLARIFY, Intent.UNSUPPORTED}
        else QueryPlan()
    )
    remaining = re.sub(
        r"\bfrom community\b(?! (?:reports?|submissions)\b)", "from community reports", remaining
    )
    remaining, sources = _aliases(remaining, _SOURCES)
    remaining, locations = _aliases(remaining, _PLACES)
    rank_axes = [intent for intent, axis in _RANK_AXES.items() if re.search(axis, remaining)]
    legacy_source_comparison = comparison and Intent.SOURCE_RANK in rank_axes and not conflict
    remaining, categories = _aliases(remaining, _CATEGORIES)
    remaining, statuses = _aliases(remaining, _STATUSES)
    status_comparison = (
        comparison and len(statuses) > 1 and len(periods) <= 1 and len(locations) <= 1
    )
    verification = verification or status_comparison
    basis: TimeBasis = prior.time_basis
    if _PUBLICATION.search(remaining):
        basis = "publication"
    elif _OBSERVED.search(remaining):
        basis = "observed"

    terms = tuple(
        dict.fromkeys(
            _TERM_ALIASES.get(word, word)
            for word in _COMPARISON.sub(" ", remaining).split()
            if word not in _STOP
        )
    )
    if trend:
        terms = tuple(
            term
            for term in terms
            if not re.fullmatch(r"increas\w*|decreas\w*|rising|falling|trends?|change[ds]?", term)
        )
    if follows and not terms and not (categories and categories[0] != prior.category):
        terms = prior.terms
    plan = QueryPlan(
        locations=locations or prior.locations,
        category=categories[0] if categories else prior.category,
        status=statuses[0] if statuses else prior.status,
        source=sources[0] if sources else prior.source,
        terms=terms,
        window=next((period for period in periods if period is not None), None) or prior.window,
        time_basis=basis,
    )
    if (
        trend
        and not periods
        and not rank_axes
        and (plan.category or plan.locations or re.search(r"\breports?\b", remaining))
    ):
        periods = (Period(now - 7 * _DAY, now, "last 7 days"),)
    if (
        len(periods) == 1
        and comparison
        and reference
        and follows
        and previous
        and not prior.window
        and periods[0] is not None
        and periods[0].label.startswith("last week")
    ):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            days=now.weekday()
        )
        periods = (Period(start, now, "this week to date"), periods[0])
    if len(categories) > 1 or (len(statuses) > 1 and not verification):
        return _clarify("Choose one category and one verification status per query.", plan)
    if len(sources) > 1:
        return _clarify("Choose one source filter, or leave sources unrestricted.", plan)
    if len(statuses) > 1:
        plan = replace(plan, status=None)

    if len(periods) > 2 or (len(periods) > 1 and not comparison):
        return _clarify("Choose one period, or ask to compare two periods.", plan)

    if (
        comparison
        and not legacy_source_comparison
        and len(locations) > 1
        and len(periods) <= 1
        and periods != (None,)
    ):
        return replace(plan, intent=Intent.LOCATION_COMPARE, explicit=True)
    if comparison and periods and not (legacy_source_comparison or status_comparison):
        if len(locations) > 1:
            return _clarify(
                "Compare locations within one period, or compare two periods for the same scope.",
                plan,
            )
        if len(periods) == 2:
            window, baseline = periods
        elif prior.window:
            window, baseline = prior.window, periods[0]
        elif (
            periods[0] is not None
            and not reference
            and not re.search(r"\b(?:with|versus|vs|against|than)\b", remaining)
        ):
            window, baseline = periods[0], None
        else:
            return _clarify("Which two periods should I compare?", plan)
        if window is None:
            return _clarify(
                "Name the main period you want to compare with the previous period.", plan
            )
        try:
            if (
                baseline is not None
                and baseline.label.startswith("previous ")
                and baseline.end == window.end
            ):
                duration = baseline.end - baseline.start
                baseline = Period(window.start - duration, window.start, baseline.label)
            baseline = baseline or _prior(window)
        except (ValueError, OverflowError):
            return _clarify(_DATE_HELP, plan)
        if (window.start, window.end) == (baseline.start, baseline.end):
            return _clarify("Choose two different periods to compare.", plan)
        return replace(
            plan, intent=Intent.PERIOD_COMPARE, window=window, baseline=baseline, explicit=True
        )

    if periods == (None,):
        if prior.window is None:
            return _clarify("Which period should ‘previous period’ refer to?", plan)
        try:
            plan = replace(plan, window=_prior(prior.window))
        except (ValueError, OverflowError):
            return _clarify(_DATE_HELP, plan)

    if comparison and not (conflict or verification or legacy_source_comparison):
        if len(plan.locations) > 1:
            return replace(plan, intent=Intent.LOCATION_COMPARE, explicit=True)
        if plan.locations or reference:
            return _clarify("Which other location or period should I compare?", plan)
    if conflict:
        return replace(plan, intent=Intent.CONFLICT, explicit=True)
    if related:
        return replace(plan, intent=Intent.RELATED, explicit=True)
    if verification:
        return replace(plan, intent=Intent.VERIFICATION, explicit=True)
    if _RANK.search(remaining) and rank_axes:
        if len(rank_axes) > 1:
            return _clarify("Should I rank locations, categories, or sources?", plan)
        return replace(plan, intent=rank_axes[0], explicit=True)
    if prior.intent != Intent.SEARCH:
        if prior.intent == Intent.PERIOD_COMPARE and periods:
            return _clarify("Which two periods should I compare?", plan)
        if prior.intent == Intent.LOCATION_COMPARE and len(plan.locations) < 2:
            return _clarify("Which other location should I compare?", plan)
        return replace(plan, intent=prior.intent, baseline=prior.baseline, explicit=True)
    scoped = bool(
        plan.locations
        or plan.category
        or plan.status
        or plan.source
        or plan.window
        or basis == "publication"
    )
    return replace(plan, explicit=scoped)
