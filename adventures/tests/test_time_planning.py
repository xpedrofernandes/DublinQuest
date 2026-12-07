"""Real PostGIS and guest APIs, with deterministic provider responses and no live calls."""
import json
import urllib.error
from unittest.mock import patch

from django.contrib.gis.geos import Point, MultiPolygon
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from adventures.models import Adventure
from adventures.time_planning import ISOCHRONE_URL, walking_area, TimePlanningUnavailable
from places.models import Place, Park


@override_settings(ORS_API_KEY='time-test-placeholder')
class TimePlanningTests(APITestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.token = self.client.get('/api/session/').data['csrfToken']
        self.origin = Point(-6.2578, 53.3444, srid=4326).transform(2157, clone=True)
        self.places = []
        for i, category in enumerate(['street_art', 'public_art', 'heritage', 'street_art', 'public_art', 'park']):
            park = Park.objects.create(name='Synthetic park', boundary=MultiPolygon(self.origin.buffer(1000))) if category == 'park' else None
            self.places.append(Place.objects.create(park=park,name=f'Time fixture {i}', category=category,
                point=Point(self.origin.x + 80 * (i+1), self.origin.y, srid=2157)))
        self.payload = {'lat':53.3444, 'lng':-6.2578, 'categories':['street_art','public_art','heritage'],
            'planning_mode':'time', 'time_budget_minutes':45, 'stop_count':4}
        self.calls = []
        self.duration = 600
        self.durations = []
        self.duration_by_count = {}
        self.bad_summary = None
        self.over_first = False
        self.bad_area = False
        self.empty_area = False
        patch('urllib.request.OpenerDirector.open', self.provider).start()
        self.addCleanup(patch.stopall)

    def provider(self, request, timeout):
        payload = json.loads(request.data)
        self.calls.append((request.full_url, payload))
        self.assertEqual(timeout, 6)
        self.assertEqual(request.headers['Authorization'], 'time-test-placeholder')
        if 'isochrones' in request.full_url:
            area = self.origin.buffer(1200)
            if self.empty_area:
                area = Point(self.origin.x+10000,self.origin.y,srid=2157).buffer(50)
            geometry = json.loads(area.transform(4326, clone=True).geojson)
            if self.bad_area:
                geometry = {'type':'Point','coordinates':[-6.25,53.34]}
            data = {'type':'FeatureCollection','features':[{'geometry':geometry}]}
        else:
            coords = payload['coordinates']
            duration = self.durations.pop(0) if self.durations else self.duration_by_count.get(len(coords)-1, self.duration)
            if isinstance(duration, Exception):
                raise duration
            if self.over_first and len(coords)>2:
                duration = 99999
            data = {'type':'FeatureCollection','features':[{'geometry':{'type':'LineString','coordinates':coords},
                'properties':{'summary':{'distance':800,'duration':self.bad_summary if self.bad_summary is not None else duration},
                    'way_points':list(range(len(coords)))}}]}
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return json.dumps(data).encode()
        return Response()

    def post(self, extra=None):
        return self.client.post('/api/adventures/', {**self.payload, **(extra or {})}, format='json', HTTP_X_CSRFTOKEN=self.token)

    def reset_limit(self):
        session=self.client.session
        session.pop('time_planning_requested_at',None)
        session.save()

    def test_supported_budgets_are_validated_for_whole_one_way_route(self):
        for minutes in (15,30,45,60):
            self.reset_limit()
            response=self.post({'time_budget_minutes':minutes,'categories':['street_art'],'stop_count':1})
            self.assertEqual(response.status_code,201,response.data)
            planning=response.data['planning']
            self.assertEqual(planning['total_s'],900)
            self.assertLessEqual(planning['total_s'],minutes*60)
            self.assertEqual(len(response.data['path']['coordinates']),2)
            self.assertIsNone(response.data['search_area'])
            self.assertEqual(Adventure.objects.get(pk=response.data['id']).path.srid,2157)

    def test_balanced_category_assumptions_and_diversity(self):
        for category, expected in [('street_art',180),('public_art',240),('heritage',480),('park',900)]:
            self.reset_limit()
            result=self.post({'categories':[category],'stop_count':1}).data
            self.assertEqual(result['planning']['visiting_s'],expected)
        self.reset_limit()
        result=self.post().data
        self.assertEqual({s['place']['properties']['category'] for s in result['stops']},set(self.payload['categories']))
        self.assertEqual(len({s['place']['id'] for s in result['stops']}),4)

    def test_bounded_reduction_uses_final_route_not_initial_estimate(self):
        self.over_first=True
        result=self.post()
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(len(result.data['stops']),1)
        self.assertEqual(result.data['planning']['walking_s'],600)
        self.assertEqual(result.data['planning']['reduced_by'],3)
        self.assertEqual(len(self.calls),4)

    def test_impossible_route_not_saved_and_bounded(self):
        self.duration=99999
        result=self.post()
        self.assertEqual(result.status_code,400)
        self.assertEqual(Adventure.objects.count(),0)
        self.assertLessEqual(len(self.calls),4)

    def test_no_candidates_or_insufficient_visit_time(self):
        self.empty_area=True
        self.assertEqual(self.post().status_code,400)
        self.assertEqual(len(self.calls),1)
        self.reset_limit()
        self.assertEqual(self.post({'time_budget_minutes':15,'categories':['park']}).status_code,400)
        self.assertEqual(Adventure.objects.count(),0)

    def test_invalid_isochrone_is_not_repaired_or_saved(self):
        self.bad_area=True
        self.assertEqual(self.post().status_code,503)
        self.assertFalse(Adventure.objects.exists())

    def test_missing_key_and_provider_failures_are_explicit_and_sanitized(self):
        with override_settings(ORS_API_KEY=''):
            self.assertEqual(self.post().status_code,503)
        for error in (TimeoutError(),urllib.error.HTTPError(ISOCHRONE_URL,429,'quota',{},None)):
            self.reset_limit()
            with patch('urllib.request.OpenerDirector.open',side_effect=error):
                response=self.post()
                self.assertEqual(response.status_code,503)
                self.assertNotIn('time-test-placeholder',str(response.data))
        self.assertFalse(Adventure.objects.exists())

    def test_invalid_walking_durations_and_unreachable_waypoints(self):
        for duration in (-1,0,float('nan'),float('inf'),True,'bad'):
            self.reset_limit(); self.bad_summary=duration
            self.assertEqual(self.post().status_code,503)
        self.reset_limit()
        with patch('adventures.time_planning.walking_route',return_value={'status':'unavailable'}):
            self.assertEqual(self.post().status_code,503)
        self.assertFalse(Adventure.objects.exists())

    def test_ownership_csrf_saved_progress_route_reuse_and_regeneration(self):
        self.assertEqual(APIClient(enforce_csrf_checks=True).post('/api/adventures/',self.payload,format='json').status_code,403)
        result=self.post().data
        url=f"/api/adventures/{result['id']}/"
        self.assertEqual(APIClient().get(url).status_code,404)
        self.assertEqual(self.client.get(url).data['planning'],result['planning'])
        before=len(self.calls)
        route=self.client.post(url+'walking-route/',{},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(route.status_code,200)
        self.assertEqual(route.data['duration_s'],600)
        self.assertEqual(len(self.calls),before)
        stop=result['stops'][0]
        updated=self.client.patch(url+f"stops/{stop['id']}/",{'visited':True},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(updated.data['progress']['visited'],1)
        self.reset_limit()
        self.assertEqual(self.client.post(url+'regenerate/',{},format='json',HTTP_X_CSRFTOKEN=self.token).status_code,400)
        regenerated=self.client.post(url+'regenerate/',{'confirm_reset':True,'time_budget_minutes':30},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(regenerated.status_code,200,regenerated.data)
        self.assertEqual(regenerated.data['planning']['time_budget_s'],1800)
        self.assertEqual(regenerated.data['progress']['visited'],0)
        distance=self.client.post(url+'regenerate/',{'planning_mode':'distance'},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(distance.status_code,200,distance.data)
        self.assertEqual(distance.data['planning'],{})
        self.assertIsNotNone(distance.data['search_area'])

    def test_validation_cooldown_determinism(self):
        for extra in ({'time_budget_minutes':True},{'time_budget_minutes':20},{'stop_count':11},{'lat':'nan'},{'planning_mode':'unknown'}):
            self.assertEqual(self.post(extra).status_code,400)
        first=self.post().data
        self.assertEqual(self.post().status_code,400)
        self.reset_limit(); second=self.post().data
        self.assertEqual([s['place']['id'] for s in first['stops']],[s['place']['id'] for s in second['stops']])
        self.assertEqual(first['planning']['pace'],'balanced')

    def test_crs_roundtrip_and_invalid_polygon(self):
        projected=walking_area(self.origin,900)
        self.assertEqual(projected.srid,2157)
        self.assertTrue(projected.covers(self.places[0].point))
        invalid={'type':'FeatureCollection','features':[{'geometry':{'type':'Polygon','coordinates':[[[0,0],[1,1],[0,1],[1,0],[0,0]]]}}]}
        with patch('adventures.time_planning.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=json.dumps(invalid).encode()
            with self.assertRaises(TimePlanningUnavailable): walking_area(self.origin,900)

    def test_staff_moved_place_invalidates_saved_estimate_without_new_provider_call(self):
        result=self.post().data
        place=Place.objects.get(pk=result['stops'][0]['place']['id'])
        place.point=Point(place.point.x+100,place.point.y,srid=2157)
        place.save()
        url=f"/api/adventures/{result['id']}/"
        restored=self.client.get(url).data
        self.assertTrue(restored['planning']['stale'])
        self.assertIsNone(restored['planning']['route'])
        before=len(self.calls)
        route=self.client.post(url+'walking-route/',{},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(route.data['status'],'unavailable')
        self.assertEqual(len(self.calls),before)

    def test_intermediate_count_is_validated_instead_of_accepting_short_core(self):
        self.duration_by_count={5:800,4:550,3:400,2:300,1:200}
        response=self.post({'time_budget_minutes':30,'stop_count':5})
        self.assertEqual(response.status_code,201,response.data)
        plan=response.data['planning']
        self.assertEqual(plan['selected_stops'],4)
        self.assertLessEqual(plan['total_s'],1800)
        self.assertEqual(plan['unused_s'],1800-plan['total_s'])
        self.assertLessEqual(plan['routing_attempts'],3)
        counts=[len(payload['coordinates'])-1 for url,payload in self.calls if 'directions' in url]
        self.assertIn(4,counts)

    def test_nearby_alternative_retains_count_and_diversity_and_improves_utilisation(self):
        self.durations=[600,1000]
        result=self.post()
        self.assertEqual(result.status_code,201,result.data)
        plan=result.data['planning']
        self.assertGreater(plan['total_s'],1800)
        self.assertLessEqual(plan['total_s'],2700)
        self.assertEqual(plan['selected_stops'],4)
        self.assertEqual(plan['routing_attempts'],2)
        self.assertEqual({s['place']['properties']['category'] for s in result.data['stops']},set(self.payload['categories']))
        self.assertEqual(plan['visiting_s'],sum(plan['visit_seconds'].values()))

    def test_no_better_combination_returns_original_with_unused_time(self):
        Place.objects.exclude(pk__in=[p.pk for p in self.places[:4]]).update(active=False)
        result=self.post()
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(result.data['planning']['total_s'],1800)
        self.assertEqual(result.data['planning']['unused_s'],900)
        self.assertEqual(result.data['planning']['routing_attempts'],1)

    def test_optional_improvement_failure_keeps_validated_route(self):
        self.durations=[600,TimeoutError()]
        result=self.post()
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(result.data['planning']['total_s'],1800)
        self.assertTrue(result.data['planning']['improvement_limited'])
        self.assertEqual(result.data['planning']['routing_attempts'],2)
        self.assertEqual(result.data['planning']['route']['duration_s'],600)

    def test_alternative_does_not_replace_preferred_count_with_longer_smaller_tour(self):
        self.durations=[600,99999,99999]
        result=self.post()
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(result.data['planning']['selected_stops'],4)
        self.assertEqual(result.data['planning']['total_s'],1800)
        self.assertLessEqual(len(self.calls),4)
