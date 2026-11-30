from datetime import timedelta, timezone

from django.utils import timezone as dj_timezone
from rest_framework import serializers


class CoordinateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")
    lon = serializers.FloatField(min_value=-180.0, max_value=180.0)
    lat = serializers.FloatField(min_value=-90.0, max_value=90.0)


class AnalyzeRouteSerializer(serializers.Serializer):
    origin = CoordinateSerializer()
    destination = CoordinateSerializer()
    departure_time = serializers.DateTimeField()
    load_weight_lb = serializers.FloatField(min_value=0.0, max_value=200000.0)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)

    def validate_departure_time(self, value):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        now = dj_timezone.now()
        if dt < now - timedelta(hours=3):
            raise serializers.ValidationError(
                "Departure time cannot be more than 3 hours in the past."
            )
        if dt > now + timedelta(days=5):
            raise serializers.ValidationError(
                "Departure time must be within the next 5 days so 0-48h forecasts remain valid."
            )
        return dt

    def validate(self, attrs):
        orig = attrs["origin"]
        dest = attrs["destination"]
        if abs(orig["lon"] - dest["lon"]) < 1e-4 and abs(orig["lat"] - dest["lat"]) < 1e-4:
            raise serializers.ValidationError(
                "Origin and destination must be different locations."
            )
        return attrs
