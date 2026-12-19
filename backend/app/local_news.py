import hashlib
import re
import unicodedata
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from itertools import islice
from typing import Literal, TypedDict
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from .db import Signal
from .schemas import Category, Precision, Verification, utc

LOCAL_NEWS_SOURCES = {
    "channels-tv": ("Channels Television", "https://www.channelstv.com/feed/", 30.0),
    "premium-times": (
        "Premium Times (Rivers State)",
        "https://www.premiumtimesng.com/tag/rivers-state/feed",
        10.0,
    ),
    "nema": ("NEMA Nigeria", "https://nema.gov.ng/feed/", 10.0),
}

MAX_FEED_BYTES = 2_000_000
MAX_ITEMS = 100
MAX_FIELD = 8_192
_AREA_NAMES = {
    "port harcourt",
    "portharcourt",
    "rivers",
    "rivers state",
    "port harcourt rivers state",
}
_PLACE = re.compile(
    r"\b(?:port ?harcourt|rivers (?:state|police|government|govt|governor|assembly|residents)"
    r"|obio ?akpor|eleme|ikwerre|oyigbo|ogoni|okrika|omoku|ahoada|okirika"
    r"|bonny (?:island|lga)|cross river and rivers states|bayelsa and rivers states)\b"
)
_RIVERS_CONTEXT = re.compile(r"^(?i:rivers)\s*[:—–]|\b(?i:in)\s+Rivers(?=\s*[,.;:!?—–]|$)")
_UNSAFE_XML = re.compile(r"<!DOCTYPE|<!ENTITY", re.IGNORECASE)
Basis = Literal["headline", "feed excerpt", "feed tag"]
_BASES = {"headline", "feed excerpt", "feed tag"}


class FeedItem(TypedDict):
    title: str
    url: str
    published_at: str
    match_basis: Basis


class _BoundedTree(ET.TreeBuilder):
    depth = 0
    nodes = 0

    def start(self, tag: str, attrs: dict[str, str]) -> ET.Element:
        self.depth += 1
        self.nodes += 1
        if self.depth > 32 or self.nodes > 12_000:
            raise ValueError("RSS XML structure exceeds limits")
        return super().start(tag, attrs)

    def end(self, tag: str) -> ET.Element:
        self.depth -= 1
        return super().end(tag)


class _PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden = tag

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = None

    def handle_data(self, data: str) -> None:
        if self.hidden is None:
            self.parts.append(data)


def _plain(value: str) -> str:
    parser = _PlainText()
    try:
        parser.feed(value[:MAX_FIELD])
        parser.close()
    except (ValueError, AssertionError):
        return ""
    plain = " ".join(parser.parts)
    return " ".join("".join(c if c.isprintable() else " " for c in plain).split())


