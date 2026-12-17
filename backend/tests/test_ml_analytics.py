from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import LineString, mapping

from app.analytics import (
    anomaly_windows,
    bounded_signals,
    clusters,
    distance_to_feature,
    haversine,
    radius_bounds,
)
from app.config import Settings
from app.db import ClassificationResult, Database, MapFeature, Signal
from app.fixtures import DEMO_CSV
from app.main import create_app
from app.ml import evaluation, linked_groups, suggest, train

ANCHOR = datetime(2026, 1, 20, 12, tzinfo=UTC)


def signal(
    identifier: str,
    *,
    when: datetime = ANCHOR,
    category: str = "mobility",
    lon: float = 0.0,
    demo: bool = False,
) -> Signal:
    return Signal(
        id=identifier,
        title=identifier,
        description="example signal",
        category=category,
        location="Test",
        lat=0.0,
        lon=lon,
        precision="point",
        observed_at=when,
        retrieved_at=when,
        source="test",
        status="UNVERIFIED",
        demo=demo,
        provenance={},
    )


def test_geospatial_and_composite_clustering() -> None:
    assert haversine(0, 0, 0, 1) == pytest.approx(111.195, abs=0.001)
    assert haversine(0, 179.99, 0, -179.99) == pytest.approx(2.224, abs=0.001)
    road = MapFeature(kind="road", geometry=mapping(LineString([(-1, 0), (1, 0)])))
    assert distance_to_feature(road, 1, 0) == pytest.approx(111.195, abs=0.001)
    rows = [
        signal("a", lon=179.999),
        signal("b", lon=-179.999),
        signal("c", lon=179.998),
        signal("late", lon=179.999, when=ANCHOR + timedelta(hours=37)),
        signal("other", lon=179.999, category="other"),
        signal("demo", lon=179.999, demo=True),
        signal("far", lon=0),
    ]
    groups = clusters(rows)
    assert len(groups) == 1 and groups[0].signal_ids == ["a", "b", "c"]
    assert abs(groups[0].lon) > 179
    assert groups == clusters(list(reversed(rows)))


def test_radius_prefilter_includes_both_sides_of_antimeridian() -> None:
    db = Database("sqlite://")
    db.create()
    with db.session() as session:
        session.add_all(
            [signal("east", lon=179.99), signal("west", lon=-179.99), signal("out", lon=179.94)]
        )
        session.commit()
        for center in (-179.99, 179.99):
            results = bounded_signals(session, False, ANCHOR, ANCHOR, *radius_bounds(0, center, 3))
            assert {s.id for s in results} == {"east", "west"}


def test_anomaly_history_guard_and_surge() -> None:
    target = [signal(f"t-{i}", when=ANCHOR - timedelta(hours=1)) for i in range(20)]
    assert anomaly_windows(target, ANCHOR) == ([], 0)
    quiet = [
        signal(f"flat-{day}", when=ANCHOR - timedelta(days=day, hours=1)) for day in range(1, 21)
    ]
    assert anomaly_windows(target + quiet, ANCHOR) == ([], 0)
    history = [
        signal(f"h-{day}-{i}", when=ANCHOR - timedelta(days=day, hours=1))
        for day in range(1, 21)
        for i in range(1 + day % 4)
    ]
    found, eligible = anomaly_windows(
        target + history + [signal("future", when=ANCHOR + timedelta(minutes=1))], ANCHOR
    )
    assert eligible == 1 and len(found) == 1
    assert found[0].historical_windows == 20 and found[0].count == 20
    assert found[0].historical_mean == 2.5
    assert anomaly_windows(history, ANCHOR)[0] == []


