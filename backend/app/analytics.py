import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from shapely.geometry import Point, mapping, shape
from sklearn.cluster import DBSCAN
from sklearn.ensemble import IsolationForest
from sqlalchemy import or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from .db import AnomalyRecord, MapFeature, Signal, SimulationRun, published_signal
from .schemas import (
    AnomalyOut,
    Category,
    ClusterOut,
    Exposure,
    FacilityExposure,
    Scenario,
    SimulationIn,
    SimulationOut,
    utc,
)
from .sources import stable_id

ANALYSIS_LIMIT = 1000
MIN_HISTORY = 14
EARTH_RADIUS_KM = 6371.0088
LOCATED = (Signal.lat.is_not(None), Signal.lon.is_not(None))
EVENT = Signal.source != "open-meteo"


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(max(0.0, min(1.0, a))))


def bounded_signals(
    session: Session,
    demo: bool,
    since: datetime,
    until: datetime,
    *filters: ColumnElement[bool],
    limit: int = ANALYSIS_LIMIT,
) -> list[Signal]:
    query = select(Signal).where(
        Signal.demo == demo,
        published_signal(),
        Signal.observed_at >= since,
        Signal.observed_at <= until,
        *filters,
    )
    return list(session.scalars(query.order_by(Signal.observed_at.desc(), Signal.id).limit(limit)))


def radius_bounds(lat: float, lon: float, radius_km: float) -> tuple[ColumnElement[bool], ...]:
    angle = radius_km / EARTH_RADIUS_KM
    degrees = math.degrees(angle) + 1e-9
    lat_filter = Signal.lat.between(lat - degrees, lat + degrees)
    if abs(lat) + degrees >= 90:
        return (lat_filter,)
    width = math.degrees(math.asin(min(1.0, math.sin(angle) / math.cos(math.radians(lat))))) + 1e-9
    west, east = lon - width, lon + width
    if west < -180:
        lon_filter = or_(Signal.lon >= west + 360, Signal.lon <= east)
    elif east > 180:
        lon_filter = or_(Signal.lon >= west, Signal.lon <= east - 360)
    else:
        lon_filter = Signal.lon.between(west, east)
    return lat_filter, lon_filter


def clusters(signals: list[Signal]) -> list[ClusterOut]:
    located = sorted(
        (
            (s, s.lat, s.lon)
            for s in signals
            if s.lat is not None and s.lon is not None and s.source != "open-meteo"
        ),
        key=lambda row: row[0].id,
    )[:ANALYSIS_LIMIT]
    if len(located) < 3:
        return []
    distance = [[0.0] * len(located) for _ in located]
    for i, (a, lat_a, lon_a) in enumerate(located):
        for j in range(i):
            b, lat_b, lon_b = located[j]
            if a.demo != b.demo:
                distance[i][j] = distance[j][i] = 10.0
                continue
            space = haversine(lat_a, lon_a, lat_b, lon_b) / 2.5
            elapsed = abs((a.observed_at - b.observed_at).total_seconds()) / (36 * 3600)
            different = 1.25 if a.category != b.category else 0.0
            distance[i][j] = distance[j][i] = math.hypot(space, elapsed, different)
    labels = DBSCAN(eps=1, min_samples=3, metric="precomputed").fit_predict(distance)
    groups: dict[int, list[tuple[Signal, float, float]]] = defaultdict(list)
    for row, label in zip(located, labels, strict=True):
        if label >= 0:
            groups[int(label)].append(row)
    result = []
    for rows in groups.values():
        first = rows[0][0]
        ids = [row[0].id for row in rows]
        lon = math.degrees(
            math.atan2(
                sum(math.sin(math.radians(row[2])) for row in rows),
                sum(math.cos(math.radians(row[2])) for row in rows),
            )
        )
        result.append(
            ClusterOut(
                id=stable_id("cluster", "|".join(ids)),
                title=f"{first.category.title()} cluster",
                category=Category(first.category),
                location=first.location,
                lat=sum(row[1] for row in rows) / len(rows),
                lon=lon,
                signal_ids=ids,
                size=len(rows),
                demo=first.demo,
            )
        )
    return sorted(result, key=lambda item: (-item.size, item.id))


