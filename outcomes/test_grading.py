"""Not tablosu ve toplu not kaydı testleri (seed_demo verisiyle)."""
from decimal import Decimal
from unittest.mock import patch

from django.urls import reverse

from .grading import GradeChange, apply_grade_changes, parse_score
from .models import Assessment, Course, StudentGrade, StudentPOSnapshot, User
from .services import POCalculatorService
from .test_views import SeededTestCase


class GradingTestCase(SeededTestCase):
    def setUp(self):
        self.course = Course.objects.get(code='CSE 311')
        self.elif_ = User.objects.get(username='elif')
        self.assessments = list(self.course.assessments.order_by('id'))
        self.url = reverse('grade_entry', args=[self.course.pk])

    def cell(self, assessment, student=None):
        return f'g-{(student or self.elif_).pk}-{assessment.pk}'

    def score(self, assessment, student=None):
        return StudentGrade.objects.filter(
            student=student or self.elif_, assessment=assessment
        ).values_list('score', flat=True).first()


class ParseScoreTests(GradingTestCase):
    def test_accepts_dot_comma_and_blank(self):
        a = self.assessments[0]
        self.assertEqual(parse_score('85.5', a), Decimal('85.5'))
        self.assertEqual(parse_score(' 85,5 ', a), Decimal('85.5'))
        self.assertIsNone(parse_score('  ', a))

    def test_rejects_invalid_values(self):
        for bad in ('abc', '-1', '100.01', 'NaN', '50.123'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_score(bad, self.assessments[0])


class ApplyGradeChangesTests(GradingTestCase):
    def test_all_or_nothing_when_a_write_fails_midway(self):
        """İkinci yazma patlarsa birinci yazma da geri alınır (atomicity)."""
        first, second = self.assessments[:2]
        before = (self.score(first), self.score(second))
        snapshots = list(StudentPOSnapshot.objects.order_by('pk').values_list('pk', 'score'))
        real_save, calls = StudentGrade.save, []

        def failing_save(instance, *args, **kwargs):
            calls.append(instance)
            if len(calls) == 2:
                raise RuntimeError('bağlantı koptu')
            return real_save(instance, *args, **kwargs)

        with patch.object(StudentGrade, 'save', failing_save), self.assertRaises(RuntimeError):
            apply_grade_changes([
                GradeChange(self.elif_.pk, first.pk, Decimal('11')),
                GradeChange(self.elif_.pk, second.pk, Decimal('12')),
            ])
        self.assertEqual((self.score(first), self.score(second)), before)
        self.assertEqual(list(StudentPOSnapshot.objects.order_by('pk').values_list('pk', 'score')), snapshots)

    def test_each_student_is_recalculated_once(self):
        with patch.object(POCalculatorService, 'calculate_student_profile') as calculate:
            apply_grade_changes([GradeChange(self.elif_.pk, a.pk, Decimal('50')) for a in self.assessments])
        self.assertEqual(calculate.call_count, 1)

    def test_signals_work_normally_after_a_failed_bulk_change(self):
        with self.assertRaises(ZeroDivisionError):
            with POCalculatorService.deferred_recalculation():
                1 / 0
        with patch.object(POCalculatorService, 'calculate_student_profile') as calculate:
            POCalculatorService.save_grade(self.elif_, self.assessments[0], 40)
        self.assertEqual(calculate.call_count, 1)


class GradeEntryViewTests(GradingTestCase):
    def test_saving_updates_grade_and_po_snapshot(self):
        self.login('hoca.yazilim')
        data = {self.cell(a): '100' for a in self.assessments}
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(self.score(self.assessments[0]), Decimal('100'))
        scores = POCalculatorService.calculate_po_scores(POCalculatorService.calculate_lo_scores(self.elif_))
        stored = dict(self.elif_.po_snapshots.values_list('program_outcome_id', 'score'))
        self.assertEqual(stored, scores)

    def test_saved_grades_are_shown_without_trailing_zeros(self):
        POCalculatorService.save_grade(self.elif_, self.assessments[0], '72.50')
        self.login('hoca.yazilim')
        self.assertContains(self.client.get(self.url), 'value="72,5"')
        self.assertContains(self.client.get(self.url), 'value="80"')

    def test_crowded_course_can_be_saved(self):
        self.login('hoca.yazilim')
        data = {f'g-{n}-{self.assessments[0].pk}': '50' for n in range(100000, 101500)}
        data[self.cell(self.assessments[0])] = '61'
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(self.score(self.assessments[0]), Decimal('61'))

    def test_blank_cell_deletes_grade_and_missing_cell_is_untouched(self):
        self.login('hoca.yazilim')
        first, second = self.assessments[:2]
        kept = self.score(second)
        self.client.post(self.url, {self.cell(first): ''})
        self.assertIsNone(self.score(first))
        self.assertEqual(self.score(second), kept)

    def test_one_invalid_cell_saves_nothing(self):
        self.login('hoca.yazilim')
        first, second = self.assessments[:2]
        before = self.score(first)
        response = self.client.post(self.url, {self.cell(first): '12', self.cell(second): '150'})
        self.assertContains(response, 'Hiçbir not kaydedilmedi')
        self.assertContains(response, 'value="150"')
        self.assertEqual(self.score(first), before)

    def test_only_the_course_instructor_can_open(self):
        other = Course.objects.exclude(instructor__username='hoca.yazilim').first()
        self.login('hoca.yazilim')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(reverse('grade_entry', args=[other.pk])).status_code, 404)
        self.login('elif')
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_grades_of_other_courses_in_post_are_ignored(self):
        foreign = Assessment.objects.exclude(course=self.course).first()
        before = self.score(foreign)
        self.login('hoca.yazilim')
        self.client.post(self.url, {self.cell(foreign): '1'})
        self.assertEqual(self.score(foreign), before)
