import hashlib
import logging
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamServiceError, get_json

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GeoPlace:
    label: str
    lon: float
    lat: float


def _geocode_mapbox(query: str, limit: int, token: str) -> list[GeoPlace]:
    data = get_json(
        f"https://api.mapbox.com/geocoding/v5/mapbox.places/{query}.json",
        params={"access_token": token, "limit": limit, "types": "place,address,locality,postcode"},
    )
    places: list[GeoPlace] = []
    for feat in data.get("features", []):
        center = feat.get("center") or []
        if len(center) == 2:
            places.append(
                GeoPlace(
                    label=feat.get("place_name") or query,
                    lon=round(float(center[0]), 6),
                    lat=round(float(center[1]), 6),
                )
            )
    return places


def _geocode_photon(query: str, limit: int) -> list[GeoPlace]:
    data = get_json(
        f"{settings.PHOTON_BASE_URL}/api/",
        params={"q": query, "limit": limit, "lang": "en"},
    )
    places: list[GeoPlace] = []
    for feat in data.get("features", []):
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        props = feat.get("properties") or {}
        if len(coords) != 2:
            continue
        parts = [
            props.get("name"),
            props.get("city") or props.get("town") or props.get("village"),
            props.get("state"),
            props.get("country"),
        ]
        seen: set[str] = set()
        label_parts = []
        for p in parts:
            if p and p not in seen:
                seen.add(p)
                label_parts.append(str(p))
        label = ", ".join(label_parts) if label_parts else query
        places.append(
            GeoPlace(label=label, lon=round(float(coords[0]), 6), lat=round(float(coords[1]), 6))
        )
    return places


def _geocode_open_meteo(query: str, limit: int) -> list[GeoPlace]:
    data = get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": query, "count": limit, "language": "en", "format": "json"},
    )
    places: list[GeoPlace] = []
    for item in data.get("results") or []:
        parts = [item.get("name"), item.get("admin1"), item.get("country")]
        seen: set[str] = set()
        label_parts = [str(p) for p in parts if p and not (p in seen or seen.add(p))]
        places.append(
            GeoPlace(
                label=", ".join(label_parts) or query,
                lon=round(float(item["longitude"]), 6),
                lat=round(float(item["latitude"]), 6),
            )
        )
    return places


def search_places(query: str, limit: int = 5) -> list[GeoPlace]:
    """
    Geocode a place query using Mapbox (if token set) or Photon with Open-Meteo fallback,
    cached for 24h.
    """
    cleaned = query.strip()
    if len(cleaned) < 2:
        return []

    cache_key = "geo:" + hashlib.sha256(f"{cleaned.lower()}:{limit}".encode()).hexdigest()[:24]
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    results: list[GeoPlace] = []
    token = settings.MAPBOX_ACCESS_TOKEN
    if token:
        try:
            results = _geocode_mapbox(cleaned, limit, token)
        except UpstreamServiceError as exc:
            logger.warning("Mapbox geocoding failed (%s); falling back to Open-Meteo", exc)

    if not results:
        try:
            results = _geocode_photon(cleaned, limit)
        except UpstreamServiceError as exc:
            logger.warning("Photon geocoding failed (%s); falling back to Open-Meteo", exc)

    if not results:
        results = _geocode_open_meteo(cleaned, limit)

    cache.set(cache_key, results, timeout=86400)
    return results
