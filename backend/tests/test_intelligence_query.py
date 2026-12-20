import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.intelligence_query import Intent, Period, QueryPlan, parse_query

NOW = datetime(2026, 1, 7, 12, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("wording", "start", "end"),
    [
        ("today", "2026-01-07T00:00", "2026-01-07T12:30"),
        ("yesterday", "2026-01-06T00:00", "2026-01-07T00:00"),
        ("this week", "2026-01-05T00:00", "2026-01-07T12:30"),
        ("last week", "2025-12-29T00:00", "2026-01-05T00:00"),
        ("previous week", "2025-12-29T00:00", "2026-01-05T00:00"),
        ("this month", "2026-01-01T00:00", "2026-01-07T12:30"),
        ("last month", "2025-12-01T00:00", "2026-01-01T00:00"),
        ("last 3 days", "2026-01-04T12:30", "2026-01-07T12:30"),
        ("on 2024-02-29", "2024-02-29T00:00", "2024-03-01T00:00"),
        ("between 2025-12-31 and 2026-01-02", "2025-12-31T00:00", "2026-01-03T00:00"),
        ("2025-12-31/2026-01-02", "2025-12-31T00:00", "2026-01-03T00:00"),
        ("from July 2, 2024 to 3 July 2024", "2024-07-02T00:00", "2024-07-04T00:00"),
    ],
)
def test_search_windows(wording: str, start: str, end: str) -> None:
    plan = parse_query(f"Reports {wording}", NOW.astimezone(timezone(-timedelta(hours=6))))
    assert plan.intent is Intent.SEARCH and plan.explicit
    assert plan.window is not None
    assert plan.window.start == datetime.fromisoformat(start).replace(tzinfo=UTC)
    assert plan.window.end == datetime.fromisoformat(end).replace(tzinfo=UTC)
    assert plan.window.start.tzinfo is UTC and plan.window.end.tzinfo is UTC
    assert plan.window.label.endswith("(UTC)")
    assert plan.terms == () and plan.baseline is None


@pytest.mark.parametrize(
    "question",
    [
        "Reports on 2026-02-29",
        "Reports from 2026-01-08 to 2026-01-02",
        "Reports yesterday and today",
        "Reports last 0 days",
        "Reports last 9999999 days",
        "Reports for the previous period",
        "Compare security and mobility in Bonny",
        "Compare this with last week",
        "Compare today with today",
        "Rank sources and locations",
    ],
)
def test_ambiguous_or_invalid_requests(question: str) -> None:
    plan = parse_query(question, NOW)
    assert plan.intent is Intent.CLARIFY and plan.explicit and plan.clarification


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("Which areas had the most verified signals?", Intent.LOCATION_RANK),
        ("Top incident types this week in PHC", Intent.CATEGORY_RANK),
        ("Which publisher reported the most?", Intent.SOURCE_RANK),
        ("Is this signal verified?", Intent.VERIFICATION),
        ("Verified versus unverified reports", Intent.VERIFICATION),
        ("Verified vs unverified reports in PH last week", Intent.VERIFICATION),
        ("How many reports were verified this month?", Intent.VERIFICATION),
        ("Find similar incidents near Bonny Island", Intent.RELATED),
        ("Do sources disagree about flooding?", Intent.CONFLICT),
        ("Are there conflicting reports?", Intent.CONFLICT),
        ("Can you predict flooding tomorrow?", Intent.UNSUPPORTED),
        ("Is it safe to drive there right now?", Intent.UNSUPPORTED),
        ("Dispatch emergency services to Bonny", Intent.UNSUPPORTED),
    ],
)
def test_intents(question: str, intent: Intent) -> None:
    plan = parse_query(question, NOW)
    assert plan.explicit and plan.intent is intent


def test_aliases_scoped_search_and_time_basis() -> None:
    plan = parse_query(
        "Unconfirmed crime reports published yesterday from Channels Television in Pórt-Harcourt",
        NOW,
    )
    assert plan.intent is Intent.SEARCH and plan.explicit
    assert plan.locations == ("Port Harcourt",)
    assert (plan.category, plan.status, plan.source) == ("safety", "UNVERIFIED", "channels-tv")
    assert plan.time_basis == "publication" and plan.terms == ()
    assert parse_query("Verified health reports in Rivers yesterday", NOW).locations == (
        "Rivers State",
    )
    assert parse_query("flooding", NOW).terms == ("flood",)


