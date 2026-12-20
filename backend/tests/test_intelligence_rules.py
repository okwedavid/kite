from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app import intelligence_rules as rules
from app.db import Database, Report, Signal
from app.intelligence_query import Intent, Period, QueryPlan
from app.schemas import ChatOut

NOW = datetime(2026, 7, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)
CURRENT = Period(start=NOW - 3 * DAY, end=NOW, label="current three days")
BASELINE = Period(start=NOW - 6 * DAY, end=NOW - 3 * DAY, label="prior three days")


@pytest.fixture
def session() -> Iterator[Session]:
    db = Database("sqlite://")
    db.create()
    with db.session() as connection:
        yield connection
    db.engine.dispose()


def signal(identifier: str, days_ago: float, **changes: Any) -> Signal:
    return Signal(
        **{
            "id": identifier,
            "title": f"Regional transport bulletin {identifier}",
            "description": "Stored monitoring item.",
            "category": "mobility",
            "location": "Port Harcourt",
            "lat": None,
            "lon": None,
            "precision": "unknown",
            "observed_at": NOW - days_ago * DAY,
            "retrieved_at": NOW,
            "source": "gdelt",
            "source_url": f"https://www.example.com/news/{identifier}",
            "status": "UNVERIFIED",
            "demo": False,
            "provenance": {"time_basis": "GDELT seen date"},
            **changes,
        }
    )


def report(identifier: str, status: str, **changes: Any) -> Report:
    return Report(
        **{
            "id": identifier,
            "description": f"Private material {identifier}",
            "category": "mobility",
            "location": "Port Harcourt",
            "observed_at": NOW - DAY,
            "created_at": NOW - DAY,
            "status": status,
            "review_note": f"Moderation note {identifier}",
            "fingerprint": identifier,
            **changes,
        }
    )


def run(session: Session, intent: Intent, *, demo: bool = False, **changes: Any) -> ChatOut:
    plan = QueryPlan(
        **{
            "intent": intent,
            "locations": (),
            "category": None,
            "status": None,
            "source": None,
            "window": CURRENT,
            "baseline": None,
            "terms": (),
            "explicit": True,
            "clarification": None,
            **changes,
        }
    )
    result = rules.run_intelligence(session, plan, demo=demo, now=NOW)
    assert result is not None
    return result


def rows(result: ChatOut) -> list[list[str]]:
    return next(block["rows"] for block in result.blocks if block["type"] == "table")


def ids(result: ChatOut) -> set[str | None]:
    return {citation.signal_id for citation in result.citations}


def test_period_half_open_boundaries_and_distinct_reporting(session: Session) -> None:
    session.add_all(
        [
            signal("now", 0),
            signal("primary", 1),
            signal(
                "duplicate",
                2,
                source="premium-times",
                source_url="http://example.com/news/primary/?utm_source=mirror#story",
            ),
            signal("current-boundary", 3),
            signal("prior-boundary", 6),
            signal("prior-outside", 6.01),
            signal("model", 1, source="open-meteo"),
            signal("demo-current", 1, source="synthetic", demo=True),
        ]
    )
    session.flush()
    live = run(session, Intent.PERIOD_COMPARE, baseline=BASELINE)
    assert rows(live) == [["Live-source", "2", "1"]]
    assert "+100.0%" in live.answer and "not unique incidents" in live.answer
    assert ids(live) == {"primary", "current-boundary", "prior-boundary"}
    demo = run(session, Intent.PERIOD_COMPARE, demo=True, baseline=BASELINE)
    assert rows(demo) == [["Live-source", "2", "1"], ["Synthetic demo", "1", "0"]]
    assert "undefined with a zero baseline" in demo.answer
    assert ids(demo) == ids(live) | {"demo-current"}


def test_period_unclear_overlap_and_unequal_duration(session: Session) -> None:
    session.add_all([signal("current", 1), signal("previous", 4)])
    session.flush()
    shorter = Period(start=NOW - 5 * DAY, end=NOW - 3 * DAY, label="two days")
    result = run(session, Intent.PERIOD_COMPARE, baseline=shorter)
    assert rows(result) == [["Live-source", "1", "1"]]
    assert "no trend or percentage is inferred" in result.answer
    overlap = run(session, Intent.PERIOD_COMPARE, baseline=CURRENT)
    assert "non-overlapping" in overlap.answer and not overlap.citations


