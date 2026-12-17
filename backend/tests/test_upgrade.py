import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from typing import Any

from fastapi.testclient import TestClient
from shapely.geometry import Point, mapping
from sqlalchemy import func, insert, select
from starlette.types import Message, Scope

from app import agent
from app.analytics import ANALYSIS_LIMIT
from app.body_limit import BodyLimit
from app.config import Settings
from app.db import AnomalyRecord, BriefReference, Database, MapFeature, Signal, SimulationRun
from app.fixtures import AREA, FIXTURE
from app.main import create_app
from app.ml import suggest
from app.schemas import ClassificationDecision

PREFIX = "/api/v1"
ADMIN = {"Authorization": "Bearer internal-test-token"}


def settings(tmp_path: Path, *, demo: bool = False) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'upgrade.db'}",
        demo=demo,
        admin_token="internal-test-token",
    )


def verified(client: TestClient, description: str, observed_at: datetime) -> dict[str, Any]:
    report = client.post(
        f"{PREFIX}/reports",
        json={
            "description": description,
            "category": "mobility",
            "location": "Port Harcourt",
            "observed_at": observed_at.isoformat(),
            "lat": 4.81,
            "lon": 7.02,
        },
    ).json()
    reply = client.patch(
        f"{PREFIX}/reports/{report['id']}", json={"status": "VERIFIED"}, headers=ADMIN
    )
    assert reply.status_code == 200
    return dict(reply.json())


def test_port_harcourt_demo_and_anomaly_persistence(tmp_path: Path) -> None:
    config = settings(tmp_path, demo=True)
    assert (config.area, config.lat, config.lon, config.radius_m) == (
        "Port Harcourt",
        4.81,
        7.02,
        6000,
    )
    db = Database(config.database_url)
    with TestClient(create_app(config)) as client:
        signal = client.get(f"{PREFIX}/signals/demo-mobility-0").json()
        assert (signal["demo"], signal["location"], signal["provenance"]["fixture"]) == (
            True,
            AREA,
            FIXTURE,
        )
        assert abs(signal["lat"] - config.lat) < 0.02 and abs(signal["lon"] - config.lon) < 0.02
        old_brief = client.post(f"{PREFIX}/investigations", json={"signal_id": signal["id"]}).json()
        anomalies = client.get(f"{PREFIX}/anomalies").json()["items"]
        assert anomalies
        client.get(f"{PREFIX}/anomalies")
    with db.session() as session:
        for anomaly in anomalies:
            row = session.get(AnomalyRecord, anomaly["id"])
            assert row is not None and row.demo and row.result == anomaly
        assert session.scalar(select(func.count()).select_from(AnomalyRecord)) == len(anomalies)
        previous = session.get(Signal, "demo-mobility-0")
        assert previous is not None
        previous.lat, previous.lon = 51.505, -0.10
        previous.provenance = {"synthetic": True, "fixture": "riverside-v1"}
        session.commit()
    with TestClient(create_app(config)) as client:
        upgraded = client.get(f"{PREFIX}/signals/demo-mobility-0").json()
        assert upgraded["provenance"]["fixture"] == FIXTURE and upgraded["lat"] == signal["lat"]
        assert client.get(f"{PREFIX}/briefs/{old_brief['id']}").status_code == 404


def test_evidence_status_and_terminal_rejection_clears_references(tmp_path: Path) -> None:
    config = settings(tmp_path)
    with TestClient(create_app(config)) as client:
        now = datetime.now(UTC)
        related = verified(
            client, "Roadside observation from an earlier report.", now - timedelta(hours=1)
        )
        origin = verified(client, "A new traffic observation at the junction.", now)
        signal_id = f"report-{origin['id']}"
        related_id = f"report-{related['id']}"
        brief = client.post(f"{PREFIX}/investigations", json={"signal_id": signal_id}).json()
        assert [item["tool"] for item in brief["trace"]] == [spec.legacy for spec in agent.REGISTRY]
        assert [item["canonical_tool"] for item in brief["trace"]] == [
            "get_signal_details",
            "search_local_signals",
            "get_weather_context",
            "get_nearby_critical_facilities",
            "find_related_incidents",
            "get_anomaly_analysis",
            "create_intelligence_brief",
        ]
        assert brief["trace"][-1]["detail"] == "Brief assembled"
        assert all(
            len(step["evidence_ids"]) <= spec.max_items
            for step, spec in zip(brief["trace"], agent.REGISTRY, strict=True)
        )
        assessment = brief["assessment"]
        assert (
            assessment["verification_status"] == "VERIFIED"
            and assessment["independent_source_count"] == 0
        )
        assert (
            assessment["confidence"] == "not_assessed"
            and assessment["stop_reason"] == "registry_complete"
        )
        assert assessment["tool_call_budget"] == 7 and assessment["evidence_limit"] == 11
        evidence_ids = {e["id"] for e in brief["evidence"]}
        assert {related_id, signal_id} <= evidence_ids
        assert all(set(item["evidence_ids"]) <= evidence_ids for item in assessment["findings"])
        assert all(
            e["citation"]["independence"] == "not_established" and e["status"] == "reviewed"
            for e in brief["evidence"]
        )
        assert any(t["status"] == "skipped" and t["tool"] == "anomalies" for t in brief["trace"])
        with Database(config.database_url).session() as session:
            assert (
                set(
                    session.scalars(
                        select(BriefReference.signal_id).where(
                            BriefReference.brief_id == brief["id"]
                        )
                    )
                )
                == evidence_ids
            )
        assert client.get(f"{PREFIX}/briefs/{brief['id']}").json() == brief
        path = f"{PREFIX}/reports/{related['id']}"
        assert client.patch(path, headers=ADMIN, json={"status": "REJECTED"}).status_code == 200
        assert client.patch(path, headers=ADMIN, json={"status": "VERIFIED"}).status_code == 409
        assert client.patch(path, headers=ADMIN, json={"status": "UNVERIFIED"}).status_code == 409
        assert client.get(f"{PREFIX}/briefs/{brief['id']}").status_code == 404
        assert client.get(f"{PREFIX}/signals/{related_id}").status_code == 404
        assert (
            client.post(f"{PREFIX}/investigations", json={"signal_id": related_id}).status_code
            == 404
        )
        regenerated = client.post(f"{PREFIX}/investigations", json={"signal_id": signal_id}).json()
        assert all(e["id"] != related_id for e in regenerated["evidence"])
    with Database(config.database_url).session() as session:
        assert not list(
            session.scalars(select(BriefReference).where(BriefReference.signal_id == related_id))
        )


