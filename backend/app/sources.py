import hashlib
import json
import math
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from shapely.geometry import LineString, Point, mapping
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .config import Settings
from .db import CacheEntry, Database, IngestionJob, MapFeature, Signal, SourceState
from .local_news import LOCAL_NEWS_SOURCES, local_news_signals, parse_rss, valid_local_news_body
from .map_snapshot import SNAPSHOT_SOURCE, SNAPSHOT_TITLE, SNAPSHOT_URL, load_map_snapshot
from .schemas import Category, IngestionOut, Precision, SourceOut, Verification, utc

GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
WEATHER = "https://api.open-meteo.com/v1/forecast"
OVERPASS = "https://overpass-api.de/api/interpreter"
SOURCES = {
    "gdelt": ("GDELT DOC", GDELT, 5.0),
    "open-meteo": ("Open-Meteo", WEATHER, 1.0),
    "osm": ("OpenStreetMap contributors (Overpass)", OVERPASS, 2.0),
}


def stable_id(source: str, key: str) -> str:
    return f"{source}-{hashlib.sha256(key.encode()).hexdigest()[:24]}"


def text(value: Any, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def safe_url(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username:
            return value
    except ValueError:
        pass
    return None


def pair(lat: Any, lon: Any) -> tuple[float, float] | None:
    if type(lat) not in {float, int} or type(lon) not in {float, int}:
        return None
    return (float(lon), float(lat)) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def source_list(
    session: Session,
    demo: bool,
    max_age: int,
    keys: dict[str, str],
    providers: dict[str, tuple[str, str, float]],
    area: str,
    regional: bool,
) -> list[SourceOut]:
    result = []
    now = datetime.now(UTC)
    for identifier, (title, url, _) in providers.items():
        state = session.get(SourceState, keys[identifier])
        expired = bool(
            state
            and state.last_success_at
            and now - utc(state.last_success_at) > timedelta(seconds=max_age)
        )
        result.append(
            SourceOut(
                id=identifier,
                title=title,
                url=url,
                status=("degraded" if expired else state.status) if state else "not_run",
                last_attempt_at=state.last_attempt_at if state else None,
                last_success_at=state.last_success_at if state else None,
                error=(state.error or ("last successful retrieval expired" if expired else None))
                if state
                else None,
                cached=state.cached if state else False,
            )
        )
    if regional:
        snapshot_at = session.scalar(
            select(func.max(MapFeature.retrieved_at)).where(
                MapFeature.source == SNAPSHOT_SOURCE, MapFeature.location == area
            )
        )
        if snapshot_at is not None:
            result.append(
                SourceOut(
                    id=SNAPSHOT_SOURCE,
                    title=SNAPSHOT_TITLE,
                    url=SNAPSHOT_URL,
                    status="available",
                    last_success_at=snapshot_at,
                    cached=True,
                )
            )
    result.append(
        SourceOut(id="community", title="Community reports", url=None, status="available")
    )
    if demo:
        result.append(
            SourceOut(
                id="synthetic",
                title="Synthetic demonstration (not real events)",
                url=None,
                status="available",
                demo=True,
            )
        )
    return result


@dataclass(frozen=True)
class Fetch:
    body: dict[str, Any] | None
    retrieved_at: datetime | None
    error: str | None = None
    cached: bool = False


class Ingestor:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ):
        self.db = db
        self.settings = settings
        self.transport = transport
        self.lock = Lock()
        self.requested: dict[str, float] = {}
        self.rate_limited_until: dict[str, float] = {}

    def providers(self) -> dict[str, tuple[str, str, float]]:
        providers = SOURCES.copy()
        if self.settings.regional_sources:
            providers.update(LOCAL_NEWS_SOURCES)
        if self.settings.open_meteo_api_key.get_secret_value().strip():
            providers["open-meteo"] = (
                "Open-Meteo (customer endpoint)",
                "https://customer-api.open-meteo.com/v1/forecast",
                1.0,
            )
        return providers

    def params(self, source: str) -> dict[str, str]:
        s = self.settings
        if source in LOCAL_NEWS_SOURCES:
            return {}
        if source == "gdelt":
            return {
                "query": f'"{s.area}"',
                "mode": "artlist",
                "format": "json",
                "maxrecords": "50",
                "timespan": "3d",
            }
        if source == "open-meteo":
            return {
                "latitude": str(s.lat),
                "longitude": str(s.lon),
                "current": "temperature_2m,precipitation",
                "timezone": "GMT",
            }
        around = f"around:{s.radius_m},{s.lat},{s.lon}"
        return {
            "data": (
                f'[out:json][timeout:10];(node["amenity"~"^(hospital|clinic|fire_station|shelter)$"]({around});'
                f'way["highway"~"^(primary|secondary|tertiary)$"]({around}););out geom 100;'
            )
        }

    def cache_key(self, source: str) -> str:
        request: list[Any] = [self.providers()[source][1], self.params(source)]
        if source in LOCAL_NEWS_SOURCES:
            request.append(self.settings.area)
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

    def statuses(self, session: Session) -> list[SourceOut]:
        providers = self.providers()
        return source_list(
            session,
            self.settings.demo,
            self.settings.stale_seconds,
            {source: self.cache_key(source)[:30] for source in providers},
            providers,
            self.settings.area,
            self.settings.regional_sources,
        )

    def fetch(self, client: httpx.Client, source: str) -> tuple[str, Fetch]:
        _, url, gap = self.providers()[source]
        params = self.params(source)
        if source == "open-meteo" and (
            secret := self.settings.open_meteo_api_key.get_secret_value().strip()
        ):
            params["apikey"] = secret
        key = self.cache_key(source)
        with self.db.session() as session:
            cache = session.get(CacheEntry, key)
        if cache and self.payload_error(source, cache.body, utc(cache.retrieved_at)):
            cache = None
        age = (datetime.now(UTC) - utc(cache.retrieved_at)).total_seconds() if cache else math.inf
        if cache and age < self.settings.cache_seconds:
            return key, Fetch(cache.body, utc(cache.retrieved_at), cached=True)
        paused = self.rate_limited_until.get(source, 0) > time.monotonic()
        error = "waiting after upstream rate limit" if paused else "upstream unavailable"
        for attempt in range(0 if paused else 2):
            earliest = self.requested.get(source, -math.inf) + gap
            while (remaining := earliest - time.perf_counter()) > 0:
                time.sleep(remaining)
            self.requested[source] = time.perf_counter()
            try:
                payload = bytearray()
                deadline = time.perf_counter() + 12
                with client.stream("GET", url, params=params) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        payload.extend(chunk)
                        if len(payload) > 2_000_000 or time.perf_counter() > deadline:
                            raise ValueError("response limit exceeded")
                body = (
                    parse_rss(source, payload, self.settings.area)
                    if source in LOCAL_NEWS_SOURCES
                    else json.loads(payload)
                )
                now = datetime.now(UTC)
                payload_error = self.payload_error(source, body, now)
                if payload_error is None:
                    return key, Fetch(body, now)
                error = payload_error
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                error = f"upstream HTTP {code}"
                if code not in {408, 429, 500, 502, 503, 504}:
                    break
                retry_after = exc.response.headers.get("retry-after", "")
                if code == 429 or retry_after:
                    delay = 900.0
                    try:
                        delay = (
                            float(retry_after)
                            if retry_after.isdecimal()
                            else (
                                utc(parsedate_to_datetime(retry_after)) - datetime.now(UTC)
                            ).total_seconds()
                        )
                    except (ValueError, TypeError, OverflowError):
                        pass
                    self.rate_limited_until[source] = time.monotonic() + max(60, min(delay, 86400))
                    break
            except (httpx.RequestError, ValueError, RecursionError):
                error = "upstream timed out or returned an invalid response"
            if attempt == 0:
                time.sleep(0.5)
        if cache and datetime.now(UTC) - utc(cache.retrieved_at) < timedelta(
            seconds=self.settings.stale_seconds
        ):
            return key, Fetch(cache.body, utc(cache.retrieved_at), error, cached=True)
        return key, Fetch(None, None, error)

    def payload_error(self, source: str, body: Any, retrieved_at: datetime) -> str | None:
        if not self.valid(source, body):
            return "invalid upstream payload"
        sample = Fetch(body, retrieved_at)
        if (
            source == "gdelt"
            and body["articles"]
            and next(self.signals(source, sample), None) is None
        ):
            return "upstream returned articles but none were usable"
        if source == "osm" and body["elements"] and next(self.features(sample), None) is None:
            return "upstream returned elements but none were usable"
        return None

    @staticmethod
    def valid(source: str, body: Any) -> bool:
        if not isinstance(body, dict) or body.get("error") or body.get("remark"):
            return False
        if source in LOCAL_NEWS_SOURCES:
            return valid_local_news_body(source, body)
        if source == "gdelt":
            return isinstance(body.get("articles"), list)
        if source == "osm":
            return isinstance(body.get("elements"), list)
        current = body.get("current")
        if not isinstance(current, dict) or not isinstance(current.get("time"), str):
            return False
        try:
            datetime.fromisoformat(current["time"])
        except ValueError:
            return False
        return (
            all(
                type(current.get(key)) in {int, float} and -1000 < current[key] < 10000
                for key in ("temperature_2m", "precipitation")
            )
            and current["precipitation"] >= 0
        )

    def signals(self, source: str, fetch: Fetch) -> Iterator[Signal]:
        if fetch.body is None or fetch.retrieved_at is None:
            return
        observed = fetch.retrieved_at
        if source in LOCAL_NEWS_SOURCES:
            yield from local_news_signals(source, fetch.body, observed, self.settings.area)
            return
        endpoint = self.providers()[source][1]
        provenance: dict[str, Any] = {"endpoint": endpoint, "query": self.params(source)}
        common: dict[str, Any] = {
            "location": self.settings.area,
            "precision": Precision.AREA,
            "retrieved_at": observed,
            "source": source,
            "demo": False,
            "status": Verification.UNVERIFIED,
        }
        if source == "gdelt":
            for article in fetch.body["articles"][:50]:
                if not isinstance(article, dict):
                    continue
                url, title = safe_url(article.get("url")), text(article.get("title"), 300)
                if not url or not title or not isinstance(article.get("seendate"), str):
                    continue
                try:
                    seen = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(
                        tzinfo=UTC
                    )
                except ValueError:
                    continue
                yield Signal(
                    id=stable_id(source, url),
                    title=title,
                    description="News headline matched the area query; event location and time are not verified.",
                    category=Category.OTHER,
                    lat=None,
                    lon=None,
                    observed_at=seen,
                    source_url=url,
                    provenance={
                        **provenance,
                        "time_basis": "GDELT seen date",
                        "location_basis": "query only",
                    },
                    **common,
                )
        if source == "open-meteo":
            current = fetch.body["current"]
            when = utc(datetime.fromisoformat(current["time"]))
            yield Signal(
                id=stable_id(source, f"{self.settings.lat}:{self.settings.lon}:{when.isoformat()}"),
                title="Open-Meteo weather estimate",
                description=f"Estimated temperature {current['temperature_2m']} °C; precipitation {current['precipitation']} mm for the reported interval.",
                category=Category.OTHER,
                lat=self.settings.lat,
                lon=self.settings.lon,
                observed_at=when,
                source_url=str(httpx.URL(endpoint, params=self.params(source))),
                provenance={
                    **provenance,
                    "time_basis": "model time",
                    "location_basis": "requested model grid area",
                    "rainfall_mm": current["precipitation"],
                    "interval_seconds": current.get("interval"),
                },
                **common,
            )

    def features(self, fetch: Fetch) -> Iterator[MapFeature]:
        if fetch.body is None or fetch.retrieved_at is None:
            return
        for item in fetch.body["elements"][:100]:
            if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0:
                continue
            osm_type = item.get("type")
            tags = item.get("tags")
            if not isinstance(tags, dict):
                continue
            coordinates = pair(item.get("lat"), item.get("lon"))
            points = item.get("geometry")
            if (
                osm_type == "node"
                and coordinates
                and tags.get("amenity")
                in (
                    "hospital",
                    "clinic",
                    "fire_station",
                    "shelter",
                )
            ):
                geometry = mapping(Point(coordinates))
                kind, fallback = "facility", tags["amenity"].replace("_", " ").title()
            elif osm_type == "way" and isinstance(points, list) and 2 <= len(points) <= 2000:
                if tags.get("highway") not in ("primary", "secondary", "tertiary"):
                    continue
                line = [
                    pair(p.get("lat"), p.get("lon")) if isinstance(p, dict) else None
                    for p in points
                ]
                if None in line or len(set(line)) < 2:
                    continue
                geometry = mapping(LineString([p for p in line if p is not None]))
                kind, fallback = "road", "Mapped road"
            else:
                continue
            identifier = f"{osm_type}/{item['id']}"
            yield MapFeature(
                id=stable_id("osm", identifier),
                kind=kind,
                title=text(tags.get("name"), 300) or fallback,
                precision=Precision.POINT,
                location=self.settings.area,
                geometry=geometry,
                source="osm",
                source_url=f"https://www.openstreetmap.org/{identifier}",
                retrieved_at=fetch.retrieved_at,
                demo=False,
            )

    def run(self, trigger: Literal["manual", "scheduled"] = "manual") -> IngestionOut | None:
        if not self.lock.acquire(blocking=False):
            return None
        identifier, started = uuid4().hex, datetime.now(UTC)
        created = False
        try:
            with self.db.session() as session:
                session.execute(
                    update(IngestionJob)
                    .where(IngestionJob.status == "running")
                    .values(
                        status="interrupted",
                        finished_at=started,
                        result={"error": "Prior run did not finish"},
                    )
                )
                session.add(
                    IngestionJob(
                        id=identifier,
                        trigger=trigger,
                        status="running",
                        area=self.settings.area,
                        started_at=started,
                        finished_at=None,
                        result=None,
                    )
                )
                session.commit()
                created = True
            added = upserted = 0
            with httpx.Client(
                timeout=httpx.Timeout(8, connect=4),
                transport=self.transport,
                headers={"User-Agent": "KITE-Backend/0.1"},
            ) as client:
                for source in self.providers():
                    key, result = self.fetch(client, source)
                    with self.db.session() as session:
                        state = session.get(SourceState, key[:30]) or SourceState(id=key[:30])
                        state.last_attempt_at = datetime.now(UTC)
                        state.status = "degraded" if result.error else "ok"
                        state.error, state.cached = result.error, result.cached
                        if result.body is not None and result.retrieved_at is not None:
                            if not result.error:
                                state.last_success_at = result.retrieved_at
                            if not result.cached:
                                session.merge(
                                    CacheEntry(
                                        key=key, body=result.body, retrieved_at=result.retrieved_at
                                    )
                                )
                            for signal in self.signals(source, result):
                                if session.get(Signal, signal.id) is None:
                                    session.add(signal)
                                    added += 1
                            if source == "osm" and not result.cached:
                                session.execute(
                                    delete(MapFeature).where(
                                        MapFeature.source == "osm",
                                        MapFeature.location == self.settings.area,
                                    )
                                )
                                features = list(self.features(result))
                                for feature in features:
                                    session.merge(feature)
                                    upserted += 1
                                if features and self.settings.regional_sources:
                                    session.execute(
                                        delete(MapFeature).where(
                                            MapFeature.source == SNAPSHOT_SOURCE,
                                            MapFeature.location == self.settings.area,
                                        )
                                    )
                        if source == "osm" and self.settings.regional_sources:
                            session.flush()
                            upserted += load_map_snapshot(session, self.settings)
                        session.add(state)
                        session.execute(
                            delete(CacheEntry).where(
                                CacheEntry.retrieved_at
                                < datetime.now(UTC) - timedelta(seconds=self.settings.stale_seconds)
                            )
                        )
                        session.commit()
            with self.db.session() as session:
                sources = self.statuses(session)
                outcome = IngestionOut(
                    job_id=identifier,
                    trigger=trigger,
                    started_at=started,
                    finished_at=datetime.now(UTC),
                    status="degraded"
                    if any(source.status == "degraded" for source in sources)
                    else "ok",
                    signals_added=added,
                    features_upserted=upserted,
                    sources=sources,
                )
                session.execute(
                    update(IngestionJob)
                    .where(IngestionJob.id == identifier)
                    .values(
                        status=outcome.status,
                        finished_at=outcome.finished_at,
                        result=outcome.model_dump(mode="json"),
                    )
                )
                session.commit()
                return outcome
        except Exception:
            if created:
                with self.db.session() as session:
                    session.execute(
                        update(IngestionJob)
                        .where(IngestionJob.id == identifier)
                        .values(
                            status="failed",
                            finished_at=datetime.now(UTC),
                            result={"error": "Ingestion failed"},
                        )
                    )
                    session.commit()
            raise
        finally:
            self.lock.release()