def test_location_comparison_and_rankings_group_stored_fields(session: Session) -> None:
    session.add_all(
        [
            signal(
                "a",
                1,
                location="Pórt-Harcourt, Nigeria",
                title="Flooded underpass disrupts transit",
            ),
            signal("b", 2, location="PHC", title="Bus terminal diverts passengers"),
            signal(
                "c",
                1,
                location="Eleme",
                category="services",
                source="nema",
                title="Port Harcourt officials discuss Eleme water access",
            ),
            signal("d", 1, location="Eleme", category="health", source="premium-times"),
            signal("e", 2, location="Eleme", category="services", source="nema"),
            signal("middle", 1, location="Woji", title="Floodplain work planned"),
        ]
    )
    session.flush()
    comparison = run(
        session, Intent.LOCATION_COMPARE, locations=("Eleme", "Port Harcourt", "Bonny")
    )
    assert rows(comparison) == [
        ["Live-source", "Eleme", "3"],
        ["Live-source", "Port Harcourt", "2"],
        ["Live-source", "Bonny", "0"],
    ]
    assert "middle" not in ids(comparison)
    assert rows(run(session, Intent.LOCATION_RANK)) == [
        ["Live-source", "Eleme", "3"],
        ["Live-source", "Port Harcourt", "2"],
        ["Live-source", "Woji", "1"],
    ]
    assert rows(run(session, Intent.CATEGORY_RANK)) == [
        ["Live-source", "mobility", "3"],
        ["Live-source", "services", "2"],
        ["Live-source", "health", "1"],
    ]
    assert rows(run(session, Intent.SOURCE_RANK)) == [
        ["Live-source", "gdelt", "3"],
        ["Live-source", "nema", "2"],
        ["Live-source", "premium-times", "1"],
    ]
    assert ids(run(session, Intent.CATEGORY_RANK, terms=("flood",))) == {"a"}


def test_publication_only_accepts_known_local_rss_provenance(session: Session) -> None:
    basis = {"time_basis": rules.PUBLICATION_BASIS}
    session.add_all(
        [
            signal("rss", 1, source="nema", provenance=basis),
            signal("unproven", 1, source="nema", provenance={}),
            signal("seen", 1),
            signal("wrong-source", 1, provenance=basis),
            signal("weather", 1, source="open-meteo", provenance={"time_basis": "model time"}),
        ]
    )
    session.flush()
    result = run(session, Intent.SOURCE_RANK, time_basis="publication")
    assert rows(result) == [["Live-source", "nema", "1"]]
    assert ids(result) == {"rss"}
    assert "known publication-time provenance" in result.answer
    search = run(session, Intent.SEARCH, time_basis="publication")
    assert ids(search) == {"rss"}
    assert rows(search) == [["Regional transport bulletin rss", "2026-07-09 12:00 UTC", "nema"]]
    assert rules.run_intelligence(session, QueryPlan(), demo=False, now=NOW) is None


def test_verification_never_reads_or_cites_hidden_signal_material(session: Session) -> None:
    session.add_all(
        [
            report("accepted", "VERIFIED"),
            report("pending", "UNVERIFIED"),
            report("rejected", "REJECTED"),
            report("rejected-elsewhere", "REJECTED", location="Eleme"),
            report("old-rejected", "REJECTED", observed_at=NOW - 10 * DAY),
            signal(
                "report-accepted",
                1,
                title="Accepted public description",
                source="community",
                status="VERIFIED",
                source_url=None,
            ),
            signal(
                "report-pending",
                1,
                title="Hidden pending description",
                source="community",
                status="VERIFIED",
            ),
            signal(
                "report-orphan",
                1,
                title="Hidden orphan description",
                source="community",
                status="VERIFIED",
            ),
            signal(
                "report-rejected",
                1,
                title="Hidden rejected description",
                source="community",
                status="VERIFIED",
            ),
            signal("rejected-news", 1, title="Hidden news description", status="REJECTED"),
            signal("seen", 1),
        ]
    )
    session.flush()
    result = run(session, Intent.VERIFICATION, locations=("Port Harcourt",))
    assert rows(result) == [
        ["Live-source", "VERIFIED", "1"],
        ["Live-source", "UNVERIFIED", "1"],
        ["Community report ledger", "REJECTED", "1"],
    ]
    assert ids(result) == {"report-accepted", "seen"}
    accepted = next(
        citation for citation in result.citations if citation.signal_id == "report-accepted"
    )
    assert accepted.label == "Accepted public description" and accepted.url is None
    assert "no rejected signal was examined" in result.answer
    assert all(
        word not in result.model_dump_json()
        for word in (
            "Hidden",
            "Private material",
            "Moderation note",
            "report-rejected",
            "report-pending",
        )
    )
    filtered = run(session, Intent.VERIFICATION, status="REJECTED", terms=("description",))
    assert rows(filtered) == [] and not filtered.citations
    assert "ledger count is not available" in filtered.answer


