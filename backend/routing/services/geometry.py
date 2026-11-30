import math
from dataclasses import dataclass
from datetime import datetime, timedelta

EARTH_RADIUS_MILES = 3958.7613
METERS_TO_MILES = 0.000621371192


@dataclass(frozen=True)
class SampledCheckpoint:
    index: int
    lon: float
    lat: float
    mile_marker: float
    segment_miles: float
    elapsed_seconds: float
    eta: datetime
    is_origin: bool
    is_destination: bool


def haversine_miles(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Compute great-circle distance in statute miles between two WGS84 points."""
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = math.sin(dlat / 2.0) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def midpoint_segment_miles(mile_markers: list[float]) -> list[float]:
    """Partition total route miles across checkpoints so segment miles sum exactly to total."""
    n = len(mile_markers)
    if n == 0:
        return []
    if n == 1:
        return [0.0]
    segments: list[float] = []
    for i in range(n):
        if i == 0:
            seg = (mile_markers[1] - mile_markers[0]) / 2.0
        elif i == n - 1:
            seg = (mile_markers[-1] - mile_markers[-2]) / 2.0
        else:
            seg = (mile_markers[i + 1] - mile_markers[i - 1]) / 2.0
        segments.append(round(max(0.0, seg), 4))
    return segments


def sample_route_checkpoints(
    coordinates: list[list[float]],
    total_duration_seconds: float,
    departure_dt: datetime,
    interval_miles: int,
    segment_durations: list[float] | None = None,
) -> tuple[list[SampledCheckpoint], float]:
    """
    Sample checkpoints every `interval_miles` along `[lon, lat]` route geometry,
    interpolating location and ETA from segment durations when available.
    """
    if len(coordinates) < 2:
        raise ValueError("Route geometry must contain at least 2 coordinates")

    cum_miles = [0.0]
    edge_miles: list[float] = []
    for i in range(len(coordinates) - 1):
        d = haversine_miles(
            coordinates[i][0], coordinates[i][1], coordinates[i + 1][0], coordinates[i + 1][1]
        )
        edge_miles.append(d)
        cum_miles.append(cum_miles[-1] + d)

    total_miles = cum_miles[-1]
    cum_sec = [0.0]
    if segment_durations and len(segment_durations) == len(edge_miles):
        raw_total = sum(segment_durations)
        scale = (total_duration_seconds / raw_total) if raw_total > 0 else 1.0
        for dur in segment_durations:
            cum_sec.append(cum_sec[-1] + max(0.0, dur * scale))
    else:
        for d in edge_miles:
            frac = (d / total_miles) if total_miles > 0 else 0.0
            cum_sec.append(cum_sec[-1] + total_duration_seconds * frac)

    targets: list[float] = [0.0]
    if total_miles > 0:
        cur = float(interval_miles)
        while cur < total_miles - 1e-3:
            targets.append(cur)
            cur += float(interval_miles)
        targets.append(total_miles)

    seg_lengths = midpoint_segment_miles(targets)
    checkpoints: list[SampledCheckpoint] = []

    edge_idx = 0
    num_edges = len(edge_miles)
    for idx, target_mi in enumerate(targets):
        while edge_idx < num_edges - 1 and cum_miles[edge_idx + 1] < target_mi - 1e-9:
            edge_idx += 1

        seg_start = cum_miles[edge_idx]
        seg_end = cum_miles[edge_idx + 1]
        seg_span = seg_end - seg_start
        ratio = 0.0 if seg_span <= 1e-12 else max(0.0, min(1.0, (target_mi - seg_start) / seg_span))

        lon1, lat1 = coordinates[edge_idx][0], coordinates[edge_idx][1]
        lon2, lat2 = coordinates[edge_idx + 1][0], coordinates[edge_idx + 1][1]
        lon = lon1 + (lon2 - lon1) * ratio
        lat = lat1 + (lat2 - lat1) * ratio
        elapsed = cum_sec[edge_idx] + (cum_sec[edge_idx + 1] - cum_sec[edge_idx]) * ratio

        checkpoints.append(
            SampledCheckpoint(
                index=idx,
                lon=round(lon, 6),
                lat=round(lat, 6),
                mile_marker=round(target_mi, 2),
                segment_miles=seg_lengths[idx],
                elapsed_seconds=round(elapsed, 1),
                eta=departure_dt + timedelta(seconds=elapsed),
                is_origin=(idx == 0),
                is_destination=(idx == len(targets) - 1),
            )
        )

    return checkpoints, round(total_miles, 2)


def decode_polyline(encoded: str, precision: int = 6) -> list[list[float]]:
    """Decode Google/Valhalla encoded polyline into `[lon, lat]` coordinates."""
    factor = 10**precision
    idx = 0
    lat = 0
    lon = 0
    coords: list[list[float]] = []
    length = len(encoded)
    while idx < length:
        for is_lon in (False, True):
            shift = 0
            result = 0
            while True:
                b = ord(encoded[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lon:
                lon += delta
            else:
                lat += delta
        coords.append([round(lon / factor, 6), round(lat / factor, 6)])
    return coords


def has_backtrack_spur(
    coordinates: list[list[float]],
    min_loop_miles: float = 3.0,
    close_miles: float = 0.35,
) -> bool:
    """
    Detect dead-end spurs or U-turn loops where a route travels >= `min_loop_miles`
    and comes back within `close_miles` of an earlier point on the same route.
    """
    if len(coordinates) < 4:
        return False

    cum = [0.0]
    for i in range(len(coordinates) - 1):
        cum.append(
            cum[-1]
            + haversine_miles(
                coordinates[i][0],
                coordinates[i][1],
                coordinates[i + 1][0],
                coordinates[i + 1][1],
            )
        )
    if cum[-1] < min_loop_miles:
        return False

    max_pts = 180
    if len(coordinates) > max_pts:
        step = (len(coordinates) - 1) / (max_pts - 1)
        indices = [int(round(k * step)) for k in range(max_pts)]
    else:
        indices = list(range(len(coordinates)))

    sampled = [(coordinates[idx][0], coordinates[idx][1], cum[idx]) for idx in indices]
    for i in range(len(sampled)):
        lon_a, lat_a, mi_a = sampled[i]
        for j in range(i + 2, len(sampled)):
            lon_b, lat_b, mi_b = sampled[j]
            if mi_b - mi_a < min_loop_miles:
                continue
            if haversine_miles(lon_a, lat_a, lon_b, lat_b) <= close_miles:
                return True
    return False


def route_similarity(coords_a: list[list[float]], coords_b: list[list[float]]) -> float:
    """Rough corridor similarity (0..1) via 12 evenly spaced points to deduplicate routes."""
    if not coords_a or not coords_b:
        return 0.0
    samples = 12
    close_count = 0
    pts_b = [coords_b[int(i * (len(coords_b) - 1) / (samples - 1))] for i in range(samples)]
    for i in range(samples):
        pa = coords_a[int(i * (len(coords_a) - 1) / (samples - 1))]
        min_d = min(haversine_miles(pa[0], pa[1], pb[0], pb[1]) for pb in pts_b)
        if min_d <= 3.0:
            close_count += 1
    return close_count / samples
