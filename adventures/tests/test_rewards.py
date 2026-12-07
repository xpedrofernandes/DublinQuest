"""Verify permanent guest rewards using real PostGIS check-ins, never client-supplied XP."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models.deletion import ProtectedError
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from adventures.models import AchievementUnlock, AdventureStop, GPSDiscovery, GuestRewards
from places.models import Place


class RewardFixtures:
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.token = self.client.get('/api/session/').data['csrfToken']
        origin = Point(-6.26, 53.35, srid=4326); origin.transform(2157)
        for index in range(15):
            category = 'public_art' if index < 5 else 'heritage' if index < 10 else 'street_art'
            Place.objects.create(name=f'Synthetic reward {index}', source_key=f'reward-{index}',
                category=category, point=Point(origin.x+100+index*50,origin.y,srid=2157))

    def create(self, category='public_art', stops=5):
        response = self.client.post('/api/adventures/', {'lat':53.35,'lng':-6.26,
            'categories':[category],'stop_count':stops}, format='json', HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,201,response.data)
        return response.data

    def check_in(self, quest, stop, client=None):
        lng,lat = stop['place']['geometry']['coordinates']
        response = (client or self.client).post(f"/api/adventures/{quest['id']}/stops/{stop['id']}/check-in/",
            {'lat':lat,'lng':lng,'accuracy_m':5},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,200,response.data)
        return response.data

    def manual(self, quest, stop, visited):
        response = self.client.patch(f"/api/adventures/{quest['id']}/stops/{stop['id']}/",
            {'visited':visited},format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,200,response.data)
        return response.data

    def summary(self):
        response = self.client.get('/api/rewards/')
        self.assertEqual(response.status_code,200,response.data)
        return response.data


class RewardAPITests(RewardFixtures, APITestCase):
    def test_first_discovery_repeat_undo_and_shared_attraction(self):
        quest = self.create()
        first = self.check_in(quest,quest['stops'][0])
        self.assertEqual(first['rewards']['xp_awarded'],10)
        self.assertEqual(first['rewards']['new_achievements'],['first_steps'])
        self.assertTrue(first['adventure']['stops'][0]['gps_checked_in'])
        timestamp = first['adventure']['stops'][0]['gps_checked_in_at']
        repeated = self.check_in(quest,quest['stops'][0])
        self.assertEqual(repeated['rewards']['xp_awarded'],0)
        self.assertEqual(repeated['rewards']['new_achievements'],[])
        self.assertEqual(repeated['adventure']['stops'][0]['gps_checked_in_at'],timestamp)
        undone = self.manual(quest,quest['stops'][0],False)
        self.assertFalse(undone['stops'][0]['gps_checked_in'])
        self.assertIsNone(undone['stops'][0]['gps_checked_in_at'])
        self.assertEqual(self.check_in(quest,quest['stops'][0])['rewards']['xp_awarded'],0)
        other = self.create()
        self.assertEqual(self.check_in(other,other['stops'][0])['rewards']['xp_awarded'],0)
        self.assertEqual(self.summary()['total_xp'],10)
        self.assertEqual(GPSDiscovery.objects.count(),1)

    def test_manual_completion_does_not_award_and_gps_can_confirm_prior_manual_visit(self):
        quest = self.create()
        for stop in quest['stops']:
            manual = self.manual(quest,stop,True)
        self.assertTrue(manual['progress']['complete'])
        self.assertEqual(self.summary()['total_xp'],0)
        self.assertFalse(any(item['unlocked'] for item in self.summary()['achievements']))
        result = self.check_in(quest,quest['stops'][0])
        self.assertFalse(result['check_in']['recorded'])  # Existing progress timestamp is retained.
        self.assertEqual(result['rewards']['xp_awarded'],10)
        self.assertNotIn('quest_complete',result['rewards']['new_achievements'])
        for stop in quest['stops'][1:]:
            result = self.check_in(quest,stop)
        self.assertEqual(result['rewards']['total_xp'],75)
        self.assertEqual(set(result['rewards']['new_achievements']),{'art_hunter','quest_complete'})

    def test_check_in_recovers_progress_cleared_by_an_older_server_without_duplicate_xp(self):
        quest = self.create(stops=1)
        first = self.check_in(quest,quest['stops'][0])
        # A previous-version worker knows only visited_at during a rolling release.
        AdventureStop.objects.filter(pk=quest['stops'][0]['id']).update(visited_at=None)
        restored = self.check_in(quest,quest['stops'][0])
        self.assertTrue(restored['adventure']['progress']['complete'])
        self.assertEqual(restored['rewards']['xp_awarded'],0)
        self.assertEqual(restored['rewards']['total_xp'],35)
        self.assertEqual(restored['adventure']['stops'][0]['gps_checked_in_at'],first['adventure']['stops'][0]['gps_checked_in_at'])

    def test_thresholds_category_snapshots_and_one_time_completion_bonus(self):
        art = self.create()
        for index, stop in enumerate(art['stops'],1):
            result = self.check_in(art,stop)
            badges = {item['code']:item for item in result['rewards']['achievements']}
            self.assertEqual(badges['art_hunter']['unlocked'],index>=5)
            self.assertEqual(result['rewards']['total_xp'],index*10+(25 if index==5 else 0))
        unlock_time = badges['quest_complete']['unlocked_at']
        # Current category edits cannot rewrite the category in which XP was earned.
        Place.objects.filter(pk=art['stops'][0]['place']['id']).update(category='heritage')
        self.assertEqual(self.summary()['public_art_locations'],5)
        # Select the other five original heritage records without reusing the edited art.
        Place.objects.filter(pk=art['stops'][0]['place']['id']).update(active=False)
        heritage = self.create('heritage')
        for index, stop in enumerate(heritage['stops'],6):
            result = self.check_in(heritage,stop)
            badge = next(item for item in result['rewards']['achievements'] if item['code']=='dublin_explorer')
            self.assertEqual(badge['unlocked'],index>=10)
        self.assertEqual(result['rewards']['total_xp'],125)
        self.assertEqual(result['rewards']['unique_gps_locations'],10)
        self.assertEqual(next(item for item in result['rewards']['achievements'] if item['code']=='quest_complete')['unlocked_at'],unlock_time)

    def test_regeneration_and_deletion_cannot_erase_or_repeat_rewards(self):
        quest = self.create(stops=1)
        self.assertEqual(self.check_in(quest,quest['stops'][0])['rewards']['total_xp'],35)
        response = self.client.post(f"/api/adventures/{quest['id']}/regenerate/",{'confirm_reset':True},
            format='json',HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(response.status_code,200,response.data)
        regenerated = response.data
        self.assertFalse(regenerated['stops'][0]['gps_checked_in'])
        self.assertEqual(self.check_in(regenerated,regenerated['stops'][0])['rewards']['xp_awarded'],0)
        self.assertEqual(self.client.delete(f"/api/adventures/{quest['id']}/",HTTP_X_CSRFTOKEN=self.token).status_code,204)
        self.assertEqual(self.summary()['total_xp'],35)
        with self.assertRaises(ProtectedError):
            Place.objects.get(pk=quest['stops'][0]['place']['id']).delete()
        staff = get_user_model().objects.create_user('reward-staff',is_staff=True)
        staff_client = APIClient(); staff_client.force_authenticate(staff)
        protected = staff_client.delete(f"/api/places/{quest['stops'][0]['place']['id']}/")
        self.assertEqual(protected.status_code,409)
        self.assertIn('earned GPS reward',protected.data['detail'])
        recreated = self.create(stops=1)
        self.assertEqual(self.check_in(recreated,recreated['stops'][0])['rewards']['xp_awarded'],0)

    def test_status_is_private_read_only_and_isolated_between_sessions(self):
        quest = self.create(stops=1); self.check_in(quest,quest['stops'][0])
        reconnect = APIClient(); reconnect.cookies = self.client.cookies
        self.assertEqual(reconnect.get('/api/rewards/').data['total_xp'],35)
        other = APIClient(enforce_csrf_checks=True)
        self.assertEqual(other.get('/api/rewards/').data['total_xp'],0)
        self.assertEqual(other.get('/api/rewards/').data['unique_gps_locations'],0)
        response = self.client.get('/api/rewards/')
        self.assertIn('no-store',response['Cache-Control'])
        self.assertNotIn('owner_uuid',response.data)
        self.assertEqual(self.client.post('/api/rewards/',{'total_xp':999},format='json',HTTP_X_CSRFTOKEN=self.token).status_code,405)
        self.assertEqual(GuestRewards.objects.count(),1)  # Reads create no reward identities.

    def test_invalid_forged_and_unauthorized_requests_award_nothing(self):
        quest = self.create(); stop = quest['stops'][0]
        url = f"/api/adventures/{quest['id']}/stops/{stop['id']}/check-in/"
        lng,lat = stop['place']['geometry']['coordinates']
        for changed in ({'lat':54},{'accuracy_m':100},{'xp':999},{'owner_uuid':'forged'},{'gps_checked_in':True}):
            response = self.client.post(url,{'lat':lat,'lng':lng,'accuracy_m':5,**changed},format='json',HTTP_X_CSRFTOKEN=self.token)
            self.assertEqual(response.status_code,400,response.data)
        self.assertEqual(self.client.post(url,{'lat':lat,'lng':lng,'accuracy_m':5},format='json').status_code,403)
        other = APIClient(enforce_csrf_checks=True); token = other.get('/api/session/').data['csrfToken']
        self.assertEqual(other.post(url,{'lat':lat,'lng':lng,'accuracy_m':5},format='json',HTTP_X_CSRFTOKEN=token).status_code,404)
        self.assertFalse(GPSDiscovery.objects.exists())
        self.assertFalse(AchievementUnlock.objects.exists())

    def test_failed_award_rolls_back_progress_and_ledger_together(self):
        quest = self.create()
        with patch('adventures.rewards.AchievementUnlock.objects.get_or_create',side_effect=RuntimeError('test failure')):
            with self.assertRaises(RuntimeError):
                self.check_in(quest,quest['stops'][0])
        stop = AdventureStop.objects.get(pk=quest['stops'][0]['id'])
        self.assertIsNone(stop.visited_at)
        self.assertIsNone(stop.gps_checked_in_at)
        self.assertFalse(GPSDiscovery.objects.exists())
        self.assertFalse(GuestRewards.objects.exists())

    def test_database_uniqueness_guards_reward_history(self):
        quest = self.create(stops=1); self.check_in(quest,quest['stops'][0])
        record = GPSDiscovery.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            GPSDiscovery.objects.create(guest=record.guest,place=record.place,category=record.category)
        with self.assertRaises(IntegrityError),transaction.atomic():
            AchievementUnlock.objects.create(guest=record.guest,code='first_steps')

    def test_street_art_is_not_counted_as_public_art(self):
        quest = self.create('street_art')
        for stop in quest['stops']:
            result = self.check_in(quest,stop)
        self.assertEqual(result['rewards']['unique_gps_locations'],5)
        self.assertEqual(result['rewards']['public_art_locations'],0)
        self.assertFalse(next(item for item in result['rewards']['achievements'] if item['code']=='art_hunter')['unlocked'])


class ConcurrentRewardTests(RewardFixtures, TransactionTestCase):
    def test_simultaneous_shared_place_in_different_adventures_awards_once(self):
        first, second = self.create(stops=1), self.create(stops=1)
        barrier = Barrier(2)

        def check(quest):
            close_old_connections()
            try:
                client = APIClient(enforce_csrf_checks=True); client.cookies = self.client.cookies.copy()
                barrier.wait(timeout=10)
                return self.check_in(quest,quest['stops'][0],client)['rewards']['xp_awarded']
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(check,quest) for quest in (first,second)]
            awarded = [future.result(timeout=30) for future in futures]
        self.assertEqual(sorted(awarded),[0,35])
        self.assertEqual(self.summary()['total_xp'],35)
        self.assertEqual(GPSDiscovery.objects.count(),1)
        self.assertEqual(AchievementUnlock.objects.count(),2)
