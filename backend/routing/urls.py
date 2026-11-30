from django.urls import path

from routing.views import AnalyzeRoutesView, GeocodeView, HealthCheckView

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
    path("routes/analyze/", AnalyzeRoutesView.as_view(), name="analyze-routes"),
]
