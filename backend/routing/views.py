import logging

from django.core.cache import cache
from django.db import connections
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.clients.geocoding_client import search_places
from routing.clients.http import UpstreamServiceError
from routing.serializers import AnalyzeRouteSerializer
from routing.services.analyzer import analyze_trip

logger = logging.getLogger(__name__)


class HealthCheckView(APIView):
    """Readiness probe verifying database and cache responsiveness."""

    throttle_classes = []

    def get(self, request):
        db_ok = True
        try:
            connections["default"].cursor().execute("SELECT 1")
        except Exception:
            db_ok = False

        cache_ok = True
        try:
            cache.set("_health_ping", "1", timeout=5)
            cache_ok = cache.get("_health_ping") == "1"
        except Exception:
            cache_ok = False

        healthy = db_ok and cache_ok
        return Response(
            {"status": "ok" if healthy else "degraded", "db": db_ok, "cache": cache_ok},
            status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class GeocodeView(APIView):
    """Autocomplete places for origin/destination inputs."""

    throttle_scope = "geocode"

    def get(self, request):
        query = (request.query_params.get("q") or "").strip()
        if len(query) < 2:
            return Response({"results": []})
        try:
            places = search_places(query, limit=5)
        except UpstreamServiceError as exc:
            logger.warning("Geocoding failed for query=%r: %s", query, exc)
            return Response(
                {"detail": "Geocoding service temporarily unavailable. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {"results": [{"label": p.label, "lon": p.lon, "lat": p.lat} for p in places]}
        )


class AnalyzeRoutesView(APIView):
    """Generate 3 routes, evaluate checkpoint weather/load risk, recommend best, and return 0-48h heatmap."""

    throttle_scope = "analyze"

    def post(self, request):
        serializer = AnalyzeRouteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        orig = data["origin"]
        dest = data["destination"]
        try:
            result = analyze_trip(
                origin=(orig["lon"], orig["lat"], orig.get("label") or "Origin"),
                destination=(dest["lon"], dest["lat"], dest.get("label") or "Destination"),
                departure_dt=data["departure_time"],
                load_weight_lb=float(data["load_weight_lb"]),
                interval_miles=int(data["interval_miles"]),
            )
        except UpstreamServiceError as exc:
            logger.warning("Route analysis upstream error: %s", exc)
            http_status = (
                status.HTTP_429_TOO_MANY_REQUESTS
                if exc.status_code == 429
                else status.HTTP_503_SERVICE_UNAVAILABLE
            )
            return Response({"detail": str(exc)}, status=http_status)
        return Response(result, status=status.HTTP_200_OK)
