"""Exercise reported GPS checks against real PostGIS in the isolated test database."""
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from rest_framework.test import APIClient, APITestCase

from adventures.models import Adventure, AdventureStop
from places.models import Place


@override_settings(CHECK_IN_RADIUS_M=50, CHECK_IN_MAX_ACCURACY_M=25)
class CheckInTests(APITestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.token = self.client.get('/api/session/').data['csrfToken']
        origin = Point(-6.26, 53.35, srid=4326)
        origin.transform(2157)
        self.place = Place.objects.create(name='Synthetic GPS destination', category='heritage',
            source_key='gps-one', point=Point(origin.x + 100, origin.y, srid=2157))
        Place.objects.create(name='Synthetic second', category='heritage', source_key='gps-two',
            point=Point(origin.x + 200, origin.y, srid=2157))
        quest = self.client.post('/api/adventures/', {'lat':53.35, 'lng':-6.26,
            'categories':['heritage'], 'stop_count':2}, format='json', HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(quest.status_code, 201, quest.data)
        self.quest = quest.data
        self.base = f"/api/adventures/{self.quest['id']}/"
        self.stop = self.quest['stops'][0]
        self.url = self.base + f"stops/{self.stop['id']}/check-in/"

    def fix(self, offset=0, accuracy=5):
        point = Point(self.place.point.x + offset, self.place.point.y, srid=2157)
        point.transform(4326)
        return {'lat':point.y, 'lng':point.x, 'accuracy_m':accuracy}

    def post(self, payload=None):
        return self.client.post(self.url, self.fix() if payload is None else payload,
            format='json', HTTP_X_CSRFTOKEN=self.token)

    def test_postgis_distance_and_persistence_without_geometry_changes(self):
        original = Adventure.objects.get(pk=self.quest['id'])
        path = bytes(original.path.ewkb)
        with CaptureQueriesContext(connection) as queries:
            response = self.post(self.fix(10))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(any('ST_Distance' in query['sql'] for query in queries))
        self.assertAlmostEqual(response.data['check_in']['distance_m'], 10, places=2)
        self.assertTrue(response.data['check_in']['recorded'])
        self.assertEqual(response.data['adventure']['progress']['visited'], 1)
        reconnect = APIClient(); reconnect.cookies = self.client.cookies
        self.assertEqual(reconnect.get(self.base).data['progress']['visited'], 1)
        original.refresh_from_db()
        self.assertEqual(bytes(original.path.ewkb), path)
        self.assertEqual(AdventureStop.objects.count(), 2)
        self.assertIn('no-store', response['Cache-Control'])

    def test_boundary_uncertainty_and_outside_radius(self):
        for offset, accuracy, expected in [(60,5,400),(40,15,400),(45,5,200)]:
            with self.subTest(offset=offset,accuracy=accuracy):
                response = self.post(self.fix(offset, accuracy))
                self.assertEqual(response.status_code, expected, response.data)
                if expected == 400:
                    self.assertEqual(response.data['code'], 'outside_check_in_radius')
                    self.assertEqual(self.client.get(self.base).data['progress']['visited'], 0)

    def test_poor_accuracy_and_invalid_input_do_not_change_progress(self):
        invalid = [{'accuracy_m':26},{'accuracy_m':-1},{'lat':91},{'lng':181},
            {'lat':'nan'},{'accuracy_m':'inf'},{'lng':True},{'accuracy_m':False},
            {'visited':True}]
        for change in invalid:
            with self.subTest(change=change):
                self.assertEqual(self.post({**self.fix(),**change}).status_code, 400)
        for data in ({}, [], 'invalid'):
            self.assertEqual(self.post(data).status_code, 400)
        self.assertFalse(AdventureStop.objects.filter(visited_at__isnull=False).exists())

    def test_duplicate_and_manual_visits_keep_original_timestamp(self):
        first = self.post().data['adventure']['stops'][0]['visited_at']
        repeat = self.post()
        self.assertFalse(repeat.data['check_in']['recorded'])
        self.assertEqual(repeat.data['adventure']['stops'][0]['visited_at'], first)
        manual_url = self.base + f"stops/{self.stop['id']}/"
        undo = self.client.patch(manual_url, {'visited':False}, format='json', HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(undo.data['progress']['visited'], 0)
        manual = self.client.patch(manual_url, {'visited':True}, format='json', HTTP_X_CSRFTOKEN=self.token)
        repeat = self.post()
        self.assertFalse(repeat.data['check_in']['recorded'])
        self.assertEqual(repeat.data['adventure']['stops'][0]['visited_at'], manual.data['stops'][0]['visited_at'])

    def test_csrf_ownership_and_wrong_stop_are_protected(self):
        self.assertEqual(self.client.post(self.url,self.fix(),format='json').status_code,403)
        other = APIClient(enforce_csrf_checks=True)
        token = other.get('/api/session/').data['csrfToken']
        self.assertEqual(other.post(self.url,self.fix(),format='json',HTTP_X_CSRFTOKEN=token).status_code,404)
        self.assertEqual(self.client.post(self.url,self.fix(),format='json',HTTP_X_CSRFTOKEN=self.token,
            HTTP_ORIGIN='https://other.example').status_code,403)
        self.assertEqual(self.client.post(self.base+'stops/999999/check-in/', self.fix(),
            format='json',HTTP_X_CSRFTOKEN=self.token).status_code,404)
        self.assertEqual(self.client.get(self.url).status_code,405)

    @override_settings(CHECK_IN_RADIUS_M=20, CHECK_IN_MAX_ACCURACY_M=10)
    def test_configurable_radius_and_out_of_order_completion(self):
        self.assertEqual(self.post(self.fix(20,5)).status_code,400)
        second = self.quest['stops'][1]
        lng,lat = second['place']['geometry']['coordinates']
        response = self.client.post(self.base+f"stops/{second['id']}/check-in/",
            {'lat':lat,'lng':lng,'accuracy_m':5},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['adventure']['progress']['visited'],1)
        self.assertFalse(response.data['adventure']['stops'][0]['visited'])
        self.assertTrue(self.post().data['adventure']['progress']['complete'])

    def test_geometry_uses_current_attraction_not_saved_or_snapped_route(self):
        self.place.point = Point(self.place.point.x + 100, self.place.point.y, srid=2157)
        old_fix = {'lng':self.stop['place']['geometry']['coordinates'][0],
            'lat':self.stop['place']['geometry']['coordinates'][1], 'accuracy_m':5}
        self.place.save()
        self.assertEqual(self.post(old_fix).status_code,400)
        self.assertEqual(self.post(self.fix()).status_code,200)

    def test_regeneration_rejects_obsolete_stop_ids(self):
        response = self.client.post(self.base+'regenerate/',{},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.post().status_code,404)
