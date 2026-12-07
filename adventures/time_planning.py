"""Bounded time planning: an isochrone discovers candidates; Directions validates the tour."""
import json
import math
import urllib.request

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry
from rest_framework.exceptions import APIException, ValidationError

from places.models import Place
from .generation import generate_adventure
from .routing import NoRedirect, walking_route

ISOCHRONE_URL = 'https://api.heigit.org/openrouteservice/v2/isochrones/foot-walking'
# Short visits are planning assumptions, not measured behaviour. Balanced pace only.
MAX_DIRECTIONS = 3
PROVIDER_TIMEOUT = 6


class TimePlanningUnavailable(APIException):
    status_code = 503
    default_detail = 'Time planning could not be validated. Try again later or choose Explore by Distance.'
    default_code = 'time_planning_unavailable'


def walking_area(start, seconds):
    """Accept only a valid WGS84 polygon from the fixed provider, never raw metadata."""
    key = settings.ORS_API_KEY.strip()
    if not key:
        raise TimePlanningUnavailable('Time planning needs a configured ORS key. Choose Explore by Distance instead.')
    geographic = start.transform(4326, clone=True)
    payload = {'locations': [list(geographic.coords)], 'range': [seconds], 'range_type': 'time', 'location_type': 'start'}
    request = urllib.request.Request(ISOCHRONE_URL, data=json.dumps(payload).encode(), method='POST', headers={
        'Authorization': key, 'Content-Type': 'application/json', 'Accept': 'application/geo+json',
        'User-Agent': 'DublinQuest/1.0 (university exploration application)'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=PROVIDER_TIMEOUT) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000 or key.encode() in raw:
            raise ValueError('Rejected response')
        data = json.loads(raw)
        if data['type'] != 'FeatureCollection' or len(data['features']) != 1:
            raise ValueError('Expected one reachability area')
        geometry = data['features'][0]['geometry']
        if geometry['type'] not in ('Polygon', 'MultiPolygon'):
            raise ValueError('Expected polygon')
        area = GEOSGeometry(json.dumps(geometry), srid=4326)
        if area.empty or not area.valid or area.area <= 0 or area.num_coords > 100000:
            raise ValueError('Invalid reachability area')
        xmin, ymin, xmax, ymax = area.extent
        if not all(math.isfinite(n) for n in area.extent) or not (-180 <= xmin <= xmax <= 180 and -90 <= ymin <= ymax <= 90):
            raise ValueError('Invalid coordinates')
        return area.transform(2157, clone=True)
    except Exception:
        # Never relay provider errors, request headers, credentials or response metadata.
        raise TimePlanningUnavailable('Walking reachability is unavailable (service, access, quota or invalid response). Choose Explore by Distance or retry later.') from None


def generate_time_adventure(start, categories, budget_s, stop_count):
    buffer_s = settings.TIME_PLANNING_BUFFER_S
    visits = settings.TIME_PLANNING_VISIT_SECONDS
    reach_s = budget_s - buffer_s - min(visits[c] for c in categories)
    if reach_s <= 0:
        raise ValidationError({'time_budget_minutes': 'Not enough time for a visit and planning buffer.'})
    area = walking_area(start, reach_s)
    # The existing Point GiST index supports coveredby; retain active/category rules.
    candidates = Place.objects.filter(point__coveredby=area)
    limit = stop_count
    for attempt in range(MAX_DIRECTIONS):
        try:
            generated = generate_adventure(start, categories, 5000, limit, eligible_queryset=candidates)
        except ValidationError:
            raise ValidationError({'detail': 'No distinct eligible attractions were found in the reachable area (within the 5 km candidate cap). Try other interests, more time or Explore by Distance.'}) from None
        stops = generated['stops']
        visit_s = sum(visits[stop['place'].category] for stop in stops)
        route = None
        if visit_s + buffer_s < budget_s:
            route = walking_route(generated['path'], timeout=PROVIDER_TIMEOUT)
            if route['status'] != 'available':
                raise TimePlanningUnavailable('A complete pedestrian route could not be validated. Try different interests/start, retry later or choose Explore by Distance.')
            total_s = route['duration_s'] + visit_s + buffer_s
            if total_s <= budget_s:
                generated['search_area'] = None  # An isochrone is not a radius buffer.
                generated['planning'] = {
                    'mode': 'time', 'time_budget_s': budget_s, 'pace': 'balanced',
                    'walking_s': route['duration_s'], 'visiting_s': visit_s, 'buffer_s': buffer_s,
                    'total_s': total_s, 'walking_distance_m': route['distance_m'],
                    'selected_stops': len(stops), 'reduced_by': stop_count - len(stops),
                    'visit_seconds': {str(s['place'].pk): visits[s['place'].category] for s in stops},
                    'isochrone': json.loads(area.transform(4326, clone=True).geojson),
                    'reachability_s': reach_s, 'route': route,
                }
                return generated
        if len(stops) == 1:
            break
        # At most three Directions calls: requested, half, then one. No combinatorial search.
        limit = 1 if attempt == MAX_DIRECTIONS - 2 else max(1, len(stops) // 2)
    raise ValidationError({'time_budget_minutes': 'No itinerary fitted the complete walking + visits + buffer budget in the bounded search. Try more time, other interests or Explore by Distance.'})