def test_review_wins_race_against_investigation(tmp_path: Path, monkeypatch: Any) -> None:
    entered, release = Event(), Event()

    def stall(*args: Any) -> ClassificationDecision:
        entered.set()
        assert release.wait(10)
        return suggest(*args)

    monkeypatch.setattr(agent, "suggest", stall)
    with TestClient(create_app(settings(tmp_path))) as client, ThreadPoolExecutor() as pool:
        report = verified(
            client, "A publication about a temporary traffic interruption.", datetime.now(UTC)
        )
        pending = pool.submit(
            client.post, f"{PREFIX}/investigations", json={"signal_id": f"report-{report['id']}"}
        )
        try:
            assert entered.wait(10)
            assert (
                client.patch(
                    f"{PREFIX}/reports/{report['id']}", json={"status": "REJECTED"}, headers=ADMIN
                ).status_code
                == 200
            )
        finally:
            release.set()
        assert pending.result(timeout=10).status_code == 409
        assert client.get(f"{PREFIX}/briefs").json()["total"] == 0


def test_registry_assembles_partial_brief_under_deadline(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(agent, "SOFT_DEADLINE_SECONDS", 0)
    with TestClient(create_app(settings(tmp_path, demo=True))) as client:
        result = client.post(f"{PREFIX}/investigations", json={"signal_id": "demo-mobility-0"})
        assert result.status_code == 200
        body = result.json()
        assert body["status"] == "PARTIAL"
        assert [step["status"] for step in body["trace"]] == ["ok", *(["skipped"] * 5), "ok"]
        assert body["assessment"]["stop_reason"] == "deadline"
        assert body["assessment"]["tools_attempted"] == 2
        assert body["assessment"]["classification"]["category"] == "unknown"
        assert body["assessment"]["classification"]["reason"] == "deadline"
        assert body["assessment"]["findings"][0]["evidence_ids"] == ["demo-mobility-0"]


def test_simulation_persists_input_and_facility_relationships(tmp_path: Path) -> None:
    config = settings(tmp_path, demo=True)
    db = Database(config.database_url)
    payload = {
        "signal_volume": 9,
        "rainfall_mm": 12,
        "road_availability": 0.4,
        "concentration": 0.5,
        "radius_km": 2,
        "lat": 4.81,
        "lon": 7.02,
    }
    with TestClient(create_app(config)) as client:
        now = datetime.now(UTC)
        item = verified(client, "Lane closure recorded near a map marker.", now)
        with db.session() as session:
            for identifier, lat, lon in (("close-map", 4.811, 7.021), ("far-map", 5, 7)):
                session.add(
                    MapFeature(
                        id=identifier,
                        title="Mapped facility test",
                        kind="facility",
                        precision="point",
                        location="Port Harcourt",
                        geometry=mapping(Point(lon, lat)),
                        source="osm",
                        retrieved_at=now,
                        demo=False,
                    )
                )
            session.commit()
        result = client.post(f"{PREFIX}/simulations", json=payload).json()
        exposure = result["exposure"]
        assert exposure["status"] == "mapped_features_found"
        assert exposure["mapped_facility_count"] == exposure["synthetic_facility_count"] == 1
        live, demo = exposure["facilities"]
        assert live["id"] == "close-map" and live["relationship"] == "inside_input_radius"
        assert live["nearby_signal_count"] == 1 and live["nearby_signal_ids"] == [
            f"report-{item['id']}"
        ]
        assert demo["demo"] and not demo["nearby_signal_ids"]
    with Database(config.database_url).session() as session:
        stored = session.get(SimulationRun, result["id"])
        assert stored is not None and stored.inputs == payload and stored.result == result
    with TestClient(create_app(config.model_copy(update={"demo": False}))) as client:
        followup = client.post(f"{PREFIX}/simulations", json=payload).json()
        assert followup["exposure"]["synthetic_facility_count"] == 0
        assert (
            followup["scenario"] == result["scenario"]
            and followup["baseline"] == result["baseline"]
        )


def test_eligible_analysis_caps_and_per_lane_headers(tmp_path: Path) -> None:
    config = settings(tmp_path, demo=True)
    db = Database(config.database_url)
    live_header, demo_header, aggregate = (
        "X-KITE-Analysis-Status-Live",
        "X-KITE-Analysis-Status-Demo",
        "X-KITE-Analysis-Status",
    )
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    seed = {
        "title": "Test sample",
        "description": "Test sample",
        "category": "mobility",
        "location": "Port Harcourt",
        "observed_at": end - timedelta(hours=1),
        "retrieved_at": end,
        "status": "UNVERIFIED",
        "demo": False,
        "provenance": {},
    }

    def add(count: int, *, prefix: str, source: str, when: datetime, located: bool) -> None:
        with db.session() as session:
            session.execute(
                insert(Signal),
                [
                    seed
                    | {
                        "id": f"{prefix}-{index}",
                        "source": source,
                        "observed_at": when,
                        "lat": 4.81 if located else None,
                        "lon": 7.02 if located else None,
                        "precision": "point" if located else "unknown",
                    }
                    for index in range(count)
                ],
            )
            session.commit()

    with TestClient(create_app(config)) as client:
        add(3, prefix="event", source="example", when=end - timedelta(hours=2), located=True)
        add(
            ANALYSIS_LIMIT,
            prefix="weather",
            source="open-meteo",
            when=end - timedelta(minutes=5),
            located=True,
        )
        add(
            ANALYSIS_LIMIT - 3,
            prefix="unlocated",
            source="gdelt",
            when=end - timedelta(minutes=1),
            located=False,
        )
        response = client.get(f"{PREFIX}/anomalies", headers={"Origin": "http://localhost:5173"})
        assert tuple(response.headers[key] for key in (live_header, demo_header, aggregate)) == (
            "insufficient_data",
            "ok",
            "ok",
        )
        assert live_header in response.headers["access-control-expose-headers"]
        clusters = client.get(f"{PREFIX}/clusters").json()["items"]
        live = next(item for item in clusters if not item["demo"])
        assert live["signal_ids"] == ["event-0", "event-1", "event-2"]
        assert any(f["id"] == live["id"] for f in client.get(f"{PREFIX}/map").json()["features"])
        brief = client.post(f"{PREFIX}/investigations", json={"signal_id": "event-0"}).json()
        step = next(t for t in brief["trace"] if t["canonical_tool"] == "find_related_incidents")
        assert step["status"] == "ok" and step["evidence_ids"] == [live["id"]]
        add(1, prefix="overflow", source="gdelt", when=end - timedelta(minutes=1), located=False)
        response = client.get(f"{PREFIX}/anomalies")
        assert tuple(response.headers[key] for key in (live_header, demo_header, aggregate)) == (
            "truncated",
            "ok",
            "truncated",
        )
        assert response.json()["items"] and all(a["demo"] for a in response.json()["items"])
    with TestClient(create_app(config.model_copy(update={"demo": False}))) as client:
        assert client.get(f"{PREFIX}/anomalies").headers[demo_header] == "disabled"


def test_http_oversize_gets_413_before_parsing_with_cors(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path))) as client:
        response = client.post(
            f"{PREFIX}/reports", content=b"x" * 32769, headers={"Origin": "http://localhost:5173"}
        )
        assert response.status_code == 413 and response.json() == {
            "detail": "Request body too large"
        }
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert client.get(f"{PREFIX}/reports").json()["total"] == 0


def test_streamed_byte_limit_and_body_timeout() -> None:
    async def run() -> None:
        scope: Scope = {"type": "http", "headers": [], "http_version": "1.1"}
        delivered: list[Message] = []
        output: list[Message] = []

        async def downstream(scope: Scope, receive: Any, send: Any) -> None:
            delivered.append(await receive())

        async def save(message: Message) -> None:
            output.append(message)

        async def feed(chunks: list[Message]) -> None:
            queue = iter(chunks)

            async def receive() -> Message:
                return next(queue)

            await BodyLimit(downstream, limit=7)(scope, receive, save)

        full = {"type": "http.request", "body": b"abcd", "more_body": True}
        await feed([full, {"type": "http.request", "body": b"efg", "more_body": False}])
        assert delivered[0]["body"] == b"abcdefg"
        await feed([full, {"type": "http.request", "body": b"efgh", "more_body": False}])
        assert len(delivered) == 1 and output[0]["status"] == 413
        output.clear()

        async def blocked() -> Message:
            await asyncio.sleep(10)
            return {}

        await BodyLimit(downstream, limit=7, timeout=0.01)(scope, blocked, save)
        assert len(delivered) == 1 and output[0]["status"] == 408

    asyncio.run(run())
