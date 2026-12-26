"""Akış haritası: çizgiler hesaptaki ağırlıkların aynısı olmalı."""
from django.urls import reverse

from .models import User
from .reports import student_report
from .test_views import SeededTestCase


class FlowMapTests(SeededTestCase):
    def flow(self, username):
        return student_report(User.objects.get(username=username))['flow']

    def test_every_weight_of_the_instructor_example_is_one_line(self):
        flow = self.flow('elif')
        self.assertEqual([node['score'] for node in flow['grades']], ['90', '80'])
        self.assertEqual([str(round(node['score'], 1)) for node in flow['outcomes']], ['86.0', '82.9'])
        # 2 not × 2 kazanım + LO1→PO1, LO2→PO1, LO2→PO2
        self.assertEqual(len(flow['links']), 7)
        self.assertEqual(sum(node['score'] is not None for node in flow['program']), 2)

    def test_heavier_weight_is_a_thicker_line(self):
        flow = self.flow('elif')
        first, second = (node['id'] for node in flow['outcomes'])
        width = {(link['source'], link['target']): float(link['width']) for link in flow['links']}
        po1 = flow['program'][0]['id']
        self.assertGreater(width[first, po1], width[second, po1])  # ağırlıklar 2 ve 1

    def test_numbers_in_the_drawing_use_a_dot(self):
        """Türkçe yerel ayarın ondalık virgülü SVG'yi bozar."""
        self.login('can')
        page = self.client.get(reverse('student_dashboard')).content.decode()
        self.assertRegex(page, r'stroke-width="\d+\.\d"')
        self.assertNotRegex(page, r'(stroke-width|width|d|transform)="[^"]*\d,\d')

    def test_student_without_grades_has_no_map(self):
        student = User.objects.create_user('yeni', role=User.Role.STUDENT)
        self.assertIsNone(student_report(student)['flow'])
