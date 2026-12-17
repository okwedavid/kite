from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.config import Settings
from app.db import CacheEntry, Database, IngestionJob, MapFeature, Signal
from app.main import create_app
from app.sources import SOURCES, Ingestor, pair, safe_url

NOW = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)
GD = {
    "articles": [
        {
            "title": "Study covers Port Harcourt transport",
            "url": "https://publisher.invalid/story",
            "seendate": NOW.strftime("%Y%m%dT%H%M%SZ"),
        },
        {
            "title": "Untrusted URL",
            "url": "javascript:alert(1)",
            "seendate": NOW.strftime("%Y%m%dT%H%M%SZ"),
        },
        {
            "title": "Bad observation time",
            "url": "https://publisher.invalid/another",
            "seendate": "bad",
        },
    ]
}
WEATHER = {
    "current": {
        "time": NOW.isoformat(),
        "temperature_2m": 12.3,
        "precipitation": 2.4,
        "interval": 900,
    }
}
OSM = {
    "elements": [
        {"type": "node", "id": 23, "lat": 51.51, "lon": -0.13, "tags": {"amenity": "hospital"}},
        {
            "type": "way",
            "id": 42,
            "tags": {"highway": "primary", "name": "Sample Road"},
            "geometry": [{"lat": 51.51, "lon": -0.13}, {"lat": 51.52, "lon": -0.14}],
        },
        {"type": "node", "id": 5, "lat": 999, "lon": -0.13, "tags": {"amenity": "clinic"}},
    ]
}
PAYLOADS = dict(
    zip(
        ["api.gdeltproject.org", "api.open-meteo.com", "overpass-api.de"],
        [GD, WEATHER, OSM],
        strict=True,
    )
)


