# Combine page views, REST resources, authentication and API documentation routes.
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from adventures.views import AdventureViewSet
from places.views import ParkViewSet, PlaceViewSet

from .views import explore, health
from . import pwa

# Generate standard collection/detail routes plus each viewset's custom actions.
router = DefaultRouter()
router.register("places", PlaceViewSet)
router.register("parks", ParkViewSet)
router.register("adventures", AdventureViewSet, basename="adventure")

urlpatterns = [
    path("", explore, name="explore"),
    path("manifest.webmanifest", pwa.manifest, name="pwa-manifest"),
    path("service-worker.js", pwa.service_worker, name="pwa-worker"),
    path("offline/", pwa.offline, name="pwa-offline"),
    path("api/", include("adventures.urls")),
    path("api/", include("places.urls")),
    path("api/", include(router.urls)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api-auth/", include("rest_framework.urls")),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
]
