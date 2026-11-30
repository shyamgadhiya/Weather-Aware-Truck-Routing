from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


def _encode_poly6(coords: list[list[float]]) -> str:
    out: list[str] = []
    prev_lat = 0
    prev_lon = 0
    for lon, lat in coords:
        ilat = int(round(lat * 1e6))
        ilon = int(round(lon * 1e6))
        for val in (ilat - prev_lat, ilon - prev_lon):
            v = ~(val << 1) if val < 0 else (val << 1)
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def _make_valhalla_trip(coords: list[list[float]], miles: float, seconds: float) -> dict:
    return {
        "summary": {"length": miles, "time": seconds},
        "legs": [
            {
                "shape": _encode_poly6(coords),
                "maneuvers": [
                    {
                        "begin_shape_index": 0,
                        "end_shape_index": len(coords) - 1,
                        "time": seconds,
                    }
                ],
            }
        ],
    }


def _make_osrm_route(coords: list[list[float]], distance_m: float, duration_s: float) -> dict:
    seg_count = len(coords) - 1
    return {
        "distance": distance_m,
        "duration": duration_s,
        "geometry": {"type": "LineString", "coordinates": coords},
        "legs": [{"annotation": {"duration": [duration_s / seg_count] * seg_count}}],
    }


def _make_open_meteo_payload(base_dt, wind_mph: float, rain_in: float, snow_cm: float) -> dict:
    hours = [(base_dt + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(72)]
    return {
        "hourly_units": {
            "time": "iso8601",
            "wind_speed_10m": "mp/h",
            "rain": "inch",
            "snowfall": "cm",
            "weather_code": "wmo code",
        },
        "hourly": {
            "time": hours,
            "wind_speed_10m": [wind_mph] * len(hours),
            "rain": [rain_in] * len(hours),
            "snowfall": [snow_cm] * len(hours),
            "weather_code": [0] * len(hours),
        },
    }


@pytest.mark.django_db
def test_health_endpoint():
    client = APIClient()
    resp = client.get("/api/health/")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": True, "cache": True}


def test_geocode_endpoint_and_validation():
    client = APIClient()
    assert client.get("/api/geocode/?q=a").json() == {"results": []}

    mock_photon = {
        "features": [
            {
                "geometry": {"coordinates": [-87.6298, 41.8781]},
                "properties": {"name": "Chicago", "state": "Illinois", "country": "United States"},
            }
        ]
    }
    with patch("routing.clients.geocoding_client.get_json", return_value=mock_photon):
        resp = client.get("/api/geocode/?q=Chicago")
    assert resp.status_code == 200
    assert resp.json()["results"][0]["label"] == "Chicago, Illinois, United States"


def test_analyze_validation_errors():
    client = APIClient()
    now = timezone.now()

    bad_interval = {
        "origin": {"label": "A", "lon": -87.6, "lat": 41.8},
        "destination": {"label": "B", "lon": -86.6, "lat": 41.8},
        "departure_time": (now + timedelta(hours=1)).isoformat(),
        "load_weight_lb": 42000,
        "interval_miles": 15,
    }
    resp_int = client.post("/api/routes/analyze/", bad_interval, format="json")
    assert resp_int.status_code == 400
    assert "interval_miles" in resp_int.json()

    same_place = {
        "origin": {"label": "A", "lon": -87.6, "lat": 41.8},
        "destination": {"label": "A", "lon": -87.6, "lat": 41.8},
        "departure_time": (now + timedelta(hours=1)).isoformat(),
        "load_weight_lb": 42000,
        "interval_miles": 25,
    }
    resp_same = client.post("/api/routes/analyze/", same_place, format="json")
    assert resp_same.status_code == 400
    assert "non_field_errors" in resp_same.json()


@override_settings(MAPBOX_ACCESS_TOKEN="", TOMTOM_API_KEY="")
def test_analyze_valhalla_filters_spurs_and_scores_load_rules():
    client = APIClient()
    dep = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)

    # Route 1: direct east-west (~53 mi, 3600s), passes midpoint storm (-87.5, 41.0)
    t1 = _make_valhalla_trip([[-88.0, 41.0], [-87.5, 41.0], [-87.0, 41.0]], 53.0, 3600.0)
    # Route 2: slightly northern detour (4500s), bypasses midpoint storm
    t2 = _make_valhalla_trip([[-88.0, 41.0], [-87.5, 41.8], [-87.0, 41.0]], 68.0, 4500.0)
    # Bad spur route (backtracks at -87.5, 41.0) -> must be rejected!
    t_spur = _make_valhalla_trip(
        [[-88.0, 41.0], [-87.5, 41.0], [-87.6, 41.2], [-87.5, 41.0], [-87.0, 41.0]],
        75.0,
        4800.0,
    )
    # Route 3 (clean southern bypass via exclude_locations): calm, 5000s
    t3 = _make_valhalla_trip([[-88.0, 41.0], [-87.5, 40.2], [-87.0, 41.0]], 71.0, 5000.0)

    def fake_post_json(url, json_body, headers=None):
        if "exclude_locations" not in json_body:
            return {"trip": t1, "alternates": [{"trip": t2}, {"trip": t_spur}]}
        return {"trip": t3}

    def fake_weather_json(url, params=None, headers=None):
        lats = [float(x) for x in params["latitude"].split(",")]
        lons = [float(x) for x in params["longitude"].split(",")]
        items = []
        for lon, lat in zip(lons, lats):
            if abs(lat - 41.0) < 0.25 and -87.8 < lon < -87.2:
                items.append(_make_open_meteo_payload(dep - timedelta(hours=1), 38.0, 0.0, 0.0))
            else:
                items.append(_make_open_meteo_payload(dep - timedelta(hours=1), 10.0, 0.0, 1.27))
        return items[0] if len(items) == 1 else items

    payload = {
        "origin": {"label": "Origin", "lon": -88.0, "lat": 41.0},
        "destination": {"label": "Dest", "lon": -87.0, "lat": 41.0},
        "departure_time": dep.isoformat(),
        "load_weight_lb": 45000,
        "interval_miles": 25,
    }

    with patch("routing.clients.routing_client.post_json", side_effect=fake_post_json), patch(
        "routing.clients.weather_client.get_json", side_effect=fake_weather_json
    ):
        resp = client.post("/api/routes/analyze/", payload, format="json")

    assert resp.status_code == 200
    body = resp.json()
    assert body["meta"]["routing_provider"] == "valhalla-truck"
    assert len(body["routes"]) == 3
    # Spur route rejected; Route 2 beats Route 1 (38 mph + 45,000 lb -> Severe)
    assert body["recommended_route_id"] == "route-2"
    assert body["routes"][0]["is_recommended"] is True
    assert body["routes"][0]["summary"]["severe_miles"] == 0.0

    r1_out = next(r for r in body["routes"] if r["id"] == "route-1")
    assert r1_out["summary"]["severe_miles"] > 0.0
    assert any(cp["risk"]["load_adjusted"] for cp in r1_out["checkpoints"])

    hm = body["corridor_heatmap"]
    assert len(hm["hours"]) == 49
    assert len(hm["frames"]) == 49
    assert len(hm["points"]) >= 12


