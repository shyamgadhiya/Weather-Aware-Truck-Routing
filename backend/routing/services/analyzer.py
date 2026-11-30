import math
import time
from datetime import datetime, timezone

from routing.clients.routing_client import fetch_three_routes
from routing.clients.weather_client import fetch_hourly_weather_batch, interpolate_weather_at
from routing.services.geometry import sample_route_checkpoints
from routing.services.heatmap import build_corridor_grid, build_corridor_heatmap
from routing.services.recommender import explain_recommendation, summarize_route_risk
from routing.services.risk_engine import evaluate_checkpoint_risk


def analyze_trip(
    origin: tuple[float, float, str],
    destination: tuple[float, float, str],
    departure_dt: datetime,
    load_weight_lb: float,
    interval_miles: int,
) -> dict:
    """Orchestrate 3-route generation, ETA weather sampling, risk/load scoring, and heatmap."""
    t0 = time.perf_counter()
    dep_utc = departure_dt.astimezone(timezone.utc)

    raw_routes = fetch_three_routes(
        (origin[0], origin[1]),
        (destination[0], destination[1]),
        load_weight_lb=load_weight_lb,
    )

    # 1. Sample checkpoints at 10/25/50 mile intervals with segment-duration ETA interpolation
    sampled_per_route = []
    all_cp_coords: list[tuple[float, float]] = []
    for raw in raw_routes:
        cps, geom_miles = sample_route_checkpoints(
            coordinates=raw.coordinates,
            total_duration_seconds=raw.duration_seconds,
            departure_dt=dep_utc,
            interval_miles=interval_miles,
            segment_durations=raw.segment_durations,
        )
        total_miles = raw.distance_miles if raw.distance_miles > 0 else geom_miles
        sampled_per_route.append((raw, cps, total_miles))
        all_cp_coords.extend((cp.lon, cp.lat) for cp in cps)

    # 2. Batch-fetch Open-Meteo forecasts for checkpoints AND corridor heatmap grid together
    route_polylines = [raw.coordinates for raw in raw_routes]
    grid_points = build_corridor_grid(route_polylines)
    max_elapsed_sec = max((r.duration_seconds for r in raw_routes), default=0.0)
    horizon_hours = max(49.0, max_elapsed_sec / 3600.0 + 2.0)
    days_ahead = max(0.0, (dep_utc - datetime.now(timezone.utc)).total_seconds() / 86400.0)
    forecast_days = min(7, max(3, int(math.ceil(days_ahead + horizon_hours / 24.0)) + 1))
    combined_series = fetch_hourly_weather_batch(
        all_cp_coords + grid_points, forecast_days=forecast_days
    )
    cp_weather_series = combined_series[: len(all_cp_coords)]
    grid_weather_series = combined_series[len(all_cp_coords) :]

    # 3. Evaluate weather + load rules at each checkpoint ETA & summarize each route
    evaluated_routes = []
    summaries = []
    cursor = 0
    for idx, (raw, cps, total_miles) in enumerate(sampled_per_route):
        route_series = cp_weather_series[cursor : cursor + len(cps)]
        cursor += len(cps)

        cp_payloads = []
        risk_inputs = []
        for cp, series in zip(cps, route_series):
            wx = interpolate_weather_at(series, cp.eta)
            risk = evaluate_checkpoint_risk(
                wind_mph=wx.wind_mph,
                rain_in_hr=wx.rain_in_hr,
                snow_in_hr=wx.snow_in_hr,
                load_weight_lb=load_weight_lb,
            )
            risk_inputs.append((cp.segment_miles, risk.level))
            cp_payloads.append(
                {
                    "index": cp.index,
                    "lon": cp.lon,
                    "lat": cp.lat,
                    "mile_marker": cp.mile_marker,
                    "segment_miles": cp.segment_miles,
                    "elapsed_seconds": cp.elapsed_seconds,
                    "eta": cp.eta.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "is_origin": cp.is_origin,
                    "is_destination": cp.is_destination,
                    "weather": {
                        "wind_mph": wx.wind_mph,
                        "rain_in_hr": wx.rain_in_hr,
                        "snow_in_hr": wx.snow_in_hr,
                        "weather_code": wx.weather_code,
                    },
                    "risk": {
                        "level": risk.level.label,
                        "slug": risk.level.slug,
                        "score": risk.score,
                        "wind_risk": risk.wind_risk.label,
                        "rain_risk": risk.rain_risk.label,
                        "snow_risk": risk.snow_risk.label,
                        "load_adjusted": risk.load_adjusted,
                        "reasons": risk.reasons,
                    },
                }
            )

        summary = summarize_route_risk(
            checkpoints_risks=risk_inputs,
            total_miles=sum(c.segment_miles for c in cps) or total_miles,
            duration_seconds=raw.duration_seconds,
        )
        summaries.append(summary)
        evaluated_routes.append((idx, raw, cp_payloads, summary))

    # 4. Rank routes per PDF rules: NoTravel guard -> Severe mi -> High mi -> Avg risk -> Duration
    ranked_indices = [
        idx for idx, _ in sorted(enumerate(summaries), key=lambda pair: pair[1].sort_key())
    ]
    best_idx = ranked_indices[0]
    rec_status, rec_reason = explain_recommendation(summaries, best_idx)
    rank_lookup = {orig_idx: rank + 1 for rank, orig_idx in enumerate(ranked_indices)}

    routes_out = []
    for orig_idx, raw, cp_payloads, summary in evaluated_routes:
        eta_dest = cp_payloads[-1]["eta"] if cp_payloads else dep_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        routes_out.append(
            {
                "id": f"route-{orig_idx + 1}",
                "name": raw.name,
                "rank": rank_lookup[orig_idx],
                "is_recommended": orig_idx == best_idx,
                "coordinates": raw.coordinates,
                "summary": {
                    "total_miles": round(raw.distance_miles or summary.total_miles, 1),
                    "duration_seconds": summary.duration_seconds,
                    "eta_destination": eta_dest,
                    "low_miles": summary.low_miles,
                    "moderate_miles": summary.moderate_miles,
                    "high_miles": summary.high_miles,
                    "severe_miles": summary.severe_miles,
                    "no_travel_miles": summary.no_travel_miles,
                    "avg_risk_score": summary.avg_risk_score,
                    "max_risk": summary.max_risk.label,
                    "has_no_travel": summary.has_no_travel,
                },
                "checkpoints": cp_payloads,
            }
        )

    routes_out.sort(key=lambda r: r["rank"])

    # 5. Build 0-48h corridor heatmap payload using pre-fetched weather series
    corridor_heatmap = build_corridor_heatmap(
        route_polylines=route_polylines,
        departure_dt=dep_utc,
        load_weight_lb=load_weight_lb,
        grid_points=grid_points,
        weather_series=grid_weather_series,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "origin": {"label": origin[2], "lon": origin[0], "lat": origin[1]},
        "destination": {"label": destination[2], "lon": destination[0], "lat": destination[1]},
        "departure_time": dep_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "load_weight_lb": load_weight_lb,
        "interval_miles": interval_miles,
        "recommendation_status": rec_status,
        "recommendation_reason": rec_reason,
        "recommended_route_id": f"route-{best_idx + 1}",
        "routes": routes_out,
        "corridor_heatmap": corridor_heatmap,
        "meta": {
            "routing_provider": raw_routes[0].provider if raw_routes else "unknown",
            "weather_provider": "open-meteo",
            "elapsed_ms": elapsed_ms,
        },
    }
