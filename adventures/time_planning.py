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
    # Build at most ten nearest/category-balanced counts locally; never enumerate tours.
    plans = []
    seen = set()
    for count in range(stop_count, 0, -1):
        try:
            generated = generate_adventure(start, categories, 5000, count, eligible_queryset=candidates)
        except ValidationError:
            continue
        identity = tuple(stop['place'].pk for stop in generated['stops'])
        visit_s = sum(visits[stop['place'].category] for stop in generated['stops'])
        if identity not in seen and visit_s + buffer_s < budget_s:
            plans.append((generated, visit_s))
            seen.add(identity)
    if not plans:
        raise ValidationError({'detail': 'No eligible itinerary has time for its visits and buffer. Try more time, other interests or Explore by Distance.'})

    def alternative_plans():
        # Two nearby substitutions per count, not arbitrary distant attractions.
        for original, _ in plans:
            stops = original['stops']
            if best is not None and len(stops) < len(best[0]['stops']):
                break
            for removed in (stops[-1], stops[0]):
                try:
                    changed = generate_adventure(start, categories, 5000, len(stops),
                        eligible_queryset=candidates.exclude(pk=removed['place'].pk))
                except ValidationError:
                    continue
                identity = tuple(stop['place'].pk for stop in changed['stops'])
                original_categories = {stop['place'].category for stop in stops}
                changed_categories = {stop['place'].category for stop in changed['stops']}
                visit_s = sum(visits[stop['place'].category] for stop in changed['stops'])
                if (identity not in seen and len(changed['stops']) == len(stops)
                        and changed_categories == original_categories
                        and changed['path'].length <= original['path'].length * 1.35 + 100
                        and visit_s + buffer_s < budget_s):
                    seen.add(identity)
                    yield changed, visit_s

    def identity(plan):
        return tuple(stop['place'].pk for stop in plan[0]['stops'])

    def rank(result):
        # Stop preference and category coverage outrank time utilisation.
        generated, visit_s, route = result
        return (len(generated['stops']), len({s['place'].category for s in generated['stops']}),
            route['duration_s'] + visit_s + buffer_s, -route['distance_m'])

    best = None
    checked = set()
    failed_counts = []
    alternatives = None
    current = plans[0]
    limited = False
    for attempt in range(MAX_DIRECTIONS):
        generated, visit_s = current
        checked.add(identity(current))
        route = walking_route(generated['path'], timeout=PROVIDER_TIMEOUT)
        if route['status'] != 'available':
            if best is None:
                raise TimePlanningUnavailable('A complete pedestrian route could not be validated. Try different interests/start, retry later or choose Explore by Distance.')
            # A failed optional improvement must not discard an already validated tour.
            limited = True
            break
        # validate route duration time
        total_s = route['duration_s'] + visit_s + buffer_s
        count = len(generated['stops'])
        acceptable_detour = (best is None or count != len(best[0]['stops'])
            or route['distance_m'] <= best[2]['distance_m'] * 1.35 + 100)
        if total_s <= budget_s and acceptable_detour:
            result = (generated, visit_s, route)
            if best is None or rank(result) > rank(best):
                best = result
            if len(best[0]['stops']) == stop_count and rank(best)[2] >= .8 * budget_s:
                break  # Soft quality target, not a feasibility requirement.
        elif total_s > budget_s:
            failed_counts.append(count)

        untested = [p for p in plans if identity(p) not in checked]
        if best is None:
            lower = [p for p in untested if len(p[0]['stops']) < count]
            # The previous full-route time guides screening only. Every chosen route
            # still needs its own Directions validation; this is not a time guarantee.
            plausible = [p for p in lower if p[1] + buffer_s + route['duration_s'] *
                p[0]['path'].length / generated['path'].length <= budget_s]
            if plausible:
                current = plausible[0]  # Largest intermediate count predicted to fit.
                continue
            if lower:
                current = min(lower, key=lambda p: (abs(len(p[0]['stops']) - max(1, count // 2)), -len(p[0]['stops'])))
                continue
        else:
            best_count = len(best[0]['stops'])
            higher = [p for p in untested if len(p[0]['stops']) > best_count]
            if higher:
                upper = min((n for n in failed_counts if n > best_count), default=stop_count+1)
                target = (best_count + upper + 1) // 2
                current = min(higher, key=lambda p: (abs(len(p[0]['stops'])-target), -len(p[0]['stops'])))
                continue
            if alternatives is None:
                alternatives = iter(alternative_plans())
            current = next((p for p in alternatives if len(p[0]['stops']) >= best_count), None)
            if current is not None:
                continue
        break

    if best is None:
        raise ValidationError({'time_budget_minutes': 'No itinerary fitted the complete walking + visits + buffer budget in the bounded search. Try more time, other interests or Explore by Distance.'})
    generated, visit_s, route = best
    total_s = route['duration_s'] + visit_s + buffer_s
    generated['search_area'] = None  # An isochrone is not a radius buffer.
    generated['planning'] = {
        'mode': 'time', 'time_budget_s': budget_s, 'pace': 'balanced',
        'walking_s': route['duration_s'], 'visiting_s': visit_s, 'buffer_s': buffer_s,
        'total_s': total_s, 'unused_s': budget_s - total_s,
        'utilisation_percent': round(100 * total_s / budget_s, 1),
        'routing_attempts': attempt + 1, 'improvement_limited': limited,
        'walking_distance_m': route['distance_m'],
        'selected_stops': len(generated['stops']), 'reduced_by': stop_count - len(generated['stops']),
        'visit_seconds': {str(s['place'].pk): visits[s['place'].category] for s in generated['stops']},
        'isochrone': json.loads(area.transform(4326, clone=True).geojson),
        'reachability_s': reach_s, 'route': route,
    }
    return generated