@override_settings(MAPBOX_ACCESS_TOKEN="", TOMTOM_API_KEY="")
def test_osrm_fallback_when_valhalla_fails():
    from routing.clients.http import UpstreamServiceError

    client = APIClient()
    dep = timezone.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
    r1 = _make_osrm_route([[-88.0, 41.0], [-87.5, 41.0], [-87.0, 41.0]], 112654.0, 3600.0)

    def fake_get_json(url, params=None, headers=None):
        if "/route/v1/driving/" in url:
            return {"code": "Ok", "routes": [r1]}
        if "/v1/forecast" in url:
            lats = [float(x) for x in params["latitude"].split(",")]
            items = [_make_open_meteo_payload(dep - timedelta(hours=1), 10.0, 0.0, 0.0) for _ in lats]
            return items[0] if len(items) == 1 else items
        raise AssertionError(f"Unexpected URL: {url}")

    payload = {
        "origin": {"label": "Origin", "lon": -88.0, "lat": 41.0},
        "destination": {"label": "Dest", "lon": -87.0, "lat": 41.0},
        "departure_time": dep.isoformat(),
        "load_weight_lb": 42000,
        "interval_miles": 25,
    }

    with patch("routing.clients.routing_client.post_json", side_effect=UpstreamServiceError("busy")), patch(
        "routing.clients.routing_client.get_json", side_effect=fake_get_json
    ), patch("routing.clients.weather_client.get_json", side_effect=fake_get_json):
        resp = client.post("/api/routes/analyze/", payload, format="json")

    assert resp.status_code == 200
    body = resp.json()
    assert body["meta"]["routing_provider"] == "osrm-truck-adjusted"
    # Car 3600s adjusted by 1.20x heavy truck factor -> 4320s
    assert body["routes"][0]["summary"]["duration_seconds"] == pytest.approx(4320.0, abs=1.0)


@override_settings(MAPBOX_ACCESS_TOKEN="", TOMTOM_API_KEY="")
def test_upstream_failure_returns_503():
    from routing.clients.http import UpstreamServiceError

    client = APIClient()
    dep = timezone.now() + timedelta(hours=1)
    payload = {
        "origin": {"label": "A", "lon": -88.0, "lat": 41.0},
        "destination": {"label": "B", "lon": -87.0, "lat": 41.0},
        "departure_time": dep.isoformat(),
        "load_weight_lb": 25000,
        "interval_miles": 25,
    }
    with patch("routing.clients.routing_client.post_json", side_effect=UpstreamServiceError("timeout")), patch(
        "routing.clients.routing_client.get_json", side_effect=UpstreamServiceError("timeout")
    ):
        resp = client.post("/api/routes/analyze/", payload, format="json")
    assert resp.status_code == 503
    assert "detail" in resp.json()
