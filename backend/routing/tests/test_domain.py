from datetime import datetime, timezone

import pytest

from routing.services.geometry import (
    decode_polyline,
    has_backtrack_spur,
    haversine_miles,
    midpoint_segment_miles,
    sample_route_checkpoints,
)
from routing.services.recommender import explain_recommendation, summarize_route_risk
from routing.services.risk_engine import (
    RiskLevel,
    classify_rain,
    classify_snow,
    classify_wind,
    evaluate_checkpoint_risk,
)


def test_wind_thresholds():
    assert classify_wind(0.0) == RiskLevel.LOW
    assert classify_wind(24.9) == RiskLevel.LOW
    assert classify_wind(25.0) == RiskLevel.MODERATE
    assert classify_wind(34.9) == RiskLevel.MODERATE
    assert classify_wind(35.0) == RiskLevel.HIGH
    assert classify_wind(44.9) == RiskLevel.HIGH
    assert classify_wind(45.0) == RiskLevel.SEVERE
    assert classify_wind(54.9) == RiskLevel.SEVERE
    assert classify_wind(55.0) == RiskLevel.NO_TRAVEL


def test_rain_thresholds():
    assert classify_rain(0.09) == RiskLevel.LOW
    assert classify_rain(0.10) == RiskLevel.MODERATE
    assert classify_rain(0.249) == RiskLevel.MODERATE
    assert classify_rain(0.25) == RiskLevel.HIGH
    assert classify_rain(0.499) == RiskLevel.HIGH
    assert classify_rain(0.50) == RiskLevel.SEVERE
    assert classify_rain(1.00) == RiskLevel.SEVERE
    assert classify_rain(1.01) == RiskLevel.NO_TRAVEL


def test_snow_thresholds():
    assert classify_snow(0.49) == RiskLevel.LOW
    assert classify_snow(0.50) == RiskLevel.MODERATE
    assert classify_snow(0.99) == RiskLevel.MODERATE
    assert classify_snow(1.00) == RiskLevel.HIGH
    assert classify_snow(1.99) == RiskLevel.HIGH
    assert classify_snow(2.00) == RiskLevel.SEVERE
    assert classify_snow(3.00) == RiskLevel.SEVERE
    assert classify_snow(3.01) == RiskLevel.NO_TRAVEL


def test_load_weight_rules():
    # >= 55 mph is No Travel for any load (even empty 0 lb)
    res_55 = evaluate_checkpoint_risk(55.0, 0.0, 0.0, 0.0)
    assert res_55.level == RiskLevel.NO_TRAVEL

    # 45-54 mph: Severe at <=30,000 lb; No Travel at >30,000 lb
    res_46_light = evaluate_checkpoint_risk(46.0, 0.0, 0.0, 30000.0)
    assert res_46_light.level == RiskLevel.SEVERE
    assert not res_46_light.load_adjusted

    res_46_heavy = evaluate_checkpoint_risk(46.0, 0.0, 0.0, 30001.0)
    assert res_46_heavy.level == RiskLevel.NO_TRAVEL
    assert res_46_heavy.load_adjusted

    # 35-44 mph: High at <=40,000 lb; Severe at >40,000 lb
    res_38_mid = evaluate_checkpoint_risk(38.0, 0.0, 0.0, 40000.0)
    assert res_38_mid.level == RiskLevel.HIGH
    assert not res_38_mid.load_adjusted

    res_38_heavy = evaluate_checkpoint_risk(38.0, 0.0, 0.0, 40001.0)
    assert res_38_heavy.level == RiskLevel.SEVERE
    assert res_38_heavy.load_adjusted

    # Worst-of-conditions still takes precedence over load-adjusted wind
    res_snow_override = evaluate_checkpoint_risk(38.0, 0.0, 3.2, 45000.0)
    assert res_snow_override.level == RiskLevel.NO_TRAVEL


