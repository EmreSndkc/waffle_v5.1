"""Bölüm başkanı sayfaları: ısı haritası, eşik altı listesi, öğrenci raporu."""
from decimal import Decimal

from django.urls import reverse

from .models import ProgramOutcome, StudentPOSnapshot, User
from .reports import RISK_LIMIT
from .summaries import refresh_summaries
from .test_views import SeededTestCase


class DepartmentTests(SeededTestCase):
    def setUp(self):
        refresh_summaries()
        self.login('baskan')
        self.list_url = reverse('student_list')

    def test_heatmap_has_a_cell_for_every_course_and_po(self):
        response = self.client.get(reverse('department_dashboard'))
        heatmap = dict((course.code, cells) for course, cells in response.context['heatmap'])
        self.assertEqual({len(cells) for cells in heatmap.values()}, {11})
        filled = [po.code for po, row in heatmap['CSE 311'] if row]
        self.assertEqual(filled, ['PO1', 'PO2'])
        self.assertContains(response, 'için henüz hiçbir dersten puan yok')

    def test_below_threshold_count_links_to_the_same_students(self):
        overview = self.client.get(reverse('department_dashboard')).context['overview']
        for po in overview:
            page = self.client.get(self.list_url, {'po': po.code, 'esik': 60}).context['page']
            self.assertEqual(page.paginator.count, po.below, po.code)

    def test_filtered_list_starts_with_the_lowest_score(self):
        response = self.client.get(self.list_url, {'po': 'PO1', 'esik': 100})
        scores = [student.selected_score for student in response.context['page']]
        self.assertTrue(scores)
        self.assertEqual(scores, sorted(scores))

    def test_search_by_name_and_number(self):
        for query in ('elif', 'Örnek Elif', '20230001'):
            with self.subTest(query=query):
                page = self.client.get(self.list_url, {'q': query}).context['page']
                self.assertEqual([s.username for s in page], ['elif'])
        self.assertContains(self.client.get(self.list_url, {'q': 'yokböyle'}), 'uyan öğrenci yok')

    def test_invalid_parameters_fall_back_to_defaults(self):
        response = self.client.get(self.list_url, {'po': 'PO99', 'esik': 'abc', 'sayfa': 'x'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['threshold'], Decimal('60'))
        self.assertIsNone(response.context['selected'])

    def test_student_report_matches_what_the_student_sees(self):
        elif_ = User.objects.get(username='elif')
        report = self.client.get(reverse('student_detail', args=[elif_.pk]))
        self.login('elif')
        own = self.client.get(reverse('student_dashboard'))
        self.assertEqual([row['score'] for row in report.context['profile']],
                         [row['score'] for row in own.context['profile']])

    def test_only_the_department_head_sees_other_students(self):
        elif_ = User.objects.get(username='elif')
        instructor = User.objects.get(username='hoca.mat')
        self.assertEqual(self.client.get(reverse('student_detail', args=[instructor.pk])).status_code, 404)
        for username in ('can', 'hoca.yazilim'):
            self.login(username)
            for url in (self.list_url, reverse('student_detail', args=[elif_.pk])):
                with self.subTest(username=username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_query_count_does_not_grow_with_students(self):
        with self.assertNumQueries(8):
            self.client.get(self.list_url)
        for n in range(15):
            student = User.objects.create_user(f'yeni{n}', role=User.Role.STUDENT)
            StudentPOSnapshot.objects.create(student=student, program_outcome=ProgramOutcome.objects.first(), score=50)
        with self.assertNumQueries(8):
            self.client.get(self.list_url)

    def test_risk_list_has_students_low_in_several_outcomes(self):
        outcomes = list(ProgramOutcome.objects.all()[:RISK_LIMIT])
        at_risk = User.objects.create_user('riskli', role=User.Role.STUDENT)
        almost = User.objects.create_user('sinirda', role=User.Role.STUDENT)
        for po in outcomes:
            StudentPOSnapshot.objects.create(student=at_risk, program_outcome=po, score=40)
        for po in outcomes[1:]:
            StudentPOSnapshot.objects.create(student=almost, program_outcome=po, score=40)

        dashboard = self.client.get(reverse('department_dashboard'))
        response = self.client.get(self.list_url, {'risk': '1', 'esik': 60})
        students = {student.username: student.low_count for student in response.context['page']}
        self.assertEqual(students.get('riskli'), RISK_LIMIT)
        self.assertNotIn('sinirda', students)
        self.assertEqual(response.context['page'].paginator.count, dashboard.context['at_risk'])
        # Eşik düşünce liste de küçülür
        page = self.client.get(self.list_url, {'risk': '1', 'esik': 40}).context['page']
        self.assertNotIn('riskli', [student.username for student in page])