def test_location_comparison_keeps_order_and_shared_period() -> None:
    plan = parse_query("Compare Okirika vs Obio-Akpor vs PH and PHC last month", NOW)
    assert plan.intent is Intent.LOCATION_COMPARE and plan.explicit
    assert plan.locations == ("Okrika", "Obio-Akpor", "Port Harcourt")
    assert plan.window is not None and plan.window.label == "last month (UTC)"
    assert not plan.terms and plan.baseline is None


def test_period_comparison_explicit_and_calendar_previous() -> None:
    plan = parse_query("Compare crime in PH this month with last month", NOW)
    assert plan.intent is Intent.PERIOD_COMPARE and plan.explicit
    assert plan.locations == ("Port Harcourt",) and plan.category == "safety"
    assert plan.window == Period(datetime(2026, 1, 1, tzinfo=UTC), NOW, "this month (UTC)")
    assert plan.baseline == Period(
        datetime(2025, 12, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC), "last month (UTC)"
    )
    relative = parse_query("Compare this month with the previous period", NOW)
    assert (
        relative.window == plan.window
        and relative.baseline is not None
        and plan.baseline is not None
    )
    assert (relative.baseline.start, relative.baseline.end) == (
        plan.baseline.start,
        plan.baseline.end,
    )
    rolling = parse_query("Compare last 3 days vs previous", NOW)
    assert rolling.window is not None and rolling.baseline is not None
    assert rolling.baseline.start == NOW - timedelta(days=6)
    assert rolling.baseline.end == rolling.window.start
    spelled_out = parse_query("Compare last 3 days vs the previous 3 days", NOW)
    assert spelled_out.baseline is not None and spelled_out.baseline.start == rolling.baseline.start
    single = parse_query("Compare signals this week", NOW)
    assert single.window is not None and single.baseline is not None
    assert single.baseline.end == single.window.start


def test_followups_inherit_only_referenced_scope() -> None:
    first = parse_query("Flooding mobility reports published this week in PH from NEMA", NOW)
    scoped = parse_query("What about security?", NOW, first)
    assert scoped.intent is Intent.SEARCH and scoped.category == "safety" and not scoped.terms
    assert scoped.locations == first.locations and scoped.window == first.window
    assert scoped.source == "nema" and scoped.time_basis == "publication"
    compared = parse_query("Compare it with last week", NOW, scoped)
    assert compared.intent is Intent.PERIOD_COMPARE and compared.category == "safety"
    assert compared.locations == first.locations and compared.window == scoped.window
    assert compared.baseline is not None and compared.baseline.label == "last week (UTC)"
    refined = parse_query("What about yesterday?", NOW, first)
    assert refined.window != first.window and refined.terms == ("flood",)
    assert refined.locations == first.locations
    fresh = parse_query("Show health reports in Choba", NOW, compared)
    assert fresh.locations == ("Choba",) and fresh.category == "health"
    assert fresh.window is None and fresh.time_basis == "observed" and fresh.source is None


@pytest.mark.parametrize(
    "question",
    [
        "Traffic forecast report",
        "Show me a forecast report",
        "Police response to a conflict in Bonny",
        "Reports about an armed conflict in Bonny",
        "Most recent reports from sources",
        "Top stories from local sources",
        "Water pH levels in Eleme",
        "Policies for ranked-choice voting",
        "What sources are available and what is their status?",
        "Compare recent reports from different sources in Rivers State",
    ],
)
def test_ordinary_searches_do_not_trigger_keyword_only_intents(question: str) -> None:
    assert parse_query(question, NOW).intent is Intent.SEARCH


def test_json_round_trip() -> None:
    plan = parse_query("Compare verified traffic reports published yesterday vs today in PHC", NOW)
    assert QueryPlan.from_dict(json.loads(json.dumps(plan.to_dict()))) == plan
    assert QueryPlan.from_dict(QueryPlan().to_dict()) == QueryPlan()
    with pytest.raises(ValueError, match="Invalid period"):
        QueryPlan.from_dict({**plan.to_dict(), "window": {"end": "2026-01-01"}})
