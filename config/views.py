# Render the exploration page and expose a database-backed readiness endpoint.
import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe
from django.views.decorators.cache import cache_control

logger = logging.getLogger(__name__)


@require_safe
@cache_control(private=True, no_store=True)
def explore(request):
    return render(request, "explore.html", {"check_in_radius_m": settings.CHECK_IN_RADIUS_M,
        "check_in_max_accuracy_m": settings.CHECK_IN_MAX_ACCURACY_M})


@require_safe
def health(request):
    """Readiness checks database connectivity and the required spatial extension."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT PostGIS_Version()")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("Database readiness check failed")
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
