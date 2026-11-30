import hashlib
import logging
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from routing.services.geometry import (
    METERS_TO_MILES,
    decode_polyline,
    has_backtrack_spur,
    haversine_miles,
    route_similarity,
)
from .http import UpstreamServiceError, get_json, post_json

logger = logging.getLogger(__name__)

MAX_DETOUR_RATIO = 1.45


@dataclass(frozen=True)
class RawRoute:
    name: str
    coordinates: list[list[float]]  # [[lon, lat], ...]
    distance_miles: float
    duration_seconds: float
    segment_durations: list[float] | None
    provider: str = "valhalla-truck"


def _extract_osrm_segment_durations(legs: list[dict], coord_count: int) -> list[float] | None:
    durations: list[float] = []
    for leg in legs:
        ann = leg.get("annotation") or {}
        durs = ann.get("duration")
        if not isinstance(durs, list):
            return None
        durations.extend(float(d) for d in durs)
    return durations if len(durations) == coord_count - 1 else None


def _valhalla_segment_durations(
    coords: list[list[float]], maneuvers: list[dict]
) -> list[float] | None:
    edge_count = len(coords) - 1
    if edge_count <= 0 or not maneuvers:
        return None
    edge_miles = [
        haversine_miles(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
        for i in range(edge_count)
    ]
    seg_durs = [0.0] * edge_count
    for m in maneuvers:
        b = max(0, int(m.get("begin_shape_index", 0)))
        e = min(edge_count, int(m.get("end_shape_index", b)))
        t = max(0.0, float(m.get("time", 0.0)))
        if e <= b or t <= 0:
            continue
        span_dist = sum(edge_miles[b:e])
        if span_dist > 0:
            for idx in range(b, e):
                seg_durs[idx] += t * (edge_miles[idx] / span_dist)
        else:
            per_edge = t / (e - b)
            for idx in range(b, e):
                seg_durs[idx] += per_edge
    return seg_durs if sum(seg_durs) > 0 else None


def _parse_valhalla_trip(trip: dict, idx: int) -> RawRoute | None:
    legs = trip.get("legs") or []
    if not legs:
        return None
    coords: list[list[float]] = []
    seg_durs: list[float] = []
    all_have_durs = True
    for leg in legs:
        shape = leg.get("shape") or ""
        leg_coords = decode_polyline(shape, precision=6) if shape else []
        if len(leg_coords) < 2:
            continue
        leg_durs = _valhalla_segment_durations(leg_coords, leg.get("maneuvers") or [])
        if coords and coords[-1] == leg_coords[0]:
            coords.extend(leg_coords[1:])
        else:
            if coords:
                all_have_durs = False
            coords.extend(leg_coords)
        if leg_durs is None:
            all_have_durs = False
        else:
            seg_durs.extend(leg_durs)

    if len(coords) < 2:
        return None
    summary = trip.get("summary") or {}
    return RawRoute(
        name=f"Route {idx + 1}",
        coordinates=coords,
        distance_miles=round(float(summary.get("length", 0.0)), 2),
        duration_seconds=round(float(summary.get("time", 0.0)), 1),
        segment_durations=seg_durs if (all_have_durs and len(seg_durs) == len(coords) - 1) else None,
        provider="valhalla-truck",
    )


def _valhalla_request(
    origin: tuple[float, float],
    destination: tuple[float, float],
    load_weight_lb: float,
    alternates: int = 2,
    exclude_locations: list[tuple[float, float]] | None = None,
) -> list[RawRoute]:
    metric_tons = round(max(3.5, load_weight_lb * 0.000453592), 2)
    body: dict = {
        "locations": [
            {"lat": origin[1], "lon": origin[0]},
            {"lat": destination[1], "lon": destination[0]},
        ],
        "costing": "truck",
        "costing_options": {"truck": {"weight": metric_tons}},
        "alternates": alternates,
        "directions_options": {"units": "miles"},
    }
    if exclude_locations:
        body["exclude_locations"] = [{"lat": lat, "lon": lon} for lon, lat in exclude_locations]

    data = post_json(f"{settings.VALHALLA_BASE_URL}/route", json_body=body)
    if not isinstance(data, dict) or "trip" not in data:
        raise UpstreamServiceError("Unexpected response from Valhalla truck routing")

    trips = [data["trip"]]
    for alt in data.get("alternates") or []:
        if isinstance(alt, dict) and "trip" in alt:
            trips.append(alt["trip"])

    parsed: list[RawRoute] = []
    for idx, trip in enumerate(trips):
        route = _parse_valhalla_trip(trip, idx)
        if route is not None:
            parsed.append(route)
    return parsed


def _fetch_valhalla(
    origin: tuple[float, float], destination: tuple[float, float], load_weight_lb: float
) -> list[RawRoute]:
    primary_list = _valhalla_request(origin, destination, load_weight_lb, alternates=2)
    candidates = list(primary_list)
    clean = _select_clean_routes(candidates)

    # Probe alternate corridors via mid-route exclusion without forcing off-highway spurs
    if len(clean) < 3 and clean:
        excludes: list[tuple[float, float]] = []
        for attempt in range(2):
            if len(clean) >= 3 or attempt >= len(clean):
                break
            ref_coords = clean[attempt].coordinates
            mid = ref_coords[len(ref_coords) // 2]
            excludes.append((mid[0], mid[1]))
            try:
                extra = _valhalla_request(
                    origin,
                    destination,
                    load_weight_lb,
                    alternates=1,
                    exclude_locations=excludes,
                )
            except UpstreamServiceError:
                continue
            candidates.extend(extra)
            clean = _select_clean_routes(candidates)

    return clean


def _fetch_tomtom(
    origin: tuple[float, float], destination: tuple[float, float], load_weight_lb: float
) -> list[RawRoute]:
    weight_kg = int(max(1000, round(load_weight_lb * 0.453592)))
    path = f"{origin[1]:.6f},{origin[0]:.6f}:{destination[1]:.6f},{destination[0]:.6f}"
    data = get_json(
        f"https://api.tomtom.com/routing/1/calculateRoute/{path}/json",
        params={
            "key": settings.TOMTOM_API_KEY,
            "travelMode": "truck",
            "vehicleWeight": weight_kg,
            "maxAlternatives": 2,
            "routeRepresentation": "polyline",
            "traffic": "true",
        },
    )
    parsed: list[RawRoute] = []
    for idx, route in enumerate(data.get("routes") or []):
        coords: list[list[float]] = []
        for leg in route.get("legs") or []:
            pts = [[float(p["longitude"]), float(p["latitude"])] for p in leg.get("points") or []]
            if coords and pts and coords[-1] == pts[0]:
                coords.extend(pts[1:])
            else:
                coords.extend(pts)
        if len(coords) < 2:
            continue
        summary = route.get("summary") or {}
        parsed.append(
            RawRoute(
                name=f"Route {idx + 1}",
                coordinates=coords,
                distance_miles=round(float(summary.get("lengthInMeters", 0.0)) * METERS_TO_MILES, 2),
                duration_seconds=round(float(summary.get("travelTimeInSeconds", 0.0)), 1),
                segment_durations=None,
                provider="tomtom-truck",
            )
        )
    return _select_clean_routes(parsed)


def _fetch_mapbox(origin: tuple[float, float], destination: tuple[float, float]) -> list[RawRoute]:
    coord_str = f"{origin[0]:.6f},{origin[1]:.6f};{destination[0]:.6f},{destination[1]:.6f}"
    data = get_json(
        f"https://api.mapbox.com/directions/v5/mapbox/driving/{coord_str}",
        params={
            "access_token": settings.MAPBOX_ACCESS_TOKEN,
            "alternatives": "true",
            "geometries": "geojson",
            "overview": "full",
            "annotations": "duration",
        },
    )
    if data.get("code") != "Ok":
        raise UpstreamServiceError(data.get("message") or "Mapbox Directions failed")

    parsed: list[RawRoute] = []
    for idx, route in enumerate(data.get("routes") or []):
        coords = (route.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        seg_durs = _extract_osrm_segment_durations(route.get("legs") or [], len(coords))
        parsed.append(
            RawRoute(
                name=f"Route {idx + 1}",
                coordinates=[[float(c[0]), float(c[1])] for c in coords],
                distance_miles=round(float(route.get("distance", 0.0)) * METERS_TO_MILES, 2),
                duration_seconds=round(float(route.get("duration", 0.0)), 1),
                segment_durations=seg_durs,
                provider="mapbox",
            )
        )
    return _select_clean_routes(parsed)


def _fetch_osrm_fallback(
    origin: tuple[float, float], destination: tuple[float, float], load_weight_lb: float
) -> list[RawRoute]:
    coord_str = f"{origin[0]:.6f},{origin[1]:.6f};{destination[0]:.6f},{destination[1]:.6f}"
    data = get_json(
        f"{settings.OSRM_BASE_URL}/route/v1/driving/{coord_str}",
        params={
            "overview": "full",
            "geometries": "geojson",
            "alternatives": 3,
            "annotations": "duration",
            "steps": "false",
        },
    )
    if data.get("code") != "Ok":
        raise UpstreamServiceError(data.get("message") or "OSRM routing failed")

    # OSRM uses passenger car speeds; adjust conservatively for commercial truck cruise speeds
    truck_factor = 1.20 if load_weight_lb > 30000 else 1.15
    parsed: list[RawRoute] = []
    for idx, route in enumerate(data.get("routes") or []):
        coords = (route.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        raw_durs = _extract_osrm_segment_durations(route.get("legs") or [], len(coords))
        adj_durs = [d * truck_factor for d in raw_durs] if raw_durs else None
        parsed.append(
            RawRoute(
                name=f"Route {idx + 1}",
                coordinates=[[float(c[0]), float(c[1])] for c in coords],
                distance_miles=round(float(route.get("distance", 0.0)) * METERS_TO_MILES, 2),
                duration_seconds=round(float(route.get("duration", 0.0)) * truck_factor, 1),
                segment_durations=adj_durs,
                provider="osrm-truck-adjusted",
            )
        )
    return _select_clean_routes(parsed)


def _select_clean_routes(candidates: list[RawRoute]) -> list[RawRoute]:
    """Keep up to 3 distinct, direct, spur-free routes within reasonable detour bounds."""
    if not candidates:
        return []

    non_spur = [r for r in candidates if not has_backtrack_spur(r.coordinates)]
    pool = non_spur if non_spur else candidates[:1]
    primary = min(pool, key=lambda r: (r.duration_seconds, r.distance_miles))

    distinct: list[RawRoute] = [primary]
    for route in pool:
        if route is primary:
            continue
        if primary.duration_seconds > 0 and route.duration_seconds > primary.duration_seconds * MAX_DETOUR_RATIO:
            continue
        if primary.distance_miles > 0 and route.distance_miles > primary.distance_miles * MAX_DETOUR_RATIO:
            continue
        if all(route_similarity(route.coordinates, kept.coordinates) < 0.85 for kept in distinct):
            distinct.append(route)
        if len(distinct) == 3:
            break
    return distinct


def fetch_three_routes(
    origin: tuple[float, float],
    destination: tuple[float, float],
    load_weight_lb: float = 0.0,
) -> list[RawRoute]:
    """
    Fetch up to 3 clean, spur-free truck route options between `(lon, lat)` origin and destination.
    Priority: TomTom (if key) -> Mapbox (if key) -> Valhalla Truck Mode (<=850 mi) -> OSRM fallback.
    """
    weight_bucket = int(load_weight_lb // 5000)
    provider_tag = (
        "tomtom"
        if settings.TOMTOM_API_KEY
        else "mapbox" if settings.MAPBOX_ACCESS_TOKEN else "valhalla"
    )
    cache_key = "routes:" + hashlib.sha256(
        f"{origin[0]:.4f},{origin[1]:.4f}->{destination[0]:.4f},{destination[1]:.4f}:{provider_tag}:{weight_bucket}".encode()
    ).hexdigest()[:24]
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    routes: list[RawRoute] = []
    if settings.TOMTOM_API_KEY:
        try:
            routes = _fetch_tomtom(origin, destination, load_weight_lb)
        except UpstreamServiceError as exc:
            logger.warning("TomTom routing failed (%s); falling back", exc)

    if not routes and settings.MAPBOX_ACCESS_TOKEN:
        try:
            routes = _fetch_mapbox(origin, destination)
        except UpstreamServiceError as exc:
            logger.warning("Mapbox routing failed (%s); falling back", exc)

    if not routes:
        crow_miles = haversine_miles(origin[0], origin[1], destination[0], destination[1])
        # Public Valhalla enforces a 1,500 km (~932 mi) straight-line limit; skip on longer corridors.
        if crow_miles <= 920.0:
            try:
                routes = _fetch_valhalla(origin, destination, load_weight_lb)
            except UpstreamServiceError as exc:
                logger.warning("Valhalla truck routing failed (%s); falling back to OSRM", exc)
        if not routes:
            routes = _fetch_osrm_fallback(origin, destination, load_weight_lb)

    if not routes:
        raise UpstreamServiceError("No drivable route found between origin and destination")

    final_routes = [
        RawRoute(
            name=f"Route {i + 1}",
            coordinates=r.coordinates,
            distance_miles=r.distance_miles,
            duration_seconds=r.duration_seconds,
            segment_durations=r.segment_durations,
            provider=r.provider,
        )
        for i, r in enumerate(routes[:3])
    ]
    cache.set(cache_key, final_routes, timeout=3600)
    return final_routes
