import math
from datetime import datetime, timedelta, timezone

from routing.clients.weather_client import fetch_hourly_weather_batch, interpolate_weather_at
from routing.services.geometry import haversine_miles
from routing.services.risk_engine import RiskLevel, evaluate_checkpoint_risk


def _downsample_polyline(coords: list[list[float]], max_pts: int = 32) -> list[list[float]]:
    if len(coords) <= max_pts:
        return coords
    step = (len(coords) - 1) / (max_pts - 1)
    return [coords[int(round(i * step))] for i in range(max_pts)]


def build_corridor_grid(
    route_polylines: list[list[list[float]]],
    buffer_miles: float = 35.0,
    target_max_points: int = 68,
) -> list[tuple[float, float]]:
    """
    Build a compact spatial grid covering the corridor surrounding all candidate routes
    so the 0-48h heatmap stays tightly focused without wasting API quota on corners.
    """
    sampled_routes = [_downsample_polyline(poly) for poly in route_polylines if poly]
    all_pts = [pt for poly in sampled_routes for pt in poly]
    if not all_pts:
        return []

    lons = [p[0] for p in all_pts]
    lats = [p[1] for p in all_pts]
    mid_lat = (min(lats) + max(lats)) / 2.0
    lat_pad = buffer_miles / 69.0
    lon_pad = buffer_miles / max(15.0, 69.0 * math.cos(math.radians(mid_lat)))

    min_lat, max_lat = max(-85.0, min(lats) - lat_pad), min(85.0, max(lats) + lat_pad)
    min_lon, max_lon = min(lons) - lon_pad, max(lons) + lon_pad

    span_lat = max(0.25, max_lat - min_lat)
    span_lon = max(0.25, max_lon - min_lon)

    # Start with a ~12x12 candidate grid, keeping points within `buffer_miles` of any route
    candidates: list[tuple[float, float]] = []
    rows, cols = 12, 12
    for r in range(rows):
        lat = min_lat + (r + 0.5) * (span_lat / rows)
        for c in range(cols):
            lon = min_lon + (c + 0.5) * (span_lon / cols)
            if any(haversine_miles(lon, lat, rp[0], rp[1]) <= buffer_miles for rp in all_pts):
                candidates.append((round(lon, 4), round(lat, 4)))

    # Fallback: if corridor is very short/narrow, include route control points directly
    if len(candidates) < 12:
        for pt in all_pts:
            candidates.append((round(pt[0], 4), round(pt[1], 4)))

    # Deduplicate and cap cleanly to keep batch weather requests fast
    deduped = list(dict.fromkeys(candidates))
    if len(deduped) > target_max_points:
        step = len(deduped) / target_max_points
        deduped = [deduped[int(i * step)] for i in range(target_max_points)]
    return deduped


def build_corridor_heatmap(
    route_polylines: list[list[list[float]]],
    departure_dt: datetime,
    load_weight_lb: float,
    grid_points: list[tuple[float, float]] | None = None,
    weather_series: list[dict] | None = None,
) -> dict:
    """
    Precompute 49 hourly weather risk frames (+0h..+48h from departure) across the corridor
    so client slider scrubbing runs purely in-memory at 60fps.
    """
    if grid_points is None:
        grid_points = build_corridor_grid(route_polylines)
    if weather_series is None:
        weather_series = fetch_hourly_weather_batch(grid_points, forecast_days=7)

    base_hour = departure_dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = [base_hour + timedelta(hours=h) for h in range(49)]
    timestamps = [dt.strftime("%Y-%m-%dT%H:%M:%SZ") for dt in hours]

    frames: list[dict] = []
    for dt in hours:
        risks: list[float] = []
        winds: list[float] = []
        rains: list[float] = []
        snows: list[float] = []
        for series in weather_series:
            wx = interpolate_weather_at(series, dt)
            assessed = evaluate_checkpoint_risk(
                wx.wind_mph, wx.rain_in_hr, wx.snow_in_hr, load_weight_lb
            )
            # Normalize risk 0..1 across Low(1)->0.15 .. NoTravel(5)->1.0 for WebGL heatmap weights
            norm_risk = round((int(assessed.level) - 1) / (int(RiskLevel.NO_TRAVEL) - 1), 3)
            risks.append(max(0.05, norm_risk))
            winds.append(wx.wind_mph)
            rains.append(wx.rain_in_hr)
            snows.append(wx.snow_in_hr)
        frames.append(
            {
                "risk": risks,
                "wind_mph": winds,
                "rain_in_hr": rains,
                "snow_in_hr": snows,
            }
        )

    return {
        "hours": timestamps,
        "points": [[lon, lat] for lon, lat in grid_points],
        "frames": frames,
    }