def test_classifier_persists_metrics_and_demo_policy(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'model.db'}"
    db = Database(url)
    db.create()
    first = train(db, tmp_path / "models", demo=True)
    second = train(db, tmp_path / "models", demo=True)
    assert first.dataset_sha256 == second.dataset_sha256
    assert first.confusion_matrix == second.confusion_matrix
    assert first.train_size == 36 and first.test_size == 12
    assert sum(map(sum, first.confusion_matrix)) == 12
    assert set(first.labels) <= set(first.classification_report)
    with Database(url).session() as session:
        assert evaluation(session, False).status == "not_trained"
        assert evaluation(session, True) == second
        prediction = suggest(session, "bus detour route closure", True, threshold=0.10)
        assert prediction.category in first.labels and prediction.status == "suggested"
        probability = prediction.model_probability
        assert probability is not None and 0 < probability < 1
        assert (
            suggest(session, "bus detour route closure", True, threshold=probability).status
            == "suggested"
        )
        abstention = suggest(session, "bus detour route closure", True, threshold=1)
        assert (abstention.category, abstention.status, abstention.reason) == (
            "unknown",
            "abstained",
            "below_threshold",
        )
        assert suggest(session, "zznotawordzz", True).reason == "no_vocabulary"
        assert suggest(session, "bus detour route closure", False).reason == "model_unavailable"
    assert first.ground_truth == "synthetic_labels_only" and first.overlapping_groups == 0
    assert first.coverage is not None and 0 <= first.coverage <= 1
    with TestClient(
        create_app(Settings(database_url=url, demo=True, classification_threshold=1))
    ) as client:
        assert client.get("/api/v1/models/evaluation").json()["demo"] is True
        brief = client.post("/api/v1/investigations", json={"signal_id": "demo-mobility-0"}).json()
        assert brief["trace"][-1]["status"] == "ok"
        entry = next(item for item in brief["evidence"] if item["kind"] == "classification")
        assert entry["details"]["demo"] and entry["citation"]["independence"] == "not_applicable"
        assert (
            entry["details"]["category"]
            == brief["assessment"]["classification"]["category"]
            == "unknown"
        )
        assert entry["details"]["reason"] == "below_threshold"
        assert (
            brief["category"] == "mobility"
            and brief["assessment"]["verification_status"] == "UNVERIFIED"
        )
    with Database(url).session() as session:
        stored = session.get(ClassificationResult, entry["id"])
        assert stored is not None and stored.demo and stored.signal_id == "demo-mobility-0"
        assert stored.result["dataset_sha256"] == second.dataset_sha256


def test_csv_assertions_and_live_model(tmp_path: Path) -> None:
    db = Database("sqlite://")
    db.create()
    csv = tmp_path / "labeled.csv"
    csv.write_text(
        "text,category\nSame content,mobility\nsame content,services\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="conflicting"):
        train(db, tmp_path, csv)
    csv.write_text(
        "text,category\nTravel event,mobility\nService event,services\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="five distinct"):
        train(db, tmp_path, csv)
    rows = ["text,category"] + [
        f"{category} event {i},{category}"
        for category in ("mobility", "services")
        for i in range(10)
    ]
    csv.write_text("\n".join(rows), encoding="utf-8")
    trained = train(db, tmp_path, csv)
    assert trained.accuracy == 1.0 and not trained.demo
    assert trained.ground_truth == "user_supplied_labels_not_independently_validated"
    with db.session() as session:
        assert evaluation(session, False) == trained
    with pytest.raises(ValueError, match="synthetic labels"):
        train(db, tmp_path, DEMO_CSV)


def test_grouping_links_mirrors_and_explicit_incident_ids(tmp_path: Path) -> None:
    values = [
        "Road-closure at junction",
        "road closure at junction!",
        "same story reported elsewhere",
        "unrelated",
    ]
    groups = linked_groups(values, ["", "incident-1", "incident-1", ""])
    assert groups[:3] == [groups[0]] * 3 and groups[3] != groups[0]
    db = Database("sqlite://")
    db.create()
    path = tmp_path / "grouped.csv"
    rows = ["text,category,group_id"]
    for category in ("mobility", "services"):
        for index in range(8):
            for text in (
                f"{category} notice {index}",
                f"{category}-notice {index}!",
                f"{category} bulletin copy {index}",
            ):
                rows.append(f"{text},{category},{category}-{index}")
    path.write_text("\n".join(rows), encoding="utf-8")
    report = train(db, tmp_path, path)
    assert report.overlapping_groups == 0
    assert report.train_groups is not None and report.test_groups is not None
    assert report.train_groups + report.test_groups == 16
    assert report.test_size == 3 * report.test_groups
