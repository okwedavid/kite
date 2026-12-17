import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

from shapely.geometry import LineString, Point, mapping
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .db import AnomalyRecord, Brief, ClassificationResult, MapFeature, Signal
from .schemas import Category, Precision, Verification

AREA = "Synthetic Riverside (Port Harcourt demo)"
LAT, LON = 4.808, 7.023
FIXTURE = "riverside-ph-v2"

DEMO_CSV = Path(__file__).with_name("synthetic_training.csv")


def demo_phrases() -> dict[Category, list[str]]:
    groups: dict[Category, list[str]] = {}
    with DEMO_CSV.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["synthetic"] != "true":
                raise ValueError("demo sample must be explicitly synthetic")
            groups.setdefault(Category(row["category"]), []).append(row["text"])
    return groups


def seed(session: Session) -> None:
    existing = session.get(Signal, "demo-mobility-0")
    if existing is not None:
        if not existing.demo or existing.provenance.get("fixture") == FIXTURE:
            return
        for table in (Brief, AnomalyRecord, ClassificationResult, MapFeature, Signal):
            session.execute(delete(table).where(table.demo.is_(True)))
    now = datetime.now(UTC)
    counts = [2, 3, 1, 2, 4, 2, 3, 1, 2, 3, 2, 1, 2, 2, 3, 4, 1, 2, 1, 2, 3]
    training = demo_phrases()
    for group_index, (category, phrases) in enumerate(training.items()):
        for index, phrase in enumerate(phrases):
            session.add(
                Signal(
                    id=f"demo-{category}-{index}",
                    title=f"Synthetic: {phrase.capitalize()}",
                    description=f"Fictional fixture, not a real observation: {phrase}.",
                    category=category,
                    location=AREA,
                    lat=LAT + index / 20000,
                    lon=LON + group_index / 500,
                    precision=Precision.POINT,
                    observed_at=now - timedelta(hours=2, minutes=index),
                    retrieved_at=now,
                    source="synthetic",
                    source_url=None,
                    status=Verification.UNVERIFIED,
                    demo=True,
                    provenance={"synthetic": True, "fixture": FIXTURE},
                )
            )
    for day, count in enumerate(counts, start=1):
        for index in range(count):
            session.add(
                Signal(
                    id=f"demo-history-{day}-{index}",
                    title="Synthetic: historical service disruption",
                    description="Fictional history for analytical demonstrations.",
                    category=Category.SERVICES,
                    location=AREA,
                    lat=LAT,
                    lon=LON,
                    precision=Precision.AREA,
                    observed_at=now - timedelta(days=day, minutes=index),
                    retrieved_at=now,
                    source="synthetic",
                    source_url=None,
                    status=Verification.UNVERIFIED,
                    demo=True,
                    provenance={"synthetic": True, "fixture": FIXTURE},
                )
            )
    for identifier, kind, geometry in (
        ("demo-facility", "facility", mapping(Point(LON, LAT))),
        ("demo-road", "road", mapping(LineString([(LON, LAT), (LON + 0.005, LAT + 0.002)]))),
    ):
        session.add(
            MapFeature(
                id=identifier,
                kind=kind,
                title=f"Synthetic {kind}",
                location=AREA,
                precision=Precision.POINT,
                geometry=geometry,
                source="synthetic",
                source_url=None,
                retrieved_at=now,
                demo=True,
            )
        )
    session.commit()