def anomaly_windows(signals: list[Signal], now: datetime) -> tuple[list[AnomalyOut], int]:
    end = utc(now).replace(minute=0, second=0, microsecond=0)
    target = end - timedelta(days=1)
    windows: dict[tuple[str, str, bool], Counter[int]] = defaultdict(Counter)
    for signal in signals:
        if signal.source == "open-meteo":
            continue
        age = (end - utc(signal.observed_at)).total_seconds()
        if 0 < age <= 31 * 86400:
            index = int(math.ceil(age / 86400)) - 1
            windows[(signal.category, signal.location, signal.demo)][index] += 1
    anomalies: list[AnomalyOut] = []
    eligible = 0
    for (category, location, demo), counts in sorted(windows.items()):
        if not counts[0]:
            continue
        history = [counts[i] for i in range(1, 31) if counts[i] > 0]
        if len(history) < MIN_HISTORY or len(set(history)) < 2:
            continue
        eligible += 1
        model = IsolationForest(n_estimators=64, contamination=0.15, random_state=42, n_jobs=1)
        model.fit([[count] for count in history])
        observed = [[counts[0]]]
        score = float(model.decision_function(observed)[0])
        mean = sum(history) / len(history)
        if counts[0] > mean and (score < 0 or counts[0] > max(history)):
            anomalies.append(
                AnomalyOut(
                    id=stable_id("anomaly", f"{category}:{location}:{demo}:{target.isoformat()}"),
                    category=Category(category),
                    location=location,
                    window_start=target,
                    count=counts[0],
                    historical_windows=len(history),
                    historical_mean=round(mean, 3),
                    score=round(score, 6),
                    demo=demo,
                )
            )
    return sorted(anomalies, key=lambda item: (item.score, item.id)), eligible


def record_anomalies(session: Session, results: list[AnomalyOut], now: datetime) -> None:
    if not results:
        return
    query = insert(AnomalyRecord)
    session.execute(
        query.on_conflict_do_update(
            index_elements=[AnomalyRecord.id],
            set_={
                "computed_at": query.excluded.computed_at,
                "result": query.excluded.result,
            },
        ),
        [
            {
                "id": value.id,
                "window_start": value.window_start,
                "computed_at": now,
                "demo": value.demo,
                "result": value.model_dump(mode="json"),
            }
            for value in results
        ],
    )


def point_feature(
    kind: str, identifier: str, title: str, precision: str, lat: float, lon: float, **extra: Any
) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": mapping(Point(lon, lat)),
        "properties": {
            "kind": kind,
            "id": identifier,
            "title": title,
            "precision": precision,
            **extra,
        },
    }


def distance_to_feature(feature: MapFeature, lat: float, lon: float) -> float:
    geometry = shape(feature.geometry)
    point = (
        geometry.interpolate(geometry.project(Point(lon, lat)))
        if feature.kind == "road"
        else geometry
    )
    return haversine(lat, lon, point.y, point.x)


def map_collection(session: Session, demo: bool, now: datetime) -> dict[str, Any]:
    modes = (False, True) if demo else (False,)
    features: list[dict[str, Any]] = []
    for mode in modes:
        signals = bounded_signals(session, mode, now - timedelta(days=7), now, *LOCATED)
        for s in signals:
            if s.lat is not None and s.lon is not None:
                features.append(
                    point_feature(
                        "signal",
                        s.id,
                        s.title,
                        s.precision,
                        s.lat,
                        s.lon,
                        category=s.category,
                        source=s.source,
                        demo=s.demo,
                    )
                )
        cluster_inputs = bounded_signals(
            session, mode, now - timedelta(hours=48), now, *LOCATED, EVENT
        )
        for c in clusters(cluster_inputs):
            features.append(
                point_feature(
                    "cluster",
                    c.id,
                    c.title,
                    "area",
                    c.lat,
                    c.lon,
                    category=c.category,
                    size=c.size,
                    demo=c.demo,
                )
            )
        rows = session.scalars(
            select(MapFeature).where(MapFeature.demo == mode).order_by(MapFeature.id).limit(1000)
        )
        for f in rows:
            features.append(
                {
                    "type": "Feature",
                    "id": f.id,
                    "geometry": f.geometry,
                    "properties": {
                        "kind": f.kind,
                        "id": f.id,
                        "title": f.title,
                        "precision": f.precision,
                        "source": f.source,
                        "source_url": f.source_url,
                        "demo": f.demo,
                        "retrieved_at": utc(f.retrieved_at).isoformat(),
                    },
                }
            )
    return {"type": "FeatureCollection", "features": features}


