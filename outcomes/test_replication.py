"""
Okuma/yazma yönlendirmesinin karar testleri. Gerçek sunucuların durdurulduğu testler
ops/replication_test.py dosyasındadır ve CI'da Docker Compose ile çalışır.
"""
from unittest.mock import patch

from django.db import OperationalError
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from . import replication
from .models import Course, User
from .replication import PRIMARY, REPLICA, PrimaryReplicaRouter, read_from_replica
from .test_views import SeededTestCase


class ReadOrderTests(SimpleTestCase):
    """Sayfa hangi sırayla hangi sunucudan denenir?"""

    def setUp(self):
        replication._replica_down_until = 0.0
        self.addCleanup(setattr, replication, '_replica_down_until', 0.0)

    def open_page(self, down=(), behind=False, configured=True):
        """down: kapalı sunucular. (denenen sunucular, sonuç) döner."""
        tried = []

        def render_from(alias, view, request, args, kwargs, require_fresh=False):
            tried.append(alias)
            if alias in down:
                raise OperationalError('sunucu kapalı')
            return None if require_fresh and behind else HttpResponse(alias)

        page = read_from_replica(lambda request: HttpResponse())
        with patch.object(replication, '_render_from', render_from), \
                patch.object(replication, 'replica_configured', return_value=configured):
            try:
                result = page(RequestFactory().get('/')).content.decode()
            except OperationalError:
                result = 'hata'
        return tried, result

    def test_replica_is_read_first(self):
        self.assertEqual(self.open_page(), ([REPLICA], REPLICA))

    def test_replica_behind_the_users_own_write_is_skipped(self):
        self.assertEqual(self.open_page(behind=True), ([REPLICA, PRIMARY], PRIMARY))

    def test_failed_replica_is_not_retried_immediately(self):
        with self.assertLogs(replication.logger, 'WARNING'):
            self.assertEqual(self.open_page(down=[REPLICA]), ([REPLICA, PRIMARY], PRIMARY))
        self.assertEqual(self.open_page(), ([PRIMARY], PRIMARY))

    def test_skipped_replica_is_still_the_last_resort(self):
        """Replika az önce çöktü diye atlanırken primary de çökerse replika yine denenir."""
        replication._mark_replica_down()
        with self.assertLogs(replication.logger, 'WARNING'):
            self.assertEqual(self.open_page(down=[PRIMARY]), ([PRIMARY, REPLICA], REPLICA))

    def test_error_is_raised_when_no_server_is_left(self):
        with self.assertLogs(replication.logger, 'WARNING'):
            self.assertEqual(self.open_page(down=[PRIMARY, REPLICA])[1], 'hata')
        self.assertEqual(self.open_page(down=[PRIMARY], configured=False), ([PRIMARY], 'hata'))


class RouterTests(SimpleTestCase):
    def test_only_marked_pages_read_from_the_replica(self):
        router = PrimaryReplicaRouter()
        self.assertEqual(router.db_for_read(Course), PRIMARY)
        token = replication._reading_from_replica.set(True)
        try:
            self.assertEqual(router.db_for_read(Course), REPLICA)
            self.assertEqual(router.db_for_write(Course), PRIMARY)
        finally:
            replication._reading_from_replica.reset(token)

    def test_migrations_run_only_on_the_primary(self):
        router = PrimaryReplicaRouter()
        self.assertTrue(router.allow_migrate(PRIMARY, 'outcomes'))
        self.assertFalse(router.allow_migrate(REPLICA, 'outcomes'))

    def test_forged_wal_cookie_is_ignored(self):
        for value in ('', 'x', "0/1' OR 1=1", '0/123456789AB'):
            request = RequestFactory().get('/')
            request.COOKIES[replication.LSN_COOKIE] = value
            with self.subTest(value=value):
                self.assertTrue(replication._replica_has_caught_up(request))


class FailurePageTests(SeededTestCase):
    def test_without_a_replica_pages_come_from_the_primary(self):
        self.login('baskan')
        with patch.object(replication, 'replica_configured', return_value=False):
            response = self.client.get(reverse('department_dashboard'))
            self.assertEqual(response['X-Database'], 'primary')
            self.assertNotIn(replication.LSN_COOKIE, self.client.post(reverse('logout')).cookies)

    def test_failed_save_tells_the_user_nothing_was_saved(self):
        course = Course.objects.get(code='CSE 311')
        self.login('hoca.yazilim')
        with patch('outcomes.instructor_views.apply_grade_changes', side_effect=OperationalError('kapalı')), \
                self.assertLogs(replication.logger, 'ERROR'):
            response = self.client.post(reverse('grade_entry', args=[course.pk]), {'x': '1'})
        self.assertContains(response, 'hiçbiri kaydedilmedi', status_code=503)
        self.assertEqual(response['Retry-After'], '30')

    def test_pages_work_while_redis_is_down(self):
        self.login('elif')
        with patch('outcomes.summaries.cache') as cache, self.assertLogs('outcomes.summaries', 'WARNING'):
            cache.get.side_effect = cache.set.side_effect = ConnectionError('redis kapalı')
            profile = self.client.get(reverse('student_dashboard')).context['profile']
        self.assertIsNotNone(profile[0]['average'])
        self.assertEqual(profile[0]['score'], User.objects.get(username='elif').po_snapshots.first().score)
