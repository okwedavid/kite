import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pytest import MonkeyPatch

from app.config import Settings
from app.local_news import LOCAL_NEWS_SOURCES
from app.main import create_app
from app.sources import SOURCES, WEATHER

RSS = b"""<rss version='2.0'><channel><title>Local headlines</title><item>
<title>Port Harcourt road repairs announced</title>
<link>https://www.channelstv.com/news/road-repairs/</link>
<pubDate>Thu, 17 Dec 2020 08:00:00 +0100</pubDate>
</item></channel></rss>"""
EMPTY_RSS = b"<rss version='2.0'><channel><title>Local headlines</title></channel></rss>"


def test_regional_sources_and_snapshot_preserve_live_routes(monkeypatch: MonkeyPatch) -> None:
    for registry in (SOURCES, LOCAL_NEWS_SOURCES):
        for identifier, (title, url, _) in registry.items():
            monkeypatch.setitem(registry, identifier, (title, url, 0.0))
    live_map = False

    def provider(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "www.channelstv.com":
            return httpx.Response(200, content=RSS)
        if host in {"www.premiumtimesng.com", "nema.gov.ng"}:
            return httpx.Response(200, content=EMPTY_RSS)
        if host == "overpass-api.de" and live_map:
            return httpx.Response(
                200,
                json={
                    "elements": [
                        {
                            "id": 1234,
                            "type": "node",
                            "lat": 4.81,
                            "lon": 7.02,
                            "tags": {"amenity": "clinic", "name": "Live registry clinic"},
                        }
                    ]
                },
            )
        return httpx.Response(403)

    config = Settings(
        database_url="sqlite:///:memory:",
        regional_sources=True,
        admin_token="test-admin",
        cache_seconds=0,
    )
    headers = {"Authorization": "Bearer test-admin"}
    with TestClient(create_app(config, transport=httpx.MockTransport(provider))) as client:
        assert client.get("/api/v1/ready").json()["status"] == "ready"
        initial = client.get("/api/v1/map").json()["features"]
        assert any(f["properties"]["source"] == "osm-snapshot" for f in initial)
        run = client.post("/api/v1/ingestion", headers=headers)
        assert run.status_code == 200 and run.json()["status"] == "degraded"
        assert run.json()["signals_added"] == 1
        statuses = {s["id"]: s["status"] for s in client.get("/api/v1/sources").json()["items"]}
        assert statuses["channels-tv"] == statuses["nema"] == "ok"
        assert statuses["osm"] == "degraded"
        assert statuses["osm-snapshot"] == "available"
        row = client.get("/api/v1/signals").json()["items"][0]
        assert row["status"] == "UNVERIFIED" and row["lat"] is None and row["demo"] is False
        assert client.get("/api/v1/reports").json()["total"] == 0
        live_map = True
        assert client.post("/api/v1/ingestion", headers=headers).json()["features_upserted"] == 1
        features = client.get("/api/v1/map").json()["features"]
        assert [f["properties"]["source"] for f in features] == ["osm"]


def test_paid_weather_key_never_appears_in_public_results() -> None:
    key = "unit-test-key"

    def provider(request: httpx.Request) -> httpx.Response:
        if request.url.host == "customer-api.open-meteo.com":
            assert request.url.params["apikey"] == key
            return httpx.Response(
                200,
                json={
                    "current": {
                        "time": "2020-12-17T08:00",
                        "temperature_2m": 25,
                        "precipitation": 2,
                    }
                },
            )
        assert not str(request.url).startswith(WEATHER)
        return httpx.Response(403)

    config = Settings(
        database_url="sqlite:///:memory:",
        admin_token="test-admin",
        open_meteo_api_key=SecretStr(key),
    )
    with TestClient(create_app(config, transport=httpx.MockTransport(provider))) as client:
        r = client.post("/api/v1/ingestion", headers={"Authorization": "Bearer test-admin"})
        assert r.json()["signals_added"] == 1
        row = client.get("/api/v1/signals").json()["items"][0]
        assert row["source"] == "open-meteo"
        assert "customer-api.open-meteo.com" in row["source_url"]
        for path in ("/sources", "/signals", f"/signals/{row['id']}"):
            assert key not in client.get(f"/api/v1{path}").text
        assert key not in r.text
