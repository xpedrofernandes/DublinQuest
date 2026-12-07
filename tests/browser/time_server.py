"""Local-only ORS fixture server. Never use as a deployment entrypoint.

Run against a disposable dq_time_* database. Real application APIs/PostGIS are
used; only outbound provider responses are mocked, with no simulation API.
"""
import io
import json
import os
import sys
from unittest.mock import patch

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.insert(0, '/app')
import django
django.setup()
from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management import execute_from_command_line

if not settings.DATABASES['default']['NAME'].startswith('dq_time_'):
    raise SystemExit('Refusing to run fixtures against a non-test database.')
# runserver uses short-lived request threads; don't retain their test connections.
settings.DATABASES['default']['CONN_MAX_AGE'] = 0
settings.ORS_API_KEY = 'browser-fixture-placeholder'


def provider(opener, request, *args, **kwargs):
    payload = json.loads(request.data)
    if 'isochrones' in request.full_url:
        start = Point(*payload['locations'][0], srid=4326).transform(2157, clone=True)
        geometry = json.loads(start.buffer(2500).transform(4326, clone=True).geojson)
        result = {'type':'FeatureCollection','features':[{'geometry':geometry}]}
    elif 'directions' in request.full_url:
        coords = payload['coordinates']
        result = {'type':'FeatureCollection','features':[{'geometry':{'type':'LineString','coordinates':coords},
            'properties':{'summary':{'distance':1400,'duration':600},'way_points':list(range(len(coords)))}}]}
    else:
        raise RuntimeError('Unexpected outbound request in provider fixture.')
    return io.BytesIO(json.dumps(result).encode())


with patch('urllib.request.OpenerDirector.open', provider):
    execute_from_command_line(['manage.py','runserver','0.0.0.0:8000','--noreload','--nostatic'])
