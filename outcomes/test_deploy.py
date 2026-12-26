"""Canlı yayın ayarları: sağlık adresi, hosting ortam değişkenleri, demo verisi."""
import json
import os
import subprocess
import sys
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.db import OperationalError
from django.test import SimpleTestCase
from django.urls import reverse

from .management.commands.seed_demo import OUTDATED_COURSES
from .models import Course, StudentGrade, User
from .test_views import SeededTestCase


class HealthTests(SeededTestCase):
    def test_reports_the_running_commit(self):
        with patch.dict(os.environ, {'RENDER_GIT_COMMIT': 'abc123'}):
            response = self.client.get(reverse('health'))
        self.assertEqual(response.json(), {'status': 'ok', 'commit': 'abc123'})

    def test_fails_when_the_database_is_unreachable(self):
        with patch('outcomes.views.User.objects.exists', side_effect=OperationalError('kapalı')), \
                self.assertLogs('outcomes.replication', 'ERROR'), \
                patch('outcomes.replication.replica_configured', return_value=False):
            self.assertEqual(self.client.get(reverse('health')).status_code, 503)


class SeedOnStartTests(SeededTestCase):
    def test_restart_does_not_touch_existing_data(self):
        StudentGrade.objects.all().delete()
        User.objects.filter(username='elif').update(first_name='Değişti')
        call_command('seed_demo', if_empty=True, students=5, stdout=StringIO())
        self.assertFalse(StudentGrade.objects.exists())
        self.assertEqual(User.objects.get(username='elif').first_name, 'Değişti')

    def test_empty_database_is_filled(self):
        Course.objects.all().delete()
        call_command('seed_demo', if_empty=True, students=5, stdout=StringIO())
        self.assertEqual(User.objects.filter(username__startswith='ogr').count(), 5)
        self.assertEqual(Course.objects.count(), 9)

    def test_data_of_the_first_release_is_replaced_once(self):
        for code in OUTDATED_COURSES:
            Course.objects.create(code=code, title='Eski')
        call_command('seed_demo', if_empty=True, students=5, stdout=StringIO())
        self.assertFalse(Course.objects.filter(code__in=OUTDATED_COURSES).exists())
        self.assertEqual(Course.objects.count(), 9)

        User.objects.filter(username='elif').update(first_name='Değişti')
        call_command('seed_demo', if_empty=True, students=5, stdout=StringIO())
        self.assertEqual(User.objects.get(username='elif').first_name, 'Değişti')


class HostingSettingsTests(SimpleTestCase):
    """Ayarlar içe aktarılırken okunduğu için ayrı bir Python sürecinde denenir."""

    def load(self, *names, **env):
        script = ('import json; from config import settings as s; '
                  f'print(json.dumps({{n: getattr(s, n, None) for n in {names!r}}}, default=str))')
        clean = {k: v for k, v in os.environ.items() if not k.startswith(('POSTGRES_', 'DJANGO_', 'DATABASE_'))}
        done = subprocess.run([sys.executable, '-c', script], cwd=settings.BASE_DIR, env={**clean, **env},
                              capture_output=True, text=True)
        return json.loads(done.stdout) if done.returncode == 0 else done.stderr

    def test_database_url(self):
        database = self.load('DATABASES', DATABASE_URL='postgresql://ali:p%40ss@db.example:5433/waffle_x'
                             )['DATABASES']['default']
        self.assertEqual([database[k] for k in ('NAME', 'USER', 'PASSWORD', 'HOST', 'PORT')],
                         ['waffle_x', 'ali', 'p@ss', 'db.example', '5433'])

    def test_https_behind_the_hosting_proxy(self):
        loaded = self.load('ALLOWED_HOSTS', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE', DJANGO_HTTPS='true',
                           RENDER_EXTERNAL_HOSTNAME='waffle.onrender.com')
        self.assertIn('waffle.onrender.com', loaded['ALLOWED_HOSTS'])
        self.assertTrue(loaded['SESSION_COOKIE_SECURE'] and loaded['CSRF_COOKIE_SECURE'])

    def test_production_refuses_to_start_without_a_secret_key(self):
        self.assertIn('DJANGO_SECRET_KEY', self.load('DEBUG', DJANGO_DEBUG='false'))
