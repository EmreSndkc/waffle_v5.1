"""LO → PO ağırlık matrisi testleri (seed_demo verisiyle)."""
from unittest.mock import patch

from django.urls import reverse

from .models import Course, LO_PO_Mapping, ProgramOutcome, StudentGrade, User
from .services import POCalculatorService
from .test_views import SeededTestCase


class LoPoMatrixTests(SeededTestCase):
    def setUp(self):
        self.course = Course.objects.get(code='CSE 311')
        self.lo = self.course.learning_outcomes.order_by('code').first()
        self.url = reverse('lo_po_matrix', args=[self.course.pk])
        self.elif_ = User.objects.get(username='elif')
        self.login('hoca.yazilim')

    def weight(self, po):
        return LO_PO_Mapping.objects.filter(
            learning_outcome=self.lo, program_outcome=po
        ).values_list('weight', flat=True).first()

    def post(self, po, value):
        return self.client.post(self.url, {f'w-{self.lo.pk}-{po.pk}': value})

    def test_new_weight_is_saved_and_students_are_recalculated(self):
        po = ProgramOutcome.objects.exclude(lo_mappings__learning_outcome__course=self.course).order_by('-id').first()
        self.assertIsNone(self.elif_.po_snapshots.get(program_outcome=po).score)
        self.assertRedirects(self.post(po, '3'), self.url)
        self.assertEqual(self.weight(po), 3)
        self.assertIsNotNone(self.elif_.po_snapshots.get(program_outcome=po).score)

    def test_zero_removes_the_mapping_and_other_cells_stay(self):
        mapping = self.lo.po_mappings.first()
        others = LO_PO_Mapping.objects.exclude(pk=mapping.pk).count()
        self.post(mapping.program_outcome, '0')
        self.assertIsNone(self.weight(mapping.program_outcome))
        self.assertEqual(LO_PO_Mapping.objects.count(), others)

    def test_invalid_weight_changes_nothing(self):
        mapping = self.lo.po_mappings.first()
        for bad in ('6', '-1', 'x', ''):
            with self.subTest(bad=bad):
                response = self.client.post(
                    self.url, {f'w-{self.lo.pk}-{mapping.program_outcome_id}': bad}, follow=True
                )
                self.assertContains(response, 'Hiçbir değişiklik kaydedilmedi')
                self.assertEqual(self.weight(mapping.program_outcome), mapping.weight)

    def test_each_student_is_recalculated_once_for_the_whole_matrix(self):
        data = {f'w-{self.lo.pk}-{po.pk}': '5' for po in ProgramOutcome.objects.all()}
        graded = StudentGrade.objects.filter(
            assessment__lo_mappings__learning_outcome=self.lo
        ).values('student').distinct().count()
        with patch.object(POCalculatorService, 'calculate_student_profile') as calculate:
            response = self.client.post(self.url, data, follow=True)
        self.assertEqual(calculate.call_count, graded)
        self.assertContains(response, f'{graded} öğrencinin PO puanları güncellendi')

    def test_access_rules(self):
        self.assertContains(self.client.get(self.url), 'Matrisi kaydet')
        other = Course.objects.exclude(instructor__username='hoca.yazilim').first()
        self.assertEqual(self.client.get(reverse('lo_po_matrix', args=[other.pk])).status_code, 404)
        self.login('elif')
        self.assertEqual(self.client.get(self.url).status_code, 403)