@pytest.fixture(autouse=True)
def short_throttle(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, (title, url, _) in SOURCES.items():
        monkeypatch.setitem(SOURCES, key, (title, url, 0.0))


def test_ingestion_retries_caches_provenance_map_and_fallback(tmp_path: Path) -> None:
    calls: list[str] = []
    degraded = False

    def handle(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host)
        if host == "api.gdeltproject.org":
            assert request.url.params["maxrecords"] == "50"
            assert request.url.params["query"] == '"Port Harcourt"'
            if calls.count(host) == 1:
                return httpx.Response(503)
        if host == "api.open-meteo.com":
            assert (
                request.url.params["latitude"] == "4.81"
                and request.url.params["longitude"] == "7.02"
            )
        if host == "overpass-api.de":
            assert "around:6000,4.81,7.02" in request.url.params["data"]
        if degraded:
            return httpx.Response(429, headers={"Retry-After": "60"})
        return httpx.Response(200, json=PAYLOADS[host])

    url = f"sqlite:///{tmp_path / 'sources.db'}"
    config = Settings(database_url=url, admin_token="token")
    transport = httpx.MockTransport(handle)
    headers = {"X-Admin-Token": "token"}
    with TestClient(create_app(config, transport=transport)) as client:
        assert client.post("/api/v1/ingestion").status_code == 401
        ingested = client.post("/api/v1/ingestion", headers=headers).json()
        assert (ingested["status"], ingested["signals_added"], ingested["features_upserted"]) == (
            "ok",
            2,
            2,
        )
        assert len(calls) == 4
        signals = client.get("/api/v1/signals").json()["items"]
        news = next(s for s in signals if s["source"] == "gdelt")
        assert (
            news["lat"] is None and news["precision"] == "area" and news["status"] == "UNVERIFIED"
        )
        assert (
            news["source_url"] == "https://publisher.invalid/story"
            and news["provenance"]["location_basis"] == "query only"
        )
        weather = next(s for s in signals if s["source"] == "open-meteo")
        assert weather["provenance"]["rainfall_mm"] == 2.4
        assert client.get("/api/v1/ready").json()["sources_status"] == "ok"
        features = client.get("/api/v1/map").json()["features"]
        assert {f["properties"]["kind"] for f in features} == {"signal", "facility", "road"}
        assert (
            next(f for f in features if f["properties"]["kind"] == "road")["geometry"]["type"]
            == "LineString"
        )
    with TestClient(create_app(config, transport=transport)) as client:
        cached = client.post("/api/v1/ingestion", headers=headers).json()
        assert cached["signals_added"] == cached["features_upserted"] == 0
        assert all(source["cached"] for source in cached["sources"][:3])
        assert len(calls) == 4
    degraded = True
    with TestClient(
        create_app(config.model_copy(update={"cache_seconds": 0}), transport=transport)
    ) as client:
        fallback = client.post("/api/v1/ingestion", headers=headers).json()
        assert fallback["status"] == "degraded" and len(calls) == 7
        assert all(
            source["cached"] and source["error"] == "upstream HTTP 429"
            for source in fallback["sources"][:3]
        )
        assert client.get("/api/v1/signals").json()["total"] == 2
    db = Database(url)
    with db.session() as session:
        session.execute(update(CacheEntry).values(retrieved_at=NOW - timedelta(days=3)))
        session.commit()
    with TestClient(create_app(config, transport=transport)) as client:
        failed = client.post("/api/v1/ingestion", headers=headers).json()
        assert all(
            not source["cached"] and source["status"] == "degraded"
            for source in failed["sources"][:3]
        )
        assert client.get("/api/v1/ready").json()["sources_status"] == "degraded"
    with db.session() as session:
        assert len(list(session.scalars(select(MapFeature)))) == 2
        assert not list(session.scalars(select(CacheEntry)))
        job = session.get(IngestionJob, ingested["job_id"])
        assert job is not None and job.result == ingested and job.finished_at is not None
        assert job.trigger == "manual" and job.area == "Port Harcourt"
        jobs = list(session.scalars(select(IngestionJob).order_by(IngestionJob.started_at)))
        assert [row.status for row in jobs] == ["ok", "ok", "degraded", "degraded"]
    changed = config.model_copy(update={"area": "Enugu", "lat": 6.46, "lon": 7.55})
    with TestClient(create_app(changed)) as client:
        assert all(
            s["status"] == "not_run" for s in client.get("/api/v1/sources").json()["items"][:3]
        )


def test_ingestion_job_failed_and_interrupted_are_persisted(tmp_path: Path) -> None:
    config = Settings(database_url=f"sqlite:///{tmp_path / 'jobs.db'}")
    db = Database(config.database_url)
    db.create()
    with db.session() as session:
        session.add(
            IngestionJob(
                id="interrupted-job",
                trigger="scheduled",
                status="running",
                started_at=NOW,
                area=config.area,
            )
        )
        session.commit()

    def broken(_: httpx.Request) -> httpx.Response:
        raise RuntimeError("unexpected processing failure")

    driver = Ingestor(db, config, httpx.MockTransport(broken))
    with pytest.raises(RuntimeError):
        driver.run("scheduled")
    with Database(config.database_url).session() as session:
        jobs = list(session.scalars(select(IngestionJob).order_by(IngestionJob.started_at)))
        assert [job.status for job in jobs] == ["interrupted", "failed"]
        assert all(job.finished_at is not None and job.trigger == "scheduled" for job in jobs)
        assert jobs[1].result == {"error": "Ingestion failed"}


def test_bad_payloads_degrade_without_writes() -> None:
    bodies: dict[str, Any] = {
        "api.gdeltproject.org": [],
        "api.open-meteo.com": {"current": {"time": "bad"}},
        "overpass-api.de": {"elements": [], "remark": "timed out"},
    }
    db = Database("sqlite://")
    db.create()
    driver = Ingestor(
        db,
        Settings(),
        httpx.MockTransport(lambda req: httpx.Response(200, json=bodies[req.url.host])),
    )
    outcome = driver.run()
    assert outcome is not None and outcome.status == "degraded"
    with db.session() as session:
        assert not list(session.scalars(select(CacheEntry)))
        assert not list(session.scalars(select(Signal)))


def test_unusable_rows_preserve_success_cache_and_snapshot_but_valid_empty_replaces_osm() -> None:
    db = Database("sqlite://")
    db.create()
    bodies = PAYLOADS.copy()
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        return httpx.Response(200, json=bodies[request.url.host])

    settings = Settings(cache_seconds=0)
    transport = httpx.MockTransport(handle)
    driver = Ingestor(db, settings, transport)
    initial = driver.run()
    assert initial is not None and initial.status == "ok"
    previous = {s.id: s.last_success_at for s in initial.sources}
    bodies["api.gdeltproject.org"] = {"articles": GD["articles"][1:]}
    bodies["overpass-api.de"] = {"elements": OSM["elements"][2:]}
    cached = Ingestor(db, Settings(), transport).run()
    assert cached is not None and cached.status == "ok" and len(calls) == 3
    assert all(s.cached for s in cached.sources[:3])
    fallback = driver.run()
    assert fallback is not None and fallback.status == "degraded"
    assert calls.count("api.gdeltproject.org") == calls.count("overpass-api.de") == 3
    assert fallback.signals_added == fallback.features_upserted == 0
    for source in (s for s in fallback.sources if s.id in {"osm", "gdelt"}):
        assert (
            source.status == "degraded"
            and source.cached
            and source.last_success_at == previous[source.id]
        )
        assert source.error is not None and "none were usable" in source.error
    with db.session() as session:
        assert len(list(session.scalars(select(MapFeature)))) == 2
        for source_id, original in (("gdelt", GD), ("osm", OSM)):
            row = session.get(CacheEntry, driver.cache_key(source_id))
            assert row is not None and row.body == original
    bodies["api.gdeltproject.org"] = {"articles": []}
    bodies["overpass-api.de"] = {"elements": []}
    empty = driver.run()
    assert empty is not None and empty.status == "ok" and empty.features_upserted == 0
    for source in (s for s in empty.sources if s.id in {"osm", "gdelt"}):
        before = previous[source.id]
        assert source.status == "ok" and not source.cached and source.error is None
        assert (
            before is not None
            and source.last_success_at is not None
            and source.last_success_at > before
        )
    with db.session() as session:
        assert not list(session.scalars(select(MapFeature)))
        assert len(list(session.scalars(select(Signal)))) == 2
        for source_id, key in (("gdelt", "articles"), ("osm", "elements")):
            row = session.get(CacheEntry, driver.cache_key(source_id))
            assert row is not None and row.body == {key: []}


def test_nonempty_unusable_payloads_are_not_fresh_cache_hits_or_first_success() -> None:
    db = Database("sqlite://")
    db.create()
    bodies = {
        "api.gdeltproject.org": {"articles": [None]},
        "overpass-api.de": {"elements": [{"type": "relation", "id": 1}]},
        "api.open-meteo.com": WEATHER,
    }
    driver = Ingestor(
        db,
        Settings(),
        httpx.MockTransport(lambda req: httpx.Response(200, json=bodies[req.url.host])),
    )
    with db.session() as session:
        session.add(
            CacheEntry(
                key=driver.cache_key("gdelt"),
                retrieved_at=datetime.now(UTC),
                body=bodies["api.gdeltproject.org"],
            )
        )
        session.commit()
    outcome = driver.run()
    assert outcome is not None and outcome.status == "degraded"
    assert outcome.signals_added == 1 and outcome.features_upserted == 0
    for source in (s for s in outcome.sources if s.id in {"gdelt", "osm"}):
        assert source.status == "degraded" and not source.cached and source.last_success_at is None
    with db.session() as session:
        assert session.get(CacheEntry, driver.cache_key("osm")) is None
        assert not list(session.scalars(select(MapFeature)))


def test_scheduler_runs_and_manual_request_cannot_overlap(tmp_path: Path) -> None:
    entered, release = Event(), Event()

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.gdeltproject.org":
            entered.set()
            assert release.wait(5)
        return httpx.Response(200, json=PAYLOADS[req.url.host])

    config = Settings(
        database_url=f"sqlite:///{tmp_path / 'scheduler.db'}",
        admin_token="test",
        ingestion_interval=60,
    )
    with TestClient(create_app(config, transport=httpx.MockTransport(handle))) as client:
        try:
            assert entered.wait(5)
            with ThreadPoolExecutor() as pool:
                conflict = pool.submit(
                    client.post, "/api/v1/ingestion", headers={"X-Admin-Token": "test"}
                ).result(timeout=4)
            assert conflict.status_code == 409
        finally:
            release.set()
    with TestClient(create_app(config.model_copy(update={"ingestion_interval": 0}))) as client:
        assert client.get("/api/v1/ready").json()["sources_status"] == "ok"


def test_throttles_consecutive_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    name, url, _ = SOURCES["gdelt"]
    monkeypatch.setitem(SOURCES, "gdelt", (name, url, 0.15))
    db = Database("sqlite://")
    db.create()
    driver = Ingestor(db, Settings(cache_seconds=0))
    starts: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        starts.append(perf_counter())
        return httpx.Response(200, json=GD)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for _ in range(2):
            assert driver.fetch(client, "gdelt")[1].body == GD
    assert starts[1] - starts[0] >= 0.14


def test_url_and_coordinates_are_checked() -> None:
    for value in (
        "file:///data",
        "https://user:password@example.invalid",
        "https://[",
        "https://has space.invalid",
    ):
        assert safe_url(value) is None
    assert pair(float("nan"), 0) is None
    assert pair(True, 0) is None
    assert pair(51, -10) == (-10.0, 51.0)
