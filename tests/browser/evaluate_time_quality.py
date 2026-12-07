"""Read-only comparison on imported data; every provider measurement here is MOCKED.

Run inside a populated disposable Docker app:
python manage.py shell -c 'exec(open("tests/browser/evaluate_time_quality.py").read())'
The mock's distance/time assumptions are test fixtures, not a walking-time fallback.
"""
import io
import json
import time
from unittest.mock import patch
from django.conf import settings
from django.contrib.gis.geos import Point, LineString
from django.test import override_settings
from rest_framework.exceptions import ValidationError
from adventures.generation import generate_adventure
from adventures.time_planning import generate_time_adventure, walking_area
from adventures.routing import walking_route
from places.models import Place


def previous(start, categories, budget, count):
    """The e52a00b count/acceptance loop, retained only for comparison."""
    visits=settings.TIME_PLANNING_VISIT_SECONDS; buffer=settings.TIME_PLANNING_BUFFER_S
    area=walking_area(start,budget-buffer-min(visits[c] for c in categories))
    candidates=Place.objects.filter(point__coveredby=area)
    limit=count
    for attempt in range(3):
        generated=generate_adventure(start,categories,5000,limit,eligible_queryset=candidates)
        duration=sum(visits[s['place'].category] for s in generated['stops'])
        if duration+buffer<budget:
            route=walking_route(generated['path'],timeout=6)
            if route['duration_s']+duration+buffer<=budget:
                return {'total_s':route['duration_s']+duration+buffer,'selected_stops':len(generated['stops'])}
        if len(generated['stops'])==1:break
        limit=1 if attempt==1 else max(1,len(generated['stops'])//2)
    raise ValidationError('No fit in previous bounded search')


calls=[]
def provider(opener, request, *args, **kwargs):
    body=json.loads(request.data);calls.append(request.full_url)
    if 'isochrones' in request.full_url:
        start=Point(*body['locations'][0],srid=4326).transform(2157,clone=True)
        result={'type':'FeatureCollection','features':[{'geometry':json.loads(start.buffer(2500).transform(4326,clone=True).geojson)}]}
    else:
        coordinates=body['coordinates']
        line=LineString(coordinates,srid=4326).transform(2157,clone=True)
        distance=line.length*1.3  # Synthetic detour and speed, evaluation only.
        result={'type':'FeatureCollection','features':[{'geometry':{'type':'LineString','coordinates':coordinates},
            'properties':{'summary':{'distance':distance,'duration':distance/1.2},'way_points':list(range(len(coordinates)))}}]}
    return io.BytesIO(json.dumps(result).encode())


print('MOCKED ORS: real imported attractions; circular fixture isochrone; walking = projected length * 1.3 / 1.2 m/s.')
print('Start | Budget | Previous min/stops/used/requests/ms | Improved min/stops/used/requests/ms')
with override_settings(ORS_API_KEY='evaluation-fixture-placeholder'),patch('urllib.request.OpenerDirector.open',provider):
    for name,lng,lat,categories in [('Stephens',-6.2591666667,53.3380555556,['heritage','street_art']),('Trinity',-6.2577777778,53.3444444444,['heritage','public_art'])]:
        start=Point(lng,lat,srid=4326).transform(2157,clone=True)
        for minutes in (15,30,45,60):
            results=[]
            for method in (previous,generate_time_adventure):
                calls.clear();started=time.perf_counter()
                try:
                    result=method(start,categories,minutes*60,5)
                    plan=result.get('planning',result)
                    assert plan['total_s']<=minutes*60
                    results.append(f"{plan['total_s']/60:.1f}/{plan['selected_stops']}/{100*plan['total_s']/(minutes*60):.1f}%/{len(calls)}/{1000*(time.perf_counter()-started):.0f}")
                except ValidationError:
                    results.append(f'no fit/{len(calls)} requests')
                assert len(calls)<=4
            print(f'{name} | {minutes} | '+ ' | '.join(results))