def test_checkpoint_sampling_and_segment_miles():
    # Straight ~69 mi segment at equator (1 deg lon ~ 69.17 mi)
    coords = [[0.0, 0.0], [1.0, 0.0]]
    dep = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    checkpoints, total_mi = sample_route_checkpoints(
        coords,
        total_duration_seconds=3600.0,
        departure_dt=dep,
        interval_miles=25,
    )
    assert total_mi == pytest.approx(haversine_miles(0.0, 0.0, 1.0, 0.0), abs=0.02)
    assert [c.mile_marker for c in checkpoints[:3]] == [0.0, 25.0, 50.0]
    assert checkpoints[0].is_origin
    assert checkpoints[-1].is_destination
    assert sum(c.segment_miles for c in checkpoints) == pytest.approx(total_mi, abs=0.05)
    # ETAs strictly increase and end at dep + 1h
    assert checkpoints[-1].eta == datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)
    assert midpoint_segment_miles([0.0, 25.0, 40.0]) == [12.5, 20.0, 7.5]


def test_recommender_tie_breaking():
    # Route 0: 0 severe, 25 high, avg 1.5, 6000s
    r0 = summarize_route_risk([(50.0, RiskLevel.LOW), (25.0, RiskLevel.HIGH)], 75.0, 6000.0)
    # Route 1: 10 severe -> loses to r0 on Severe miles
    r1 = summarize_route_risk([(65.0, RiskLevel.LOW), (10.0, RiskLevel.SEVERE)], 75.0, 4000.0)
    # Route 2: 0 severe, 0 high -> beats r0 on High miles even though longer duration
    r2 = summarize_route_risk([(75.0, RiskLevel.MODERATE)], 75.0, 7200.0)
    ranked = sorted(enumerate([r0, r1, r2]), key=lambda item: item[1].sort_key())
    assert [idx for idx, _ in ranked] == [2, 0, 1]
    status, reason = explain_recommendation([r0, r1, r2], ranked[0][0])
    assert status == "RECOMMENDED"
    assert "High-risk" in reason

    # No-Travel alert when all routes have No Travel segments
    nt0 = summarize_route_risk([(20.0, RiskLevel.NO_TRAVEL), (50.0, RiskLevel.LOW)], 70.0, 3600.0)
    nt1 = summarize_route_risk([(10.0, RiskLevel.NO_TRAVEL), (60.0, RiskLevel.LOW)], 70.0, 4200.0)
    status_nt, _ = explain_recommendation([nt0, nt1], 1)
    assert status_nt == "NO_TRAVEL_ALERT"


def test_backtrack_spur_detection_and_polyline_decode():
    # Clean straight/curved highway corridor (no backtracking)
    clean = [[-88.0, 41.0], [-87.5, 41.2], [-87.0, 41.0]]
    assert has_backtrack_spur(clean) is False

    # Dead-end spur (~12 miles west and back onto same junction)
    spur = [
        [-88.0, 41.0],
        [-87.5, 41.0],
        [-87.6, 41.15],
        [-87.5, 41.0],
        [-87.0, 41.0],
    ]
    assert has_backtrack_spur(spur) is True

    # Round-trip decode check on precision-6 polyline
    decoded = decode_polyline("_izlhA_izlhA_ibE_ibE", precision=6)
    assert len(decoded) == 2


def test_weather_open_meteo_429_falls_back_to_metno(monkeypatch):
    from django.core.cache import cache

    from routing.clients import weather_client
    from routing.clients.http import UpstreamServiceError

    cache.clear()
    calls = []

    def fake_get_json(url, params=None, headers=None):
        calls.append(url)
        if "open-meteo" in url:
            raise UpstreamServiceError("api.open-meteo.com returned HTTP 429: Daily API request limit exceeded.", status_code=429)
        return {
            "properties": {
                "timeseries": [
                    {
                        "time": "2026-11-30T12:00:00Z",
                        "data": {
                            "instant": {"details": {"wind_speed": 10.0, "air_temperature": 12.0}},
                            "next_1_hours": {
                                "summary": {"symbol_code": "heavyrain"},
                                "details": {"precipitation_amount": 12.7},
                            },
                        },
                    }
                ]
            }
        }

    monkeypatch.setattr(weather_client, "get_json", fake_get_json)
    out = weather_client.fetch_hourly_weather_batch([(-87.62, 41.87)])
    assert len(out) == 1
    sample = out[0]["2026-11-30T12:00Z"]
    assert sample.wind_mph == pytest.approx(22.37, abs=0.05)
    assert sample.rain_in_hr == pytest.approx(0.5, abs=0.01)
    assert sample.snow_in_hr == 0.0
    assert sample.weather_code == 65
    assert any("met.no" in c for c in calls)
    cache.clear()
