import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamServiceError, get_json

BATCH_SIZE = 75
CACHE_TTL_SECONDS = 1200  # 20 minutes
GRID_QUANT_DEG = 0.08  # ~5.5 mi spatial cell; eliminates redundant Open-Meteo bursts
METNO_QUANT_DEG = 0.25  # ~17 mi cell for per-point fallback to keep latency fast
METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
METNO_HEADERS = {"User-Agent": "WeatherAwareTruckRouting/1.0 github.com/shyamgadhiya/Weather-Aware-Truck-Routing"}
OPEN_METEO_COOLDOWN_KEY = "wx:open_meteo_limited"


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


def _quantize_coord(lon: float, lat: float, step: float = GRID_QUANT_DEG) -> tuple[float, float]:
    return (
        round(round(lon / step) * step, 3),
        round(round(lat / step) * step, 3),
    )


def _metno_weather_code(symbol: str) -> int:
    s = symbol.lower()
    if "thunder" in s:
        return 95
    if "heavysnow" in s:
        return 75
    if "lightsnow" in s:
        return 71
    if "snow" in s:
        return 73
    if "sleet" in s:
        return 68
    if "heavyrain" in s:
        return 65
    if "lightrain" in s:
        return 61
    if "rain" in s:
        return 63
    if "fog" in s:
        return 45
    if "cloudy" in s:
        return 3
    if "partlycloudy" in s:
        return 2
    if "fair" in s:
        return 1
    return 0


def _parse_metno_payload(payload: dict) -> dict[str, WeatherSample]:
    timeseries = (payload.get("properties") or {}).get("timeseries") or []
    series: dict[str, WeatherSample] = {}
    for entry in timeseries:
        ts = entry.get("time") or ""
        if not ts:
            continue
        # Normalize "2026-11-30T11:00:00Z" -> "2026-11-30T11:00Z" to match Open-Meteo keys
        norm_ts = f"{ts[:16]}Z" if len(ts) >= 16 else ts
        data = entry.get("data") or {}
        instant = (data.get("instant") or {}).get("details") or {}
        wind_mph = float(instant.get("wind_speed") or 0.0) * 2.236936
        temp_c = instant.get("air_temperature")

        next_1h = data.get("next_1_hours") or {}
        next_6h = data.get("next_6_hours") or {}
        if next_1h:
            precip_mm = float((next_1h.get("details") or {}).get("precipitation_amount") or 0.0)
            symbol = (next_1h.get("summary") or {}).get("symbol_code") or ""
        elif next_6h:
            precip_mm = float((next_6h.get("details") or {}).get("precipitation_amount") or 0.0) / 6.0
            symbol = (next_6h.get("summary") or {}).get("symbol_code") or ""
        else:
            precip_mm = 0.0
            symbol = ""

        precip_in = max(0.0, precip_mm / 25.4)
        is_snow = "snow" in symbol.lower() or "sleet" in symbol.lower() or (
            temp_c is not None and float(temp_c) <= 0.5 and precip_in > 0
        )
        rain_in_hr = 0.0 if is_snow else precip_in
        # Liquid-equivalent precipitation -> ~10:1 snow depth ratio in inches/hr
        snow_in_hr = (precip_in * 10.0) if is_snow else 0.0

        series[norm_ts] = WeatherSample(
            wind_mph=round(max(0.0, wind_mph), 2),
            rain_in_hr=round(rain_in_hr, 3),
            snow_in_hr=round(snow_in_hr, 3),
            weather_code=_metno_weather_code(symbol),
        )
    return series


def _fetch_metno_fallback(missing_coords: list[tuple[float, float]]) -> dict[tuple[float, float], dict[str, WeatherSample]]:
    """Fallback to MET Norway locationforecast/2.0 when Open-Meteo is rate-limited on shared cloud IPs."""
    coarse_groups: dict[tuple[float, float], list[tuple[float, float]]] = {}
    for lon, lat in missing_coords:
        coarse = _quantize_coord(lon, lat, METNO_QUANT_DEG)
        coarse_groups.setdefault(coarse, []).append((lon, lat))

    def _fetch_one(coarse: tuple[float, float]) -> tuple[tuple[float, float], dict[str, WeatherSample]]:
        c_lon, c_lat = coarse
        payload = get_json(METNO_URL, params={"lat": f"{c_lat:.3f}", "lon": f"{c_lon:.3f}"}, headers=METNO_HEADERS)
        if not isinstance(payload, dict):
            raise UpstreamServiceError("Unexpected response shape from api.met.no")
        return coarse, _parse_metno_payload(payload)

    coarse_keys = list(coarse_groups.keys())
    with ThreadPoolExecutor(max_workers=min(6, len(coarse_keys) or 1)) as pool:
        fetched = list(pool.map(_fetch_one, coarse_keys))

    mapped: dict[tuple[float, float], dict[str, WeatherSample]] = {}
    for coarse, series in fetched:
        for orig_coord in coarse_groups[coarse]:
            mapped[orig_coord] = series
    return mapped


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
    if not missing_coords:
        return [r or {} for r in results]

    def _fetch_open_meteo_all() -> list[tuple[tuple[float, float], dict[str, WeatherSample]]]:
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
                if exc.status_code == 429 and "daily" not in str(exc).lower():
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
        else:
            with ThreadPoolExecutor(max_workers=2) as pool:
                chunk_results = list(pool.map(_fetch_chunk, chunks))
        return [pair for pairs in chunk_results for pair in pairs]

    fetched_map: dict[tuple[float, float], dict[str, WeatherSample]]
    if cache.get(OPEN_METEO_COOLDOWN_KEY):
        fetched_map = _fetch_metno_fallback(missing_coords)
    else:
        try:
            fetched_map = dict(_fetch_open_meteo_all())
        except UpstreamServiceError as exc:
            if exc.status_code == 429:
                # Shared cloud NAT IPs often hit Open-Meteo's daily IP quota; switch to MET Norway
                cache.set(OPEN_METEO_COOLDOWN_KEY, True, timeout=900)
                fetched_map = _fetch_metno_fallback(missing_coords)
            else:
                raise

    for (lon_r, lat_r), series in fetched_map.items():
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
