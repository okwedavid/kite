from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PREFIX = "/api/v1"
ADMIN = {"Authorization": "Bearer integration-token"}


def report(**changes: Any) -> dict[str, Any]:
    return {
        "description": "The bus stop is temporarily closed for maintenance.",
        "category": "mobility",
        "location": "Example Town",
        "observed_at": datetime.now(UTC).isoformat(),
        "lat": 51.5,
        "lon": -0.1,
        "supporting_info": "Notice on site",
        **changes,
    }


def test_live_empty_contract() -> None:
    with TestClient(
        create_app(Settings(database_url="sqlite://")), base_url=f"http://testserver{PREFIX}"
    ) as client:
        assert client.get("health").json() == {"status": "ok", "demo": False}
        assert client.get("ready").json() == {
            "status": "ready",
            "demo": False,
            "sources_status": "degraded",
        }
        for endpoint in ("signals", "reports", "clusters", "anomalies", "briefs"):
            data = client.get(endpoint, params={"limit": 2, "offset": 1})
            assert data.status_code == 200
            assert data.json() == {"items": [], "total": 0, "limit": 2, "offset": 1}
        assert client.get("anomalies").headers["X-KITE-Analysis-Status"] == "insufficient_data"
        assert client.get("models/evaluation").json()["status"] == "not_trained"
        assert client.get("map").json() == {"type": "FeatureCollection", "features": []}
        assert client.get("signals/missing").status_code == 404
        assert client.get("briefs/missing").status_code == 404
        assert client.post("investigations", json={"signal_id": "missing"}).status_code == 404
        assert client.post("ingestion", headers=ADMIN).status_code == 503
        routes = client.get("http://testserver/openapi.json").json()["paths"]
        assert len(routes) == 16
        assert "post" in routes[f"{PREFIX}/reports"]
        assert "patch" in routes[f"{PREFIX}/reports/{{id}}"]


def test_demo_pagination_filters_analytics_map_and_agent(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'kite.db'}"
    with TestClient(create_app(Settings(database_url=url, demo=True))) as client:
        assert client.get(f"{PREFIX}/sources").json()["items"][-1]["demo"] is True
        params = {"q": "BUS", "category": "mobility", "location": "RiVeRsIDE", "limit": 1}
        results = client.get(f"{PREFIX}/signals", params=params).json()
        assert results["total"] == 1
        signal = results["items"][0]
        assert signal["id"] == "demo-mobility-0" and signal["demo"] is True
        assert signal["observed_at"].endswith("Z") and signal["status"] == "UNVERIFIED"
        assert client.get(f"{PREFIX}/signals/{signal['id']}").json() == signal
        assert (
            client.get(
                f"{PREFIX}/signals",
                params={"since": signal["observed_at"], "until": signal["observed_at"]},
            ).json()["total"]
            >= 1
        )
        assert client.get(f"{PREFIX}/signals", params={"q": "%"}).json()["total"] == 0
        assert client.get(f"{PREFIX}/signals", params={"limit": 101}).status_code == 422
        assert (
            client.get(
                f"{PREFIX}/signals", params={"since": "2026-01-02", "until": "2026-01-01"}
            ).status_code
            == 422
        )
        assert client.get(f"{PREFIX}/signals", params={"category": "unknown"}).status_code == 422
        clusters = client.get(f"{PREFIX}/clusters").json()["items"]
        assert any(signal["id"] in c["signal_ids"] for c in clusters)
        anomalies = client.get(f"{PREFIX}/anomalies")
        assert anomalies.headers["X-KITE-Analysis-Status"] == "ok"
        assert any(
            item["category"] == "services" and item["demo"] for item in anomalies.json()["items"]
        )
        features = client.get(f"{PREFIX}/map").json()
        assert features["type"] == "FeatureCollection"
        assert {f["properties"]["kind"] for f in features["features"]} == {
            "signal",
            "cluster",
            "facility",
            "road",
        }
        first = next(f for f in features["features"] if f["id"] == signal["id"])
        assert first["geometry"]["coordinates"] == [signal["lon"], signal["lat"]]
        assert set(first["properties"]) >= {"id", "title", "precision", "kind"}
        responses = [
            client.post(f"{PREFIX}/investigations", json={"signal_id": signal["id"]})
            for _ in range(2)
        ]
        assert all(response.status_code == 200 for response in responses)
        a, b = (response.json() for response in responses)
        brief_id = a["id"]
        assert a["demo"] and a["status"] == "PARTIAL" and "Synthetic" in a["limitations"][-1]
        assert (a["id"], a["evidence"], a["trace"]) == (b["id"], b["evidence"], b["trace"])
        assert [x["tool"] for x in b["trace"]] == [
            "signal",
            "related",
            "weather",
            "infrastructure",
            "clusters",
            "anomalies",
            "classification",
        ]
        assert {i for t in b["trace"] for i in t["evidence_ids"]} == {
            e["id"] for e in b["evidence"]
        }
        assert client.get(f"{PREFIX}/briefs/{brief_id}").json() == b
        assert client.get(f"{PREFIX}/briefs").json()["total"] == 1
    with TestClient(create_app(Settings(database_url=url))) as client:
        assert client.get(f"{PREFIX}/signals").json()["total"] == 0
        assert not client.get(f"{PREFIX}/map").json()["features"]
        assert client.get(f"{PREFIX}/briefs/{brief_id}").status_code == 404
        assert client.get(f"{PREFIX}/signals/demo-mobility-0").status_code == 404
    with TestClient(create_app(Settings(database_url=url, demo=True))) as client:
        assert client.get(f"{PREFIX}/briefs/{brief_id}").status_code == 200


