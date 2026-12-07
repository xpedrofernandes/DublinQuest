"""Serve public PWA metadata and a root-scoped worker without touching sessions."""
import hashlib
import json

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

# Only these public files may enter Cache Storage. Never discover URLs from APIs.
PUBLIC_FILES = (
    "vendor/bootstrap/bootstrap.min.css",
    "vendor/leaflet/leaflet.css",
    "vendor/leaflet/leaflet.js",
    "vendor/leaflet/images/layers.png",
    "vendor/leaflet/images/layers-2x.png",
    "vendor/leaflet/images/marker-icon.png",
    "css/explore.css",
    "js/explore.js",
    "js/live.js",
    "js/pwa.js",
    "icons/icon-192.png",
    "icons/icon-512.png",
    "icons/maskable-512.png",
    "icons/apple-touch-icon.png",
)


@require_safe
@cache_control(public=True, max_age=0, must_revalidate=True)
def manifest(request):
    return JsonResponse({
        "id": "/", "name": "DublinQuest — Explore Dublin Your Way",
        "short_name": "DublinQuest",
        "description": "Discover Dublin through personalised walking quests.",
        "lang": "en-IE", "start_url": "/", "scope": "/", "display": "standalone",
        "theme_color": "#123f32", "background_color": "#f8f4eb",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("icons/maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, content_type="application/manifest+json")


@require_safe
@cache_control(public=True, max_age=0, must_revalidate=True)
def offline(request):
    # This page is identical for every visitor: no user, token or quest context.
    return render(request, "offline.html")


@require_safe
@cache_control(no_cache=True, max_age=0, must_revalidate=True)
def service_worker(request):
    assets = [static(path) for path in PUBLIC_FILES] + ["/offline/"]
    # WhiteNoise's hashed URLs change when assets change. Include both templates
    # too, so releases refresh the offline page/worker without manual version bumps.
    source = json.dumps(assets) + "".join(
        (settings.BASE_DIR / "templates" / name).read_text()
        for name in ("service-worker.js", "offline.html")
    )
    version = hashlib.sha256(source.encode()).hexdigest()[:16]
    response = render(request, "service-worker.js", {
        "assets_json": json.dumps(assets), "version": version,
    }, content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response
