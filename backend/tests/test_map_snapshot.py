import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app import map_snapshot
from app.config import Settings
from app.db import Database, MapFeature, Signal
from app.map_snapshot import SNAPSHOT_RETRIEVED_AT, SNAPSHOT_SOURCE, load_map_snapshot
from app.schemas import utc

NOW = SNAPSHOT_RETRIEVED_AT + timedelta(days=2)


@pytest.fixture
def db() -> Database:
    database = Database("sqlite://")
    database.create()
    return database


def test_provenance_is_in_the_distributed_extract() -> None:
    data = json.loads(map_snapshot.SNAPSHOT_PATH.read_bytes())
    assert data["attribution"] == "© OpenStreetMap contributors"
    assert data["attribution_url"] == map_snapshot.SNAPSHOT_URL
    assert data["license"] == "ODbL-1.0"
    assert data["endpoint"] == (
        "https://api.openstreetmap.org/api/0.6/map?bbox=7.008,4.800,7.033,4.823"
    )
    assert data["upstream_sha256"] == (
        "b230724d3fec0bf37631f0371de2b6227ae3f260388a8e1e4bd58fedf672179c"
    )
    assert next(way[:3] for way in data["ways"] if way[0] == 762500641) == [
        762500641,
        1,
        "2020-01-11T16:49:09Z",
    ]


def live_feature(*, location: str = "Port Harcourt", age: int = 0) -> MapFeature:
    return MapFeature(
        id="osm-road",
        title="Live OSM row",
        kind="road",
        precision="point",
        location=location,
        geometry={"type": "LineString", "coordinates": [[7.02, 4.81], [7.03, 4.82]]},
        source="osm",
        source_url="https://www.openstreetmap.org/way/174011476",
        retrieved_at=NOW - timedelta(seconds=age),
        demo=False,
    )


def test_imports_dated_osm_ways_as_map_context_only(db: Database) -> None:
    with db.session() as session:
        assert load_map_snapshot(session, Settings(demo=True), now=NOW) == 8
        session.commit()
    with db.session() as session:
        features = list(session.scalars(select(MapFeature).order_by(MapFeature.id)))
        assert len(features) == 8
        assert sum(feature.kind == "road" for feature in features) == 7
        assert {f.source for f in features} == {SNAPSHOT_SOURCE}
        assert {utc(f.retrieved_at) for f in features} == {SNAPSHOT_RETRIEVED_AT}
        assert {f.location for f in features} == {"Port Harcourt"}
        assert not any(f.demo for f in features)
        assert session.scalar(select(Signal.id)) is None
        road = session.get(MapFeature, "osm-snapshot-way-174011476")
        assert road is not None
        assert road.source_url == "https://www.openstreetmap.org/way/174011476"
        assert road.title == "Elekahia Road"
        assert road.geometry["type"] == "LineString"
        assert road.geometry["coordinates"][0] == [7.016655, 4.809658]
        assert road.geometry["coordinates"][-1] == [7.0241769, 4.8222086]
        hospital = session.get(MapFeature, "osm-snapshot-way-762500641")
        assert hospital is not None
        assert hospital.title == "Our Lady's Health of the Sick Hospital"
        assert hospital.kind == "facility" and hospital.precision == "area"
        assert hospital.geometry["type"] == "Point"
        lon, lat = hospital.geometry["coordinates"]
        assert 7.018 < lon < 7.022 and 4.799 < lat < 4.803


@pytest.mark.parametrize(
    "config",
    [
        Settings(area="Lagos"),
        Settings(lat=4.82),
        Settings(lon=7.03),
        Settings(radius_m=5999),
    ],
)
def test_rejects_different_scope(db: Database, config: Settings) -> None:
    with db.session() as session:
        assert load_map_snapshot(session, config, now=NOW) == 0
        assert session.scalar(select(MapFeature.id)) is None


def test_fresh_live_map_rows_win(db: Database) -> None:
    settings = Settings()
    with db.session() as session:
        session.add(live_feature(age=settings.stale_seconds))
        assert load_map_snapshot(session, settings, now=NOW) == 0
        assert list(session.scalars(select(MapFeature.title))) == ["Live OSM row"]


@pytest.mark.parametrize("feature", ["stale", "other_area"])
def test_inserts_only_and_leaves_transaction_to_caller(db: Database, feature: str) -> None:
    settings = Settings()
    with db.session() as session:
        live = (
            live_feature(age=settings.stale_seconds + 1)
            if feature == "stale"
            else live_feature(location="Another area")
        )
        session.add(live)
        session.commit()
        assert load_map_snapshot(session, settings, now=NOW) == 8
        session.rollback()
        assert list(session.scalars(select(MapFeature.title))) == ["Live OSM row"]
        assert load_map_snapshot(session, settings, now=NOW) == 8
        session.execute(
            update(MapFeature)
            .where(MapFeature.id == "osm-snapshot-way-174011476")
            .values(title="Preserved row")
        )
        assert load_map_snapshot(session, settings, now=NOW) == 0
        assert set(session.scalars(select(MapFeature.title))) >= {"Preserved row", "Live OSM row"}


@pytest.mark.parametrize("payload", [None, b"{", b" " * (map_snapshot.MAX_BYTES + 1)])
def test_unusable_snapshot_fails_closed(
    db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: bytes | None
) -> None:
    path = tmp_path / "snapshot.json"
    if payload is not None:
        path.write_bytes(payload)
    monkeypatch.setattr(map_snapshot, "SNAPSHOT_PATH", path)
    with db.session() as session:
        assert load_map_snapshot(session, Settings(), now=NOW) == 0
        assert session.scalar(select(MapFeature.id)) is None
