import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from shapely.geometry import Polygon
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .config import Settings
from .db import MapFeature
from .schemas import Precision, utc

SNAPSHOT_SOURCE = "osm-snapshot"
SNAPSHOT_TITLE = "Port Harcourt map snapshot (© OpenStreetMap contributors)"
SNAPSHOT_URL = "https://www.openstreetmap.org/copyright"
SNAPSHOT_RETRIEVED_AT = datetime(2026, 12, 17, 13, 48, 48, tzinfo=UTC)
SNAPSHOT_PATH = Path(__file__).with_name("port_harcourt_osm_snapshot.json")
MAX_BYTES = 32_768
PORT_HARCOURT = ("Port Harcourt", 4.81, 7.02, 6000)

logger = logging.getLogger(__name__)

type Coordinate = tuple[
    Annotated[float, Field(ge=6.99, le=7.05, strict=True)],
    Annotated[float, Field(ge=4.78, le=4.84, strict=True)],
]
type Way = tuple[
    Annotated[int, Field(gt=0, le=2**63 - 1, strict=True)],
    Annotated[int, Field(gt=0, strict=True)],
    AwareDatetime,
    Literal["primary", "secondary", "tertiary", "hospital", "clinic", "fire_station", "shelter"],
    Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)],
    Annotated[list[Coordinate], Field(min_length=2, max_length=100)],
]


class Snapshot(BaseModel):
    schema_version: Literal[1]
    source: Literal["osm-snapshot"]
    license: Literal["ODbL-1.0"]
    retrieved_at: AwareDatetime
    ways: Annotated[list[Way], Field(min_length=1, max_length=100)]


def _rows(area: str) -> list[dict[str, object]]:
    with SNAPSHOT_PATH.open("rb") as file:
        payload = file.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("snapshot exceeds byte limit")
    snapshot = Snapshot.model_validate_json(payload)
    if snapshot.retrieved_at != SNAPSHOT_RETRIEVED_AT:
        raise ValueError("snapshot date does not match the bundled release")
    ids: set[int] = set()
    rows: list[dict[str, object]] = []
    for way_id, _, edited_at, tag, name, coordinates in snapshot.ways:
        if way_id in ids or edited_at > snapshot.retrieved_at or len(set(coordinates)) < 2:
            raise ValueError("duplicate or invalid snapshot way")
        ids.add(way_id)
        road = tag in {"primary", "secondary", "tertiary"}
        if road:
            geometry = {"type": "LineString", "coordinates": [list(point) for point in coordinates]}
        else:
            if len(coordinates) < 4 or coordinates[0] != coordinates[-1]:
                raise ValueError("snapshot facility must be a closed way")
            area_shape = Polygon(coordinates)
            if not area_shape.is_valid or not area_shape.area:
                raise ValueError("invalid snapshot facility polygon")
            point = area_shape.representative_point()
            geometry = {"type": "Point", "coordinates": [point.x, point.y]}
        rows.append(
            {
                "id": f"{SNAPSHOT_SOURCE}-way-{way_id}",
                "kind": "road" if road else "facility",
                "title": name,
                "precision": Precision.POINT if road else Precision.AREA,
                "location": area,
                "geometry": geometry,
                "source": SNAPSHOT_SOURCE,
                "source_url": f"https://www.openstreetmap.org/way/{way_id}",
                "retrieved_at": snapshot.retrieved_at,
                "demo": False,
            }
        )
    return rows


def load_map_snapshot(session: Session, config: Settings, *, now: datetime | None = None) -> int:
    if (config.area, config.lat, config.lon, config.radius_m) != PORT_HARCOURT:
        return 0
    cutoff = utc(now or datetime.now(UTC)) - timedelta(seconds=config.stale_seconds)
    fresh_live = select(MapFeature.id).where(
        MapFeature.source == "osm",
        MapFeature.location == config.area,
        MapFeature.demo.is_(False),
        MapFeature.retrieved_at >= cutoff,
    )
    if session.scalar(fresh_live.limit(1)) is not None:
        return 0
    try:
        rows = _rows(config.area)
    except (OSError, ValueError):
        logger.warning("Bundled Port Harcourt OSM snapshot missing or invalid")
        return 0
    statement = insert(MapFeature).on_conflict_do_nothing(index_elements=[MapFeature.id])
    return session.connection().execute(statement, rows).rowcount
