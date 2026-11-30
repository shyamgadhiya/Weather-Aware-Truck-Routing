import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamServiceError, get_json

BATCH_SIZE = 75
CACHE_TTL_SECONDS = 1200  # 20 minutes
GRID_QUANT_DEG = 0.12  # ~8 mi spatial cell; halves Open-Meteo call weight across nearby points


@dataclass(frozen=True)
class WeatherSample:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float
    weather_code: int


def _wind_factor(unit: str) -> float:
    u = unit.lower()
    if u in {"km/h", "kmh"}:
        return 1.0 / 1.609344
    if u in {"m/s", "ms"}:
        return 2.236936
    if u in {"kn", "knots"}:
        return 1.150779
    return 1.0


def _precip_factor(unit: str) -> float:
    u = unit.lower()
    if u == "mm":
        return 1.0 / 25.4
    if u == "cm":
        return 1.0 / 2.54
    return 1.0


def _parse_location_payload(item: dict) -> dict[str, WeatherSample]:
    hourly = item.get("hourly") or {}
    units = item.get("hourly_units") or {}
    times = hourly.get("time") or []
    winds = hourly.get("wind_speed_10m") or []
    rains = hourly.get("rain") or []
    snows = hourly.get("snowfall") or []
    codes = hourly.get("weather_code") or []

    w_fac = _wind_factor(units.get("wind_speed_10m", "mp/h"))
    r_fac = _precip_factor(units.get("rain", "inch"))
    s_fac = _precip_factor(units.get("snowfall", "cm"))

    series: dict[str, WeatherSample] = {}
    for idx, ts in enumerate(times):
        wind = float(winds[idx] or 0.0) * w_fac if idx < len(winds) else 0.0
        rain = float(rains[idx] or 0.0) * r_fac if idx < len(rains) else 0.0
        snow = float(snows[idx] or 0.0) * s_fac if idx < len(snows) else 0.0
        code = int(codes[idx] or 0) if idx < len(codes) else 0
        # Open-Meteo returns ISO strings without trailing 'Z' when timezone=UTC
        norm_ts = ts if ts.endswith("Z") else f"{ts}Z"
        series[norm_ts] = WeatherSample(
            wind_mph=round(max(0.0, wind), 2),
            rain_in_hr=round(max(0.0, rain), 3),
            snow_in_hr=round(max(0.0, snow), 3),
            weather_code=code,
        )
    return series


def _quantize_coord(lon: float, lat: float) -> tuple[float, float]:
    return (
        round(round(lon / GRID_QUANT_DEG) * GRID_QUANT_DEG, 3),
        round(round(lat / GRID_QUANT_DEG) * GRID_QUANT_DEG, 3),
    )


def _coord_cache_key(lat: float, lon: float, forecast_days: int) -> str:
    return f"wx:{lat:.3f}:{lon:.3f}:{forecast_days}"


def fetch_hourly_weather_batch(
    coords: list[tuple[float, float]], forecast_days: int = 7
) -> list[dict[str, WeatherSample]]:
    """
    Fetch hourly weather series (UTC ISO -> WeatherSample) for `(lon, lat)` coords,
    using ~5.5 mi spatial deduplication, Open-Meteo batching, and 20-minute caching.
    """
    if not coords:
        return []

    results: list[dict[str, WeatherSample] | None] = [None] * len(coords)
    unique_missing: dict[tuple[float, float], list[int]] = {}

    for idx, (lon, lat) in enumerate(coords):
        q_lon, q_lat = _quantize_coord(lon, lat)
        key = _coord_cache_key(q_lat, q_lon, forecast_days)
        cached = cache.get(key)
        if cached is not None:
            results[idx] = cached
        else:
            unique_missing.setdefault((q_lon, q_lat), []).append(idx)

    missing_coords = list(unique_missing.keys())
    chunks = [missing_coords[i : i + BATCH_SIZE] for i in range(0, len(missing_coords), BATCH_SIZE)]

    def _fetch_chunk(chunk: list[tuple[float, float]]) -> list[tuple[tuple[float, float], dict[str, WeatherSample]]]:
        params = {
            "latitude": ",".join(f"{lat:.3f}" for _, lat in chunk),
            "longitude": ",".join(f"{lon:.3f}" for lon, _ in chunk),
            "hourly": "wind_speed_10m,rain,snowfall,weather_code",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
            "forecast_days": forecast_days,
        }
        try:
            data = get_json(f"{settings.OPEN_METEO_BASE_URL}/v1/forecast", params=params)
        except UpstreamServiceError as exc:
            if exc.status_code == 429:
                time.sleep(0.6)
                data = get_json(f"{settings.OPEN_METEO_BASE_URL}/v1/forecast", params=params)
            else:
                raise
        items = [data] if isinstance(data, dict) else data
        if not isinstance(items, list) or len(items) != len(chunk):
            raise UpstreamServiceError("Unexpected weather response shape from Open-Meteo")
        return [(coord, _parse_location_payload(item)) for coord, item in zip(chunk, items)]

    if len(chunks) == 1:
        chunk_results = [_fetch_chunk(chunks[0])]
    elif len(chunks) > 1:
        with ThreadPoolExecutor(max_workers=2) as pool:
            chunk_results = list(pool.map(_fetch_chunk, chunks))
    else:
        chunk_results = []

    for pairs in chunk_results:
        for (lon_r, lat_r), series in pairs:
            cache.set(_coord_cache_key(lat_r, lon_r, forecast_days), series, timeout=CACHE_TTL_SECONDS)
            for orig_idx in unique_missing[(lon_r, lat_r)]:
                results[orig_idx] = series

    return [r or {} for r in results]


def interpolate_weather_at(
    series: dict[str, WeatherSample], target_dt: datetime
) -> WeatherSample:
    """Linearly interpolate hourly Open-Meteo samples to exact checkpoint ETA."""
    utc_dt = target_dt.astimezone(timezone.utc)
    floor_dt = utc_dt.replace(minute=0, second=0, microsecond=0)
    ceil_dt = floor_dt + timedelta(hours=1)
    alpha = (utc_dt - floor_dt).total_seconds() / 3600.0

    k0 = floor_dt.strftime("%Y-%m-%dT%H:00Z")
    k1 = ceil_dt.strftime("%Y-%m-%dT%H:00Z")
    s0 = series.get(k0)
    s1 = series.get(k1)

    if s0 and s1:
        return WeatherSample(
            wind_mph=round(s0.wind_mph + (s1.wind_mph - s0.wind_mph) * alpha, 1),
            rain_in_hr=round(s0.rain_in_hr + (s1.rain_in_hr - s0.rain_in_hr) * alpha, 3),
            snow_in_hr=round(s0.snow_in_hr + (s1.snow_in_hr - s0.snow_in_hr) * alpha, 3),
            weather_code=s0.weather_code if alpha < 0.5 else s1.weather_code,
        )
    if s0:
        return s0
    if s1:
        return s1
    if series:
        # Clamp to closest available hour if ETA is slightly beyond forecast edge
        first_key = min(series.keys())
        last_key = max(series.keys())
        return series[first_key] if k0 < first_key else series[last_key]
    return WeatherSample(wind_mph=0.0, rain_in_hr=0.0, snow_in_hr=0.0, weather_code=0)