def test_related_requires_distinct_domains_and_shared_specific_topics(session: Session) -> None:
    session.add_all(
        [
            signal("a", 1, title="Creek dredging damages footbridge supports"),
            signal(
                "b",
                1.5,
                title="Creek dredging disrupts footbridge repairs",
                source_url="https://editorial.example.org/report/footbridge",
            ),
            signal(
                "copy",
                2,
                title="Creek dredging damages footbridge supports",
                source_url="https://another.example.org/news/syndicated",
            ),
            signal(
                "same-publisher",
                1.2,
                title="Creek dredging delays footbridge opening",
                source_url="https://news.example.com/news/footbridge",
            ),
            signal(
                "wrong-place",
                1,
                location="Eleme",
                title="Creek dredging disrupts footbridge repairs",
                source_url="https://regional.example.net/report/eleme",
            ),
        ]
    )
    session.flush()
    result = run(session, Intent.RELATED)
    assert {"a", "b"} <= ids(result)
    assert ids(result).isdisjoint({"copy", "wrong-place"})
    assert "independent corroboration" in result.answer
    for first, second, _ in rows(result):
        assert not (
            {first, second}
            == {
                "Creek dredging damages footbridge supports",
                "Creek dredging delays footbridge opening",
            }
        )


def test_conflict_requires_explicit_same_site_date_and_measure(session: Session) -> None:
    session.add_all(
        [
            signal(
                "a", 1, location="Eleme", title="On 2026-07-08, 2 schools were closed in Eleme."
            ),
            signal(
                "b",
                1.1,
                location="Eleme",
                title="On 2026-07-08, 8 schools were closed in Eleme.",
                source_url="https://publisher.example.net/news/eleme-schools",
            ),
            signal(
                "different-day",
                1.2,
                location="Eleme",
                title="On 2026-07-07, 4 schools were closed in Eleme.",
                source_url="https://agency.example.org/news/eleme-schools",
            ),
            signal(
                "different-metric",
                1.2,
                location="Eleme",
                title="On 2026-07-08, 4 lanes were closed in Eleme.",
                source_url="https://agency.example.org/news/eleme-lanes",
            ),
            signal(
                "hedged",
                1.2,
                location="Eleme",
                title="On 2026-07-08, about 11 schools were closed in Eleme.",
                source_url="https://agency.example.org/news/eleme-estimate",
            ),
            signal(
                "undated",
                1.2,
                location="Eleme",
                title="Four schools were closed in Eleme.",
                source_url="https://agency.example.org/news/undated",
            ),
        ]
    )
    session.flush()
    result = run(session, Intent.CONFLICT)
    assert ids(result) == {"a", "b"}
    assert "reports 2" in result.answer and "reports 8" in result.answer
    assert "do not establish which value is correct" in result.answer
    impossible = run(session, Intent.CONFLICT, terms=("lanes",))
    assert "Not enough comparable evidence" in impossible.answer and not impossible.citations


def test_overflow_reports_incomplete_without_partial_calculation(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rules, "CANDIDATE_LIMIT", 2)
    monkeypatch.setattr(rules, "PAIR_CANDIDATE_LIMIT", 2)
    session.add_all(
        [signal("current", 1), signal("prior-a", 4), signal("prior-b", 5), signal("prior-c", 6)]
    )
    session.flush()
    result = run(session, Intent.PERIOD_COMPARE, baseline=BASELINE)
    assert "Incomplete results" in result.answer and not result.citations
    session.add_all([signal("current-a", 1), signal("current-b", 1)])
    session.flush()
    capped = run(session, Intent.RELATED, terms=("unmatched",))
    assert "Incomplete results" in capped.answer and not capped.citations
    assert not any(block["type"] == "table" for block in capped.blocks)
