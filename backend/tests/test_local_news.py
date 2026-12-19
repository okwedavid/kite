from datetime import UTC, datetime, timedelta, timezone
from xml.sax.saxutils import escape

import pytest

from app.local_news import (
    LOCAL_NEWS_SOURCES,
    MAX_FEED_BYTES,
    MAX_ITEMS,
    local_news_signals,
    parse_rss,
    valid_local_news_body,
)
from app.schemas import Precision, Verification

AREA = "Port Harcourt"
DATE = "Thu, 17 Dec 2026 14:30:00 +0100"
PUBLISHED = datetime(2026, 12, 17, 13, 30, tzinfo=UTC)
RETRIEVED = datetime(2026, 12, 17, 14, tzinfo=UTC)
CHANNELS = "https://www.channelstv.com/report/"


def rss(*items: str) -> bytes:
    return (
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
        f"<channel><title>Fixture</title>{''.join(items)}</channel></rss>"
    ).encode()


def entry(title: str, url: str = CHANNELS, *, date: str = DATE, extra: str = "") -> str:
    return (
        f"<item><title>{escape(title)}</title><link>{escape(url)}</link>"
        f"<pubDate>{escape(date)}</pubDate>{extra}</item>"
    )


def test_headline_to_signal_without_body_or_geolocation() -> None:
    raw = rss(
        entry(
            "  Port‑Harcourt &amp; environs  ",
            CHANNELS + "#comments",
            extra="<description>Do not store this excerpt</description>"
            "<content:encoded>Do not store the story</content:encoded>",
        ),
        entry("Rivers State duplicate"),
    )
    body = parse_rss("channels-tv", raw, AREA)
    assert body == {
        "items": [
            {
                "title": "Port‑Harcourt & environs",
                "url": CHANNELS,
                "published_at": PUBLISHED.isoformat(),
                "match_basis": "headline",
            }
        ]
    }
    assert valid_local_news_body("channels-tv", body)
    [signal] = local_news_signals(
        "channels-tv", body, RETRIEVED.astimezone(timezone(timedelta(hours=1))), AREA
    )
    [again] = local_news_signals("channels-tv", body, RETRIEVED, AREA)
    assert signal.id == again.id
    assert signal.observed_at == PUBLISHED and signal.observed_at.tzinfo is UTC
    assert signal.retrieved_at == RETRIEVED and signal.retrieved_at.tzinfo is UTC
    assert signal.status == Verification.UNVERIFIED and not signal.demo
    assert signal.precision == Precision.UNKNOWN and signal.lat is signal.lon is None
    assert signal.source == "channels-tv" and signal.source_url == CHANNELS
    assert signal.location == AREA
    assert signal.provenance["endpoint"] == LOCAL_NEWS_SOURCES["channels-tv"][1]
    assert signal.provenance["source_kind"] == "publisher_report"
    assert signal.provenance["time_basis"] == "RSS publication date, not incident time"


def test_filters_geography_in_headline_tag_and_visible_excerpt_only() -> None:
    base = "https://www.premiumtimesng.com/"
    body = parse_rss(
        "premium-times",
        rss(
            entry("High water in rivers across Europe", base + "rivers-state/"),
            entry("Pollution in Cross River State", base + "cross-river/"),
            entry("Ports update", base + "tagged/", extra="<category>Rivers State</category>"),
            entry(
                "Public works update",
                base + "excerpt/",
                extra="<description><![CDATA[<p>Crews arrived in Obio/Akpor.</p>]]></description>",
            ),
            entry(
                "Housing update",
                base + "hidden/",
                extra="<description><![CDATA[<img alt='Rivers State'>"
                "<script>Rivers State</script>]]></description>"
                "<content:encoded>Port Harcourt</content:encoded>",
            ),
            entry("Rivers: Council publishes timetable", base + "headline/"),
        ),
        "Rivers State",
    )
    assert [item["match_basis"] for item in body["items"]] == [
        "feed tag",
        "feed excerpt",
        "headline",
    ]
    assert all("Crews arrived" not in str(item) for item in body["items"])
    assert parse_rss("channels-tv", rss(entry("Port Harcourt council")), "Lagos") == {"items": []}


def test_nema_provenance_distinguishes_official_publications_from_live_alerts() -> None:
    source = "nema"
    body = parse_rss(
        source, rss(entry("Flood advice for Rivers State", "https://nema.gov.ng/advice/")), AREA
    )
    [signal] = local_news_signals(source, body, RETRIEVED, AREA)
    assert signal.provenance["source_kind"] == "official_publication"
    assert signal.provenance["publisher"] == "NEMA Nigeria"
    assert signal.status == Verification.UNVERIFIED
    assert "not a live alert" in signal.description
    unrelated = rss(entry("Flood advice for Kano", "https://nema.gov.ng/kano/"))
    empty = parse_rss(source, unrelated, AREA)
    assert valid_local_news_body(source, empty)
    assert list(local_news_signals(source, empty, RETRIEVED, AREA)) == []


@pytest.mark.parametrize(
    "url",
    [
        "http://www.channelstv.com/report/",
        "https://www.channelstv.com.example.org/report/",
        "https://nema.gov.ng/report/",
        "https://www.channelstv.com@evil.example/report/",
        "https://user@www.channelstv.com/report/",
        "https://www.channelstv.com:443/report/",
        "https://www.channelstv.com/\u200breport/",
        "//www.channelstv.com/report/",
    ],
)
def test_rejects_untrusted_article_urls(url: str) -> None:
    body = parse_rss("channels-tv", rss(entry("Port Harcourt", url)), AREA)
    assert body["items"] == []


def test_missing_bad_and_future_publication_dates_never_become_event_times() -> None:
    body = parse_rss(
        "channels-tv",
        rss(
            entry("Port Harcourt", date=""),
            entry("Port Harcourt", date="garbage"),
            entry("Port Harcourt", date="Thu, 17 Dec 2026 14:30:00"),
            entry("Port Harcourt", date="Thu, 17 Dec 2026 14:30:00 GMT"),
        ),
        AREA,
    )
    assert len(body["items"]) == 1
    assert list(local_news_signals("channels-tv", body, RETRIEVED, AREA)) == []
    assert not valid_local_news_body("channels-tv", {"items": [{"title": "Port Harcourt"}]})


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b" " * (MAX_FEED_BYTES + 1),
        b"<rss><channel>",
        b"<rss><channel/></rss>",
        b"<html><title>Access denied</title></html>",
        b'<!DOCTYPE rss [<!ENTITY a "Port Harcourt">]>' + rss(),
        rss().decode().encode("utf-16"),
        rss("<nested>" * 32 + "</nested>" * 32),
        rss("<node/>" * 12_001),
    ],
)
def test_bad_feeds_fail_without_normalizing(raw: bytes) -> None:
    with pytest.raises(ValueError):
        parse_rss("channels-tv", raw, AREA)


def test_scan_is_bounded() -> None:
    assert parse_rss("channels-tv", rss(), AREA) == {"items": []}
    raw = rss(*(entry("Other story") for _ in range(MAX_ITEMS)), entry("Port Harcourt"))
    assert parse_rss("channels-tv", raw, AREA) == {"items": []}
    with pytest.raises(ValueError, match="unknown local RSS source"):
        parse_rss("https://example.org/feed", rss(), AREA)