def facility_exposure(
    session: Session, payload: SimulationIn, events: list[Signal], demo: bool
) -> Exposure:
    cap, proximity = 1000, 1.0
    counts = {False: 0, True: 0}
    truncated = False
    facilities: list[tuple[float, FacilityExposure]] = []
    for lane in (False, True) if demo else (False,):
        rows = list(
            session.scalars(
                select(MapFeature)
                .where(
                    MapFeature.demo == lane,
                    MapFeature.kind == "facility",
                )
                .order_by(MapFeature.retrieved_at.desc(), MapFeature.id)
                .limit(cap + 1)
            )
        )
        truncated |= len(rows) > cap
        for row in rows[:cap]:
            point = shape(row.geometry)
            if point.geom_type != "Point" or point.is_empty:
                continue
            lat, lon = point.y, point.x
            distance = haversine(payload.lat, payload.lon, lat, lon)
            if distance > payload.radius_km:
                continue
            counts[lane] += 1
            matches = [
                s.id
                for s in events
                if s.lat is not None
                and s.lon is not None
                and not lane
                and haversine(lat, lon, s.lat, s.lon) <= proximity
            ]
            facilities.append(
                (
                    distance,
                    FacilityExposure(
                        id=row.id,
                        title=row.title,
                        lat=lat,
                        lon=lon,
                        distance_km=round(distance, 3),
                        source=row.source,
                        source_url=row.source_url,
                        retrieved_at=utc(row.retrieved_at),
                        demo=lane,
                        nearby_signal_count=len(matches),
                        nearby_signal_ids=matches[:5],
                    ),
                )
            )
    truncated |= len(facilities) > 25
    facilities.sort(key=lambda pair: (pair[1].demo, pair[0], pair[1].id))
    return Exposure(
        status="truncated"
        if truncated
        else "mapped_features_found"
        if counts[False]
        else "no_mapped_facilities",
        mapped_facility_count=counts[False],
        synthetic_facility_count=counts[True],
        nearby_signal_radius_km=proximity,
        facilities=[pair[1] for pair in facilities[:25]],
    )


def simulate(
    session: Session, payload: SimulationIn, now: datetime, *, demo: bool = False
) -> SimulationOut:
    since = now - timedelta(days=1)
    bounds = radius_bounds(payload.lat, payload.lon, payload.radius_km)

    def within_radius(signal: Signal) -> bool:
        return (
            signal.lat is not None
            and signal.lon is not None
            and haversine(payload.lat, payload.lon, signal.lat, signal.lon) <= payload.radius_km
        )

    events = [
        s for s in bounded_signals(session, False, since, now, EVENT, *bounds) if within_radius(s)
    ]
    counts = Counter(s.category for s in events)
    concentration = max(counts.values(), default=0) / len(events) if events else 0.0
    weather_candidates = bounded_signals(
        session, False, since, now, Signal.source == "open-meteo", *bounds
    )
    weather = next((s for s in weather_candidates if within_radius(s)), None)
    rain = float(weather.provenance.get("rainfall_mm", 0)) if weather else 0.0

    def scenario(volume: int, rainfall: float, roads: float, share: float) -> Scenario:
        index = 100 * (
            0.30 * min(volume / 50, 1)
            + 0.25 * min(rainfall / 50, 1)
            + 0.30 * (1 - roads)
            + 0.15 * share
        )
        return Scenario(
            signal_volume=volume,
            rainfall_mm=rainfall,
            road_availability=roads,
            concentration=round(share, 4),
            index=round(index, 2),
        )

    baseline = scenario(len(events), rain, 1, concentration)
    comparison = scenario(
        payload.signal_volume, payload.rainfall_mm, payload.road_availability, payload.concentration
    )
    ids = [s.id for s in events] + ([weather.id] if weather else [])
    result = SimulationOut(
        id=uuid4().hex,
        created_at=now,
        label="Illustrative comparison (not a prediction)",
        baseline=baseline,
        scenario=comparison,
        delta=round(comparison.index - baseline.index, 2),
        radius_km=payload.radius_km,
        lat=payload.lat,
        lon=payload.lon,
        baseline_signal_ids=ids[:100],
        exposure=facility_exposure(session, payload, events, demo),
        limitations=[
            "Facility exposure means straight-line proximity inside the input radius, not affected people, facility disruption, flood extent, travel time, or service availability.",
            "Nearby signal links are limited to the live 24-hour baseline sample within 1 km of a live mapped facility and show proximity only. Synthetic facilities, if shown, are separate and do not affect the index.",
            "Map inventory may be incomplete, stale, or out of scope. No matches do not imply no facilities. Facility proximity does not change either index.",
            "Baseline uses up to 1,000 recent live records, excludes synthetic and unlocated records, and is not ground truth.",
            "Road availability baseline is assumed to be 1.0; mapped roads do not indicate operational availability.",
            "Baseline rainfall is the latest nearby model interval if available, otherwise an assumed zero; not a daily total.",
            "Index weights and saturation points are illustrative, not calibrated or suitable for operational decisions.",
            "Baseline evidence IDs are capped at 100.",
        ],
    )
    session.add(
        SimulationRun(
            id=result.id,
            created_at=now,
            inputs=payload.model_dump(mode="json"),
            result=result.model_dump(mode="json"),
        )
    )
    session.commit()
    return result