def _words(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", value))


def _mentions_place(value: str) -> bool:
    return bool(_PLACE.search(_words(value)) or _RIVERS_CONTEXT.search(value))


def _match(item: ET.Element, title: str) -> Basis | None:
    if _mentions_place(title):
        return "headline"
    for tag in islice(item.iterfind("category"), 32):
        name = _plain(tag.text or "")
        if _words(name) in _AREA_NAMES or _mentions_place(name):
            return "feed tag"
    if _mentions_place(_plain(item.findtext("description", ""))):
        return "feed excerpt"
    return None


def _article_url(source: str, value: str) -> str | None:
    if len(value) > 2048 or any(c.isspace() or not c.isprintable() or c == "\\" for c in value):
        return None
    domain = urlsplit(LOCAL_NEWS_SOURCES[source][1]).netloc.removeprefix("www.")
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    host = parsed.netloc.lower()
    if (
        parsed.scheme != "https"
        or host not in {domain, f"www.{domain}"}
        or parsed.path in {"", "/"}
    ):
        return None
    return urlunsplit(("https", host, parsed.path, parsed.query, ""))


def _publication_date(value: str) -> datetime | None:
    if len(value) > 100:
        return None
    try:
        try:
            when = datetime.fromisoformat(value)
        except ValueError:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None and value.endswith(" -0000"):
                when = when.replace(tzinfo=UTC)
        return when.astimezone(UTC) if when.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def parse_rss(source: str, payload: bytes | bytearray, area: str) -> dict[str, list[FeedItem]]:
    if source not in LOCAL_NEWS_SOURCES:
        raise ValueError("unknown local RSS source")
    if not payload or len(payload) > MAX_FEED_BYTES:
        raise ValueError("RSS response size outside limits")
    xml = payload.decode("utf-8-sig")
    if "\x00" in xml or _UNSAFE_XML.search(xml):
        raise ValueError("unsupported RSS XML")
    try:
        root = ET.fromstring(xml, parser=ET.XMLParser(target=_BoundedTree()))
    except ET.ParseError as exc:
        raise ValueError("invalid RSS XML") from exc
    channel = root.find("channel") if root.tag == "rss" else None
    if channel is None or not channel.findtext("title", "").strip():
        raise ValueError("invalid RSS channel")
    items: list[FeedItem] = []
    if _words(area) not in _AREA_NAMES:
        return {"items": items}
    seen: set[str] = set()
    for item in islice(channel.iterfind("item"), MAX_ITEMS):
        title = _plain(item.findtext("title", ""))[:300]
        url = _article_url(source, item.findtext("link", "").strip())
        published = _publication_date(item.findtext("pubDate", "").strip())
        if not title or not url or published is None or url in seen:
            continue
        basis = _match(item, title)
        if basis is None:
            continue
        seen.add(url)
        items.append(
            {
                "title": title,
                "url": url,
                "published_at": published.isoformat(),
                "match_basis": basis,
            }
        )
    return {"items": items}


def _valid_item(source: str, item: object) -> bool:
    if not isinstance(item, dict) or set(item) != {"title", "url", "published_at", "match_basis"}:
        return False
    title, url, published, basis = (
        item[k] for k in ("title", "url", "published_at", "match_basis")
    )
    return (
        isinstance(title, str)
        and 0 < len(title) <= 300
        and isinstance(url, str)
        and _article_url(source, url) == url
        and isinstance(published, str)
        and _publication_date(published) is not None
        and isinstance(basis, str)
        and basis in _BASES
    )


def valid_local_news_body(source: str, body: object) -> bool:
    if source not in LOCAL_NEWS_SOURCES or not isinstance(body, dict) or set(body) != {"items"}:
        return False
    items = body["items"]
    return (
        isinstance(items, list)
        and len(items) <= MAX_ITEMS
        and all(_valid_item(source, item) for item in items)
    )


def local_news_signals(
    source: str, body: object, retrieved_at: datetime, area: str
) -> Iterator[Signal]:
    if (
        _words(area) not in _AREA_NAMES
        or not isinstance(body, dict)
        or not valid_local_news_body(source, body)
    ):
        return
    publisher, endpoint, _ = LOCAL_NEWS_SOURCES[source]
    retrieved = utc(retrieved_at)
    official = source == "nema"
    for item in body["items"]:
        published = _publication_date(item["published_at"])
        if published is None or published > retrieved + timedelta(minutes=5):
            continue
        url = item["url"]
        identifier = hashlib.sha256(url.encode()).hexdigest()[:24]
        yield Signal(
            id=f"{source}-{identifier}",
            title=item["title"],
            description=(
                "Official agency publication matched the monitoring area; this is not a live alert."
                if official
                else "Publisher report matched the monitoring area; the reported event is unverified."
            ),
            category=Category.OTHER,
            location=area,
            precision=Precision.UNKNOWN,
            lat=None,
            lon=None,
            observed_at=published,
            retrieved_at=retrieved,
            source=source,
            source_url=url,
            status=Verification.UNVERIFIED,
            demo=False,
            provenance={
                "endpoint": endpoint,
                "publisher": publisher,
                "source_kind": "official_publication" if official else "publisher_report",
                "time_basis": "RSS publication date, not incident time",
                "location_basis": f"Port Harcourt/Rivers State text match in {item['match_basis']}, not geolocation",
            },
        )