def test_report_dedup_rate_limit_review_and_restart(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'reports.db'}"
    config = Settings(database_url=url, admin_token="integration-token", report_limit=3)
    with TestClient(create_app(config)) as client:
        initial = client.post(f"{PREFIX}/reports", json=report())
        assert initial.status_code == 201
        out = initial.json()
        assert out["status"] == "UNVERIFIED" and out["reviewed_at"] is None
        assert client.get(f"{PREFIX}/signals").json()["total"] == 0
        repeated = client.post(
            f"{PREFIX}/reports",
            json=report(
                description=" THE BUS STOP is temporarily CLOSED for maintenance. ",
                location="Example   Town",
            ),
        )
        assert repeated.status_code == 200 and repeated.json()["id"] == out["id"]
        assert (
            client.post(
                f"{PREFIX}/reports", json=report(description="Another event with distinct wording.")
            ).status_code
            == 201
        )
        path = f"{PREFIX}/reports/{out['id']}"
        assert client.patch(path, json={"status": "VERIFIED"}).status_code == 401
        assert (
            client.patch(
                path, json={"status": "VERIFIED"}, headers={"X-Admin-Token": "wrong"}
            ).status_code
            == 401
        )
        accepted = client.patch(
            path, json={"status": "VERIFIED", "review_note": "Checked"}, headers=ADMIN
        )
        assert accepted.status_code == 200 and accepted.json()["status"] == "VERIFIED"
        signal_id = f"report-{out['id']}"
        signal_path = f"{PREFIX}/signals/{signal_id}"
        assert client.get(signal_path).json()["provenance"]["report_id"] == out["id"]
        brief_id = client.post(f"{PREFIX}/investigations", json={"signal_id": signal_id}).json()[
            "id"
        ]
    with TestClient(create_app(config)) as client:
        assert client.get(f"{PREFIX}/reports", params={"limit": 1}).json()["total"] == 2
        limited = client.post(
            f"{PREFIX}/reports", json=report(description="Yet another separate report.")
        )
        assert limited.status_code == 429 and limited.headers["Retry-After"].isdigit()
        assert (
            client.patch(path, json={"status": "REJECTED"}, headers=ADMIN).json()["status"]
            == "REJECTED"
        )
        assert client.get(signal_path).status_code == 404
        assert client.get(f"{PREFIX}/briefs/{brief_id}").status_code == 404
        assert (
            client.patch(
                f"{PREFIX}/reports/missing", json={"status": "VERIFIED"}, headers=ADMIN
            ).status_code
            == 404
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"description": "short"},
        {"category": "HEALTH"},
        {"lat": 91},
        {"lon": None},
        {"observed_at": "2021-01-01T12:00:00"},
        {"observed_at": "2199-01-01T00:00:00Z"},
        {"status": "VERIFIED"},
        {"location": " "},
    ],
)
def test_report_validation(changes: dict[str, Any]) -> None:
    with TestClient(create_app(Settings(database_url="sqlite://"))) as client:
        response = client.post(f"{PREFIX}/reports", json=report(**changes))
        assert response.status_code == 422


def test_simulation_baseline_and_scenario() -> None:
    config = Settings(database_url="sqlite://", demo=True, admin_token="integration-token")
    params = {
        "signal_volume": 50,
        "rainfall_mm": 50,
        "road_availability": 0,
        "concentration": 1,
        "radius_km": 2,
        "lat": 51.5,
        "lon": -0.1,
    }
    with TestClient(create_app(config)) as client:
        first = client.post(f"{PREFIX}/simulations", json=params).json()
        assert first["baseline"]["signal_volume"] == 0 and first["scenario"]["index"] == 100
        assert first["delta"] == 100 and "not a prediction" in first["label"]
        item = client.post(
            f"{PREFIX}/reports",
            json=report(observed_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat()),
        ).json()
        client.patch(f"{PREFIX}/reports/{item['id']}", headers=ADMIN, json={"status": "VERIFIED"})
        updated = client.post(f"{PREFIX}/simulations", json=params).json()
        assert updated["baseline"]["signal_volume"] == 1
        assert updated["baseline"]["concentration"] == 1 and updated["delta"] == 84.4
        assert updated["baseline_signal_ids"] == [f"report-{item['id']}"]
        for patch in (
            {"radius_km": 0},
            {"road_availability": 2},
            {"rainfall_mm": -1},
            {"lat": "NaN"},
        ):
            assert client.post(f"{PREFIX}/simulations", json=params | patch).status_code == 422


def test_cors_exposes_analysis_status() -> None:
    with TestClient(create_app(Settings(database_url="sqlite://"))) as client:
        response = client.get(f"{PREFIX}/anomalies", headers={"Origin": "http://localhost:5173"})
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert "X-KITE-Analysis-Status" in response.headers["access-control-expose-headers"]
        assert (
            "access-control-allow-origin"
            not in client.get(
                f"{PREFIX}/health", headers={"Origin": "https://untrusted.invalid"}
            ).headers
        )
